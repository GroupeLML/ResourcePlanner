from __future__ import annotations

import asyncio
from contextvars import ContextVar
from datetime import datetime, timedelta, timezone
import inspect
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event, Lock, Timer, get_ident
from time import monotonic
import unittest

import anyio
from fastapi import FastAPI, Request
import httpx
from sqlalchemy import create_engine, event, text
from sqlalchemy.exc import DBAPIError, DisconnectionError, IntegrityError, OperationalError
from sqlalchemy.exc import TimeoutError as PoolTimeoutError
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import QueuePool

from app.application.security import AuthPrincipal, ROLE_ADMIN, ROLE_TECHNICIAN
from app.infrastructure.sql import AppUser, Base, SqlAuthSessionRepository
from app.server.concurrency import BlockingWork
from app.server.oidc import OidcRuntime, oidc_csrf_guard, oidc_session_auth_resolver
from app.server.security import install_authorization_middleware, resolve_principal


COOKIE = "rp_test_session"
CSRF = "rp_test_csrf"
PATH = "/api/v1/auth/me"
MUTATE = "/api/v1/auth/logout"
PROOF = {"cookie": f"{COOKIE}=valid; {CSRF}=proof", "X-CSRF-Token": "proof"}
CONTEXT = ContextVar("security_test_context", default="unset")


def principal(mode="oidc", role=ROLE_ADMIN):
    return AuthPrincipal.from_roles(
        local_user_id="synthetic-user", issuer="issuer", subject="subject",
        display_name="Synthetic", email=None, roles=(role,), auth_mode=mode,
    )


class Hold:
    """External watchdog releases even if the serving loop regresses."""
    def __init__(self, count=1):
        self.count = count
        self.entered = Event()
        self.release = Event()
        self.lock = Lock()
        self.calls = 0
        self.timer = Timer(8, self.release.set)
        self.timer.daemon = True
        self.timer.start()

    def block(self):
        with self.lock:
            self.calls += 1
            if self.calls >= self.count:
                self.entered.set()
        if not self.release.wait(9):
            raise AssertionError("controlled worker was not released")

    def close(self):
        self.release.set()
        self.timer.cancel()


class Security910ATests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.loop_thread = get_ident()
        self.policy = BlockingWork()
        self.temp = TemporaryDirectory()
        self.engine = create_engine(
            "sqlite:///" + str(Path(self.temp.name) / "auth.db"),
            poolclass=QueuePool, pool_size=4, max_overflow=0, pool_timeout=0.2,
            connect_args={"check_same_thread": False},
        )
        Base.metadata.create_all(self.engine)
        self.sessions = []
        self.sql_threads = []
        self.hold = None
        self.holds = []
        self.tasks = []
        self.clients = []
        owner = self

        class TrackedSession(Session):
            def __init__(self, *args, **kwargs):
                super().__init__(*args, **kwargs)
                self.created_on = get_ident()
                owner.sessions.append(("open", self.created_on, self.created_on))

            def close(self):
                try:
                    super().close()
                finally:
                    owner.sessions.append(("close", self.created_on, get_ident()))

        self.factory = sessionmaker(bind=self.engine, class_=TrackedSession)
        with self.factory.begin() as session:
            session.add(AppUser(id="synthetic-user", issuer="issuer", subject="subject",
                                display_name="Synthetic", roles_json='["ADMIN"]', active=True))
            session.flush()
            repository = SqlAuthSessionRepository(session)
            now = datetime.now(timezone.utc)
            for token, expires in (("valid", now + timedelta(hours=1)),
                                   ("expired", now - timedelta(hours=1)),
                                   ("revoked", now + timedelta(hours=1))):
                repository.create_session(raw_token=token, csrf_token="proof",
                                          user_id="synthetic-user", expires_at=expires)
            repository.revoke_session("revoked")
            session.execute(text("CREATE TABLE cancellation_probe (value INTEGER)"))
        self.sessions.clear()

        @event.listens_for(self.engine, "before_cursor_execute")
        def observe(conn, cursor, statement, parameters, context, executemany):
            self.sql_threads.append(get_ident())
            hold = self.hold
            if hold is not None:
                hold.block()

    async def asyncTearDown(self):
        for hold in self.holds:
            hold.close()
        for task in self.tasks:
            if not task.done():
                task.cancel()
        if self.tasks:
            await asyncio.gather(*self.tasks, return_exceptions=True)
        self.policy.close()
        drained = await self.policy.drain(5)
        self.assertTrue(drained.drained)
        self.assertEqual(self.engine.pool.checkedout(), 0)
        for client in self.clients:
            await client.aclose()
        self.engine.dispose()
        self.temp.cleanup()

    def controlled(self, count=1):
        hold = Hold(count)
        self.holds.append(hold)
        return hold

    def start(self, coroutine):
        task = asyncio.create_task(coroutine)
        self.tasks.append(task)
        return task

    async def until(self, predicate, timeout=5):
        deadline = monotonic() + timeout
        while not predicate():
            self.assertLess(monotonic(), deadline, "controlled condition did not occur")
            await asyncio.sleep(0.005)

    def app(self, resolver=None, guard=None, *, staged=True, observe_disconnect=False):
        app = FastAPI()
        app.state.session_factory = self.factory
        if resolver is None:
            resolver = oidc_session_auth_resolver(COOKIE)
        install_authorization_middleware(
            app, resolver, csrf_guard=guard,
            blocking_work=self.policy if staged else None,
        )

        @app.get("/health")
        async def probe():
            return {"probe": True}

        @app.get(PATH)
        @app.post(MUTATE)
        async def protected(request: Request):
            if observe_disconnect:
                self.assertEqual((await request.receive())["type"], "http.request")
                self.assertEqual((await request.receive())["type"], "http.disconnect")
            return {"user": request.state.auth_principal.local_user_id}

        return app

    def client(self, app, *, raise_errors=True):
        client = httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app, raise_app_exceptions=raise_errors),
            base_url="http://testserver",
        )
        self.clients.append(client)
        return client

    def guard(self):
        return oidc_csrf_guard(OidcRuntime(client=None, cookie_name=COOKIE, csrf_cookie_name=CSRF))

    def request(self):
        return Request({"type": "http", "method": "GET", "path": PATH,
                        "headers": [], "scheme": "http", "server": ("testserver", 80)})

    async def quick(self, coroutine, status):
        started = monotonic()
        response = await asyncio.wait_for(coroutine, 0.5)
        self.assertLessEqual(monotonic() - started, 0.5)
        self.assertEqual(response.status_code, status)
        return response

    def unavailable(self, response):
        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.headers["retry-after"], "2")
        self.assertNotIn("set-cookie", response.headers)
        self.assertEqual(response.json()["error"], {
            "code": "service_temporarily_unavailable",
            "message": "Le service est temporairement indisponible. Veuillez réessayer dans quelques instants.",
            "context": {},
        })

    async def recovered(self):
        await self.until(lambda: self.policy.remaining.security_remaining == 0
                         and self.engine.pool.checkedout() == 0)
        self.assertTrue(self.sessions)
        self.assertEqual(sum(x[0] == "open" for x in self.sessions),
                         sum(x[0] == "close" for x in self.sessions))
        for _, created, current in self.sessions:
            self.assertEqual(created, current)
            self.assertNotEqual(current, self.loop_thread)

    async def test_real_oidc_saturation_missing_cookie_and_default_limiter(self):
        client = self.client(self.app())
        limiter = anyio.to_thread.current_default_thread_limiter()
        borrowers = [object() for _ in range(limiter.total_tokens)]
        for borrower in borrowers:
            limiter.acquire_on_behalf_of_nowait(borrower)
        self.hold = hold = self.controlled(4)
        try:
            tasks = [self.start(client.get(PATH, headers={"cookie": f"{COOKIE}=valid"}))
                     for _ in range(4)]
            await self.until(hold.entered.is_set)
            self.assertEqual(self.policy.remaining.security_remaining, 4)
            self.assertEqual(self.engine.pool.checkedout(), 4)
            before = len(self.sessions), len(self.sql_threads)
            await self.quick(client.get("/health"), 200)
            for cookie in (None, f"{COOKIE}=", f'{COOKIE}="   "'):
                response = await self.quick(client.get(
                    PATH, headers={} if cookie is None else {"cookie": cookie}), 401)
                self.assertEqual(response.json()["error"]["code"], "authentication_required")
            self.unavailable(await self.quick(client.get(
                PATH, headers={"cookie": f"{COOKIE}=valid"}), 503))
            self.assertEqual(before, (len(self.sessions), len(self.sql_threads)))
            await asyncio.sleep(1.01)
            self.assertFalse(hold.release.is_set())
            self.assertTrue(all(not task.done() for task in tasks))
            self.hold = None
            hold.close()
            for task in tasks:
                response = await asyncio.wait_for(task, 5)
                self.assertEqual(response.json(), {"user": "synthetic-user"})
            await self.recovered()
            self.assertTrue(all(t != self.loop_thread for t in self.sql_threads))
            response = await asyncio.wait_for(client.get(PATH, headers={"cookie": f"{COOKIE}=valid"}), 2)
            self.assertEqual(response.status_code, 200)
        finally:
            self.hold = None
            hold.close()
            for borrower in borrowers:
                limiter.release_on_behalf_of(borrower)

    async def test_identity_authority_and_unstaged_compatibility(self):
        for staged in (True, False):
            client = self.client(self.app(guard=self.guard(), staged=staged))
            for token in ("missing", "expired", "revoked"):
                response = await client.get(PATH, headers={"cookie": f"{COOKIE}={token}"})
                self.assertEqual(response.status_code, 401)
            self.assertEqual((await client.get(PATH, headers=PROOF)).status_code, 200)
            self.assertEqual((await client.post(MUTATE, headers=PROOF)).status_code, 200)
            self.assertEqual((await client.post(MUTATE, headers={"cookie": f"{COOKIE}=valid"})).status_code, 403)

    async def test_csrf_cheap_rejection_during_saturation_and_real_sql(self):
        async def resolver(request):
            return principal()

        client = self.client(self.app(resolver, self.guard()))
        hold = self.controlled(4)
        tasks = [self.start(self.policy.run_security(hold.block)) for _ in range(4)]
        await self.until(hold.entered.is_set)
        try:
            for headers in ({}, {"cookie": f"{COOKIE}=valid"},
                            {"cookie": f"{COOKIE}=valid; {CSRF}=proof"},
                            {**PROOF, "X-CSRF-Token": "different"},
                            {**PROOF, "origin": "http://other.invalid"}):
                response = await self.quick(client.post(MUTATE, headers=headers), 403)
                self.assertEqual(response.json()["error"]["code"], "csrf_validation_failed")
            self.assertEqual(self.sessions, [])
            self.assertEqual(self.sql_threads, [])
            self.unavailable(await self.quick(client.post(MUTATE, headers=PROOF), 503))
            self.assertEqual(self.sessions, [])
        finally:
            hold.close()
            await asyncio.gather(*tasks)
        await self.until(lambda: self.policy.remaining.security_remaining == 0)
        self.hold = sql_hold = self.controlled()
        task = self.start(client.post(MUTATE, headers={**PROOF, "origin": "HTTP://TESTSERVER/"}))
        try:
            await self.until(sql_hold.entered.is_set)
            await self.quick(client.get("/health"), 200)
            await asyncio.sleep(1.01)
            self.assertFalse(sql_hold.release.is_set())
            self.assertFalse(task.done())
        finally:
            self.hold = None
            sql_hold.close()
        self.assertEqual((await asyncio.wait_for(task, 5)).status_code, 200)
        await self.recovered()
        bad = {"cookie": f"{COOKIE}=valid; {CSRF}=wrong", "X-CSRF-Token": "wrong"}
        self.assertEqual((await client.post(MUTATE, headers=bad)).status_code, 403)

    async def test_real_pool_timeout_resolver_and_csrf(self):
        async def resolver(request):
            return principal()
        clients = [(self.client(self.app()), "GET", PATH),
                   (self.client(self.app(resolver, self.guard())), "POST", MUTATE)]
        holders = [self.engine.connect() for _ in range(4)]
        try:
            for client, method, path in clients:
                self.unavailable(await asyncio.wait_for(client.request(method, path, headers=PROOF), 2))
                self.assertEqual(self.engine.pool.checkedout(), 4)
            self.assertEqual(self.sql_threads, [])
        finally:
            for connection in holders:
                connection.close()
        await self.recovered()
        self.assertEqual((await clients[0][0].get(PATH, headers=PROOF)).status_code, 200)

    async def test_callable_forms_context_exact_once_and_async_body_no_slot(self):
        calls = []
        async def body(request):
            calls.append(("body", get_ident(), CONTEXT.get()))
            self.assertEqual(self.policy.remaining.security_remaining, 0)
            return principal()

        def sync(request):
            calls.append(("sync", get_ident(), CONTEXT.get()))
            return principal()

        class Wrapped:
            def __call__(self, request):
                calls.append(("wrapped", get_ident(), CONTEXT.get()))
                return body(request)

        class Native:
            async def __call__(self, request):
                return await body(request)

        def wrapper(request):
            calls.append(("wrapper", get_ident(), CONTEXT.get()))
            return body(request)

        token = CONTEXT.set("request-context")
        try:
            for operation, names in ((sync, ["sync"]), (body, ["body"]),
                                     (Wrapped(), ["wrapped", "body"]),
                                     (Native(), ["body"]), (wrapper, ["wrapper", "body"])):
                calls.clear()
                client = self.client(self.app(operation))
                response = await client.get(PATH)
                self.assertEqual(response.status_code, 200)
                self.assertEqual([x[0] for x in calls], names)
                for name, thread, context in calls:
                    self.assertEqual(context, "request-context")
                    self.assertEqual(thread == self.loop_thread, name == "body")
        finally:
            CONTEXT.reset(token)

    async def test_custom_guard_authority_and_permission_order(self):
        calls = []
        async def resolver(request):
            return principal("break_glass")
        async def reject():
            calls.append("body")
            return False
        def guard(request):
            self.assertNotEqual(get_ident(), self.loop_thread)
            calls.append("guard")
            return reject()
        client = self.client(self.app(resolver, guard))
        self.assertEqual((await client.get(PATH)).status_code, 200)
        self.assertEqual(calls, [])
        response = await client.post(MUTATE)
        self.assertEqual(response.json()["error"]["code"], "csrf_validation_failed")
        self.assertEqual(calls, ["guard", "body"])
        async def local(request):
            return principal("local", ROLE_TECHNICIAN)
        client = self.client(self.app(local, guard))
        self.assertEqual((await client.post(MUTATE)).status_code, 200)
        self.assertEqual((await client.get("/api/v1/projects")).status_code, 403)
        self.assertEqual(calls, ["guard", "body"])

    async def test_typed_errors_and_closing_no_cookie_clear(self):
        positives = [PoolTimeoutError("diagnostic"), DisconnectionError("diagnostic"),
                     DBAPIError("statement", {}, Exception("diagnostic"), connection_invalidated=True)]
        negatives = [TimeoutError("diagnostic"), OperationalError("statement", {}, Exception("diagnostic")),
                     IntegrityError("statement", {}, Exception("diagnostic"), connection_invalidated=True),
                     RuntimeError("diagnostic")]
        async def authorized(request):
            return principal()
        for error in positives + negatives:
            def fail(request):
                raise error
            for app, method, path in ((self.app(fail), "GET", PATH),
                                       (self.app(authorized, fail), "POST", MUTATE)):
                client = self.client(app)
                if error in positives:
                    self.unavailable(await client.request(method, path))
                else:
                    with self.assertRaises(type(error)) as caught:
                        await client.request(method, path)
                    self.assertIs(caught.exception, error)
        self.policy.close()
        client = self.client(self.app())
        self.unavailable(await self.quick(client.get(PATH, headers=PROOF), 503))
        self.assertEqual((await self.quick(client.get(PATH), 401)).json()["error"]["code"],
                         "authentication_required")

    async def test_coroutine_handoff_cancellation_before_during_and_after_invocation(self):
        created = []
        body_entered = asyncio.Event()
        body_finally = []
        loop = asyncio.get_running_loop()
        closed = []
        previous_profile = sys.getprofile()

        def profile(frame, event, arg):
            if event == "c_call" and getattr(arg, "__name__", "") == "close":
                value = getattr(arg, "__self__", None)
                if any(value is item for item in created):
                    closed.append(value)
            if previous_profile is not None:
                previous_profile(frame, event, arg)

        sys.setprofile(profile)
        self.addCleanup(sys.setprofile, previous_profile)

        async def body():
            body_entered.set()
            try:
                await asyncio.Event().wait()
            finally:
                body_finally.append(True)

        def never(request):
            self.fail("cancelled before admission must not invoke resolver")

        task = self.start(resolve_principal(never, self.request(), blocking_work=self.policy))
        task.cancel()
        with self.assertRaises(asyncio.CancelledError):
            await task

        async def cancelled_at_admission():
            asyncio.current_task().cancel()
            return await resolve_principal(never, self.request(), blocking_work=self.policy)

        task = self.start(cancelled_at_admission())
        with self.assertRaises(asyncio.CancelledError):
            await task
        self.assertEqual(self.policy.remaining.security_remaining, 0)

        hold = self.controlled()
        def delayed(request):
            hold.block()
            value = body()
            created.append(value)
            return value
        task = self.start(resolve_principal(delayed, self.request(), blocking_work=self.policy))
        await self.until(hold.entered.is_set)
        task.cancel()
        task.cancel()
        with self.assertRaises(asyncio.CancelledError):
            await task
        self.assertEqual(self.policy.remaining.security_remaining, 1)
        hold.close()
        await self.until(lambda: self.policy.remaining.security_remaining == 0 and len(created) == 1
                         and inspect.getcoroutinestate(created[0]) == inspect.CORO_CLOSED)
        self.assertFalse(body_entered.is_set())

        # Worker requests cancellation after constructing the result but before
        # the private submission can deliver it to the requesting task.
        def handoff(request):
            value = body()
            created.append(value)
            loop.call_soon_threadsafe(task.cancel)
            return value
        task = self.start(resolve_principal(handoff, self.request(), blocking_work=self.policy))
        with self.assertRaises(asyncio.CancelledError):
            await task
        await self.until(lambda: self.policy.remaining.security_remaining == 0
                         and inspect.getcoroutinestate(created[-1]) == inspect.CORO_CLOSED)
        self.assertFalse(body_entered.is_set())

        def consumed(request):
            value = body()
            created.append(value)
            return value
        task = self.start(resolve_principal(consumed, self.request(), blocking_work=self.policy))
        await asyncio.wait_for(body_entered.wait(), 2)
        self.assertEqual(self.policy.remaining.security_remaining, 0)
        task.cancel()
        with self.assertRaises(asyncio.CancelledError):
            await task
        self.assertEqual(body_finally, [True])
        self.assertTrue(all(inspect.getcoroutinestate(x) == inspect.CORO_CLOSED for x in created))
        self.assertEqual(closed, created[:2])
        sys.setprofile(previous_profile)

    async def test_cancelled_http_worker_transaction_rollback_and_recovery(self):
        hold = self.controlled()
        def failing(request):
            with self.factory.begin() as session:
                session.execute(text("INSERT INTO cancellation_probe VALUES (1)"))
                hold.block()
                raise RuntimeError("controlled failure")
        client = self.client(self.app(failing))
        task = self.start(client.get(PATH))
        await self.until(hold.entered.is_set)
        self.assertEqual(self.engine.pool.checkedout(), 1)
        task.cancel()
        task.cancel()
        with self.assertRaises(asyncio.CancelledError):
            await task
        self.assertEqual(self.policy.remaining.security_remaining, 1)
        self.assertEqual(self.engine.pool.checkedout(), 1)
        hold.close()
        await self.recovered()
        with self.engine.connect() as connection:
            self.assertEqual(connection.scalar(text("SELECT count(*) FROM cancellation_probe")), 0)
        client = self.client(self.app())
        self.assertEqual((await asyncio.wait_for(client.get(PATH, headers=PROOF), 2)).status_code, 200)

    async def test_cancelled_http_successful_worker_commits_once(self):
        hold = self.controlled()
        invocations = []

        def committed(request):
            invocations.append(get_ident())
            with self.factory.begin() as session:
                session.execute(text("INSERT INTO cancellation_probe VALUES (1)"))
                hold.block()
            return principal()

        client = self.client(self.app(committed))
        task = self.start(client.get(PATH))
        await self.until(hold.entered.is_set)
        task.cancel()
        task.cancel()
        with self.assertRaises(asyncio.CancelledError):
            await task
        self.assertEqual(self.policy.remaining.security_remaining, 1)
        self.assertEqual(self.engine.pool.checkedout(), 1)
        hold.close()
        await self.recovered()
        with self.engine.connect() as connection:
            self.assertEqual(connection.scalar(text("SELECT count(*) FROM cancellation_probe")), 1)
        self.assertEqual(len(invocations), 1)
        self.assertNotEqual(invocations[0], self.loop_thread)
        client = self.client(self.app())
        self.assertEqual((await asyncio.wait_for(client.get(PATH, headers=PROOF), 2)).status_code, 200)

    async def test_actual_asgi_disconnect_during_worker(self):
        self.hold = hold = self.controlled()
        app = self.app(observe_disconnect=True)
        disconnected = asyncio.Event()
        delivered = asyncio.Event()
        sent = []
        first = True

        async def receive():
            nonlocal first
            if first:
                first = False
                return {"type": "http.request", "body": b"", "more_body": False}
            await disconnected.wait()
            delivered.set()
            return {"type": "http.disconnect"}

        async def send(message):
            sent.append(message)

        scope = {"type": "http", "asgi": {"version": "3.0", "spec_version": "2.3"},
                 "http_version": "1.1", "method": "GET", "scheme": "http",
                 "path": PATH, "raw_path": PATH.encode(), "root_path": "", "query_string": b"",
                 "headers": [(b"cookie", f"{COOKIE}=valid".encode())],
                 "client": ("127.0.0.1", 1), "server": ("testserver", 80)}
        task = self.start(app(scope, receive, send))
        await self.until(hold.entered.is_set)
        disconnected.set()
        await asyncio.sleep(0.05)
        self.assertEqual(self.engine.pool.checkedout(), 1)
        self.assertEqual(self.policy.remaining.security_remaining, 1)
        self.hold = None
        hold.close()
        await asyncio.wait_for(task, 5)
        self.assertTrue(delivered.is_set())
        await self.recovered()
        client = self.client(self.app())
        self.assertEqual((await asyncio.wait_for(client.get(PATH, headers=PROOF), 2)).status_code, 200)
