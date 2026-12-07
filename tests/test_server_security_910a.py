from __future__ import annotations

import asyncio
from contextvars import ContextVar
from datetime import datetime, timedelta, timezone
from functools import partial, partialmethod, wraps
import gc
import inspect
import sys
import warnings
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event, Lock, Timer, get_ident
from time import monotonic
from types import GeneratorType, coroutine
import unittest
from unittest.mock import patch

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
from app.server.oidc import (
    OidcCsrfGuard, OidcRuntime, OidcSessionResolver, oidc_csrf_guard, oidc_session_auth_resolver,
)
from app.server.security import (
    ProducerRegistration, ResultConfigurationError, ResultContractError, ResultPolicy,
    _ResultHandoff, _csrf_allowed, install_authorization_middleware, resolve_principal,
    static_auth_resolver,
)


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
            # All original fixture producers are audited immediate/native forms.
            # This explicit test composition is not a production default.
            resolver_registration=ProducerRegistration(resolver, ResultPolicy.STANDARD) if staged else None,
            csrf_registration=(
                ProducerRegistration(guard, ResultPolicy.STANDARD) if staged and guard is not None else None
            ),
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

        task = self.start(resolve_principal(never, self.request(), blocking_work=self.policy,
                                   registration=ProducerRegistration(never, ResultPolicy.STANDARD)))
        task.cancel()
        with self.assertRaises(asyncio.CancelledError):
            await task

        async def cancelled_at_admission():
            asyncio.current_task().cancel()
            return await resolve_principal(never, self.request(), blocking_work=self.policy,
                                   registration=ProducerRegistration(never, ResultPolicy.STANDARD))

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
        task = self.start(resolve_principal(delayed, self.request(), blocking_work=self.policy,
                                   registration=ProducerRegistration(delayed, ResultPolicy.STANDARD)))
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
        task = self.start(resolve_principal(handoff, self.request(), blocking_work=self.policy,
                                   registration=ProducerRegistration(handoff, ResultPolicy.STANDARD)))
        with self.assertRaises(asyncio.CancelledError):
            await task
        await self.until(lambda: self.policy.remaining.security_remaining == 0
                         and inspect.getcoroutinestate(created[-1]) == inspect.CORO_CLOSED)
        self.assertFalse(body_entered.is_set())

        def consumed(request):
            value = body()
            created.append(value)
            return value
        task = self.start(resolve_principal(consumed, self.request(), blocking_work=self.policy,
                                   registration=ProducerRegistration(consumed, ResultPolicy.STANDARD)))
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

class OwnedWrapper:
    """Known producer result; its adapter owns the contained coroutine."""

    def __init__(self, body):
        self.body = body

    def __await__(self):
        return (yield from self.body.__await__())


class Ownership910AR1Tests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.policy = BlockingWork()
        self.loop = asyncio.get_running_loop()
        self.loop_thread = get_ident()
        self.tasks = []
        self.holds = []

    async def asyncTearDown(self):
        for hold in self.holds:
            hold.close()
        for task in self.tasks:
            if not task.done():
                task.cancel()
        if self.tasks:
            await asyncio.gather(*self.tasks, return_exceptions=True)
        self.policy.close()
        self.assertTrue((await self.policy.drain(5)).drained)

    def hold(self, count=1):
        hold = Hold(count)
        self.holds.append(hold)
        return hold

    def start(self, awaitable):
        task = asyncio.create_task(awaitable)
        self.tasks.append(task)
        return task

    async def until(self, predicate, timeout=5):
        deadline = monotonic() + timeout
        while not predicate():
            self.assertLess(monotonic(), deadline, "controlled condition did not occur")
            await asyncio.sleep(0.005)

    def request(self):
        return Request({"type": "http", "method": "GET", "path": PATH,
                        "headers": [], "scheme": "http", "server": ("testserver", 80)})

    async def invoke(self, registration, *, guard=False, staged=True, producer=None):
        operation = producer if producer is not None else registration.producer
        if guard:
            return await _csrf_allowed(
                operation, self.request(), self.policy if staged else None,
                registration=registration,
            )
        return await resolve_principal(
            operation, self.request(), blocking_work=self.policy if staged else None,
            registration=registration,
        )

    def standard(self, operation):
        return ProducerRegistration(operation, ResultPolicy.STANDARD)

    def owned(self, operation, disposer):
        return ProducerRegistration(operation, ResultPolicy.OWNED_CUSTOM, OwnedWrapper, disposer)

    def snapshot(self, registration, **expected):
        snapshot = registration.acknowledgements.snapshot()
        for key, value in expected.items():
            self.assertEqual(snapshot[key], value, key)
        return snapshot

    async def cancel(self, task):
        task.cancel()
        task.cancel()
        with self.assertRaises(asyncio.CancelledError):
            await task

    async def test_r1_wrapped_and_native_abandonment_both_contracts(self):
        for guard in (False, True):
            for wrapped in (False, True):
                with self.subTest(guard=guard, wrapped=wrapped):
                    hold = self.hold()
                    created, invoked, entered, disposed = [], [], [], []

                    async def body():
                        entered.append(get_ident())
                        return True if guard else principal()

                    def producer(request):
                        invoked.append(get_ident())
                        value = body()
                        created.append(value)
                        hold.block()
                        return OwnedWrapper(value) if wrapped else value

                    def dispose(value):
                        disposed.append(get_ident())
                        value.body.close()

                    registration = self.owned(producer, dispose) if wrapped else self.standard(producer)
                    with self.assertRaises(ResultConfigurationError):
                        await self.invoke(None, guard=guard, producer=producer)
                    self.assertEqual(invoked, [])
                    self.assertEqual(self.policy.remaining.security_remaining, 0)
                    with warnings.catch_warnings(record=True) as observed:
                        warnings.simplefilter("always", RuntimeWarning)
                        task = self.start(self.invoke(registration, guard=guard))
                        await self.until(hold.entered.is_set)
                        self.assertEqual(inspect.getcoroutinestate(created[0]), inspect.CORO_CREATED)
                        await self.cancel(task)
                        self.assertEqual(self.policy.remaining.security_remaining, 1)
                        self.snapshot(registration, published=0, claimed=0, disposal_attempts=0)
                        hold.close()
                        await self.until(lambda: self.policy.remaining.security_remaining == 0
                                         and registration.acknowledgements.snapshot()["disposed"] == 1)
                        self.assertEqual(inspect.getcoroutinestate(created[0]), inspect.CORO_CLOSED)
                        self.assertEqual(len(invoked), 1)
                        self.assertNotEqual(invoked[0], self.loop_thread)
                        self.assertEqual(entered, [])
                        self.assertEqual(disposed, [self.loop_thread] if wrapped else [])
                        self.snapshot(registration, published=1, pending=0, claimed=0,
                                      disposal_attempts=1, disposed=1, unresolved=0)
                        created.clear()
                        gc.collect()  # Diagnostic warning observation only.
                        self.assertFalse(any("was never awaited" in str(w.message) for w in observed))

    async def test_r1_owned_consumption_result_error_and_cancel_both_contracts(self):
        for guard in (False, True):
            for outcome in ("result", "error", "cancel"):
                with self.subTest(guard=guard, outcome=outcome):
                    calls, disposals, created, finalized = [], [], [], []
                    entered = asyncio.Event()
                    error = ValueError("controlled body failure")
                    answer = True if guard else principal()

                    async def body():
                        calls.append(("body", get_ident(), CONTEXT.get()))
                        entered.set()
                        try:
                            if outcome == "cancel":
                                await asyncio.Event().wait()
                            if outcome == "error":
                                raise error
                            return answer
                        finally:
                            finalized.append(True)

                    def producer(request):
                        calls.append(("producer", get_ident(), CONTEXT.get()))
                        value = OwnedWrapper(body())
                        created.append(value)
                        return value

                    def dispose(value):
                        disposals.append(value)
                        value.body.close()

                    registration = self.owned(producer, dispose)
                    context = CONTEXT.set("owned-context")
                    try:
                        task = self.start(self.invoke(registration, guard=guard))
                        await asyncio.wait_for(entered.wait(), 2)
                        self.assertEqual(self.policy.remaining.security_remaining, 0)
                        if outcome == "cancel":
                            await self.cancel(task)
                        elif outcome == "error":
                            with self.assertRaises(ValueError) as caught:
                                await task
                            self.assertIs(caught.exception, error)
                        else:
                            self.assertIs(await task, answer)
                    finally:
                        CONTEXT.reset(context)
                    self.assertEqual([x[0] for x in calls], ["producer", "body"])
                    self.assertNotEqual(calls[0][1], self.loop_thread)
                    self.assertEqual(calls[1][1], self.loop_thread)
                    self.assertTrue(all(x[2] == "owned-context" for x in calls))
                    self.assertEqual(finalized, [True])
                    self.assertEqual(disposals, [])
                    self.assertEqual(inspect.getcoroutinestate(created[0].body), inspect.CORO_CLOSED)
                    self.snapshot(registration, published=1, pending=0, claimed=1,
                                  disposal_attempts=0, disposed=0, unresolved=0)

    async def test_r1_publication_before_claim_private_owner_and_capacity(self):
        # Pause after actual publication, before worker completion. Cancellation
        # of the private owner makes delivery fail, not the worker finish.
        for private in (False, True):
            hold = self.hold()
            others = self.hold(3)
            other_tasks = [self.start(self.policy.run_security(others.block)) for _ in range(3)]
            await self.until(others.entered.is_set)
            before_owners = set(self.policy._security._owned)
            created, disposed, entered = [], [], []

            async def body():
                entered.append(True)
                return principal()

            def producer(request):
                value = OwnedWrapper(body())
                created.append(value)
                return value

            def dispose(value):
                disposed.append((get_ident(), self.policy.remaining.security_remaining))
                value.body.close()

            registration = self.owned(producer, dispose)
            original = _ResultHandoff.publish

            def paused(cell, value):
                original(cell, value)
                if cell._registration is registration:
                    hold.block()

            try:
                with patch.object(_ResultHandoff, "publish", paused):
                    task = self.start(self.invoke(registration))
                    await self.until(hold.entered.is_set)
                    self.snapshot(registration, published=1, pending=1, claimed=0)
                    self.assertEqual(self.policy.remaining.security_remaining, 4)
                    if private:
                        owner, = self.policy._security._owned - before_owners
                        owner.cancel()
                        owner.cancel()
                        with self.assertRaises(asyncio.CancelledError):
                            await task
                    else:
                        await self.cancel(task)
                    self.assertEqual(disposed, [(self.loop_thread, 4)])
                    self.assertEqual(inspect.getcoroutinestate(created[0].body), inspect.CORO_CLOSED)
                    self.assertEqual(entered, [])
                    self.assertEqual(self.policy.remaining.security_remaining, 4)
                    self.snapshot(registration, pending=0, claimed=0, disposal_attempts=1, disposed=1)
                    hold.close()
                    others.close()
                    await asyncio.gather(*other_tasks)
                    await self.until(lambda: self.policy.remaining.security_remaining == 0)
            finally:
                hold.close()
                others.close()

    async def test_r1_anyio_cancellation_and_late_worker_failure(self):
        for fail in (False, True):
            hold = self.hold()
            created, disposed, entered = [], [], []

            async def body():
                entered.append(True)
                return True

            def producer(request):
                if not fail:
                    created.append(OwnedWrapper(body()))
                hold.block()
                if fail:
                    raise RuntimeError("controlled worker failure")
                return created[0]

            def dispose(value):
                disposed.append(get_ident())
                value.body.close()

            registration = self.owned(producer, dispose)
            async with anyio.create_task_group() as group:
                group.start_soon(self.invoke_guard, registration)
                await self.until(hold.entered.is_set)
                group.cancel_scope.cancel()
            self.assertEqual(self.policy.remaining.security_remaining, 1)
            hold.close()
            await self.until(lambda: self.policy.remaining.security_remaining == 0)
            if fail:
                self.snapshot(registration, published=0, claimed=0, disposal_attempts=0)
                self.assertEqual(disposed, [])
            else:
                await self.until(lambda: registration.acknowledgements.snapshot()["disposed"] == 1)
                self.assertEqual(inspect.getcoroutinestate(created[0].body), inspect.CORO_CLOSED)
                self.snapshot(registration, pending=0, claimed=0, disposal_attempts=1, disposed=1)
                self.assertEqual(disposed, [self.loop_thread])
            self.assertEqual(entered, [])

    async def invoke_guard(self, registration):
        return await self.invoke(registration, guard=True)

    async def test_r1_native_methods_partial_and_legacy_opaque_compatibility(self):
        calls = []
        answer = principal()

        class NativeMethod:
            async def run(instance, request):
                calls.append(("native", get_ident(), CONTEXT.get()))
                return answer

        async def body():
            calls.append(("body", get_ident(), CONTEXT.get()))
            return answer

        def wrapper(request, *, marker):
            calls.append((marker, get_ident(), CONTEXT.get()))
            return body()

        def opaque(request):
            calls.append(("legacy", get_ident(), CONTEXT.get()))
            return OwnedWrapper(body())

        context = CONTEXT.set("placement")
        try:
            method = NativeMethod().run
            self.assertIs(await self.invoke(self.standard(method)), answer)
            self.assertIs(await self.invoke(self.standard(partial(wrapper, marker="partial"))), answer)
            self.assertIs(await self.invoke(None, staged=False, producer=opaque), answer)
            static = static_auth_resolver(answer)
            self.assertIs(await self.invoke(self.standard(static)), answer)
        finally:
            CONTEXT.reset(context)
        self.assertEqual([x[0] for x in calls], ["native", "partial", "body", "legacy", "body"])
        self.assertTrue(all(x[2] == "placement" for x in calls))
        self.assertEqual([x[1] == self.loop_thread for x in calls], [True, False, True, True, True])

    async def test_r1_borrowed_future_and_task_abandonment_and_consumption(self):
        for task_source in (False, True):
            for stage in ("preclaim", "claimed", "result", "error", "owner_cancel"):
                with self.subTest(task_source=task_source, stage=stage):
                    hold = self.hold() if stage == "preclaim" else None
                    owner_gate = asyncio.Event()
                    owner_observations = []
                    producer_calls = []
                    failure = LookupError("controlled owner failure")
                    answer = principal()
                    fail = stage in {"preclaim", "error"}

                    async def work():
                        await owner_gate.wait()
                        if fail:
                            raise failure
                        return answer

                    source = self.start(work()) if task_source else self.loop.create_future()

                    def observe(done):
                        owner_observations.append("cancelled" if done.cancelled() else done.exception())

                    source.add_done_callback(observe)

                    def producer(request):
                        producer_calls.append(get_ident())
                        if hold is not None:
                            hold.block()
                        return source

                    registration = ProducerRegistration(
                        producer, ResultPolicy.BORROWED_FUTURE,
                        external_owner={"source": source, "outcomes": owner_observations},
                    )
                    waiter = self.start(self.invoke(registration))
                    if stage == "preclaim":
                        await self.until(hold.entered.is_set)
                        await self.cancel(waiter)
                        self.assertEqual(self.policy.remaining.security_remaining, 1)
                        hold.close()
                        await self.until(lambda: registration.acknowledgements.snapshot()["discarded"] == 1)
                        self.snapshot(registration, pending=0, claimed=0, disposal_attempts=0)
                    else:
                        await self.until(lambda: registration.acknowledgements.snapshot()["claimed"] == 1)
                        if stage == "claimed":
                            await self.cancel(waiter)
                        self.snapshot(registration, pending=0, claimed=1, disposal_attempts=0)
                    self.assertFalse(source.done())
                    self.assertFalse(source.cancelled())
                    if stage == "owner_cancel":
                        source.cancel()
                        with self.assertRaises(asyncio.CancelledError):
                            await waiter
                    elif task_source:
                        owner_gate.set()
                    elif fail:
                        source.set_exception(failure)
                    else:
                        source.set_result(answer)
                    if stage == "result":
                        self.assertIs(await waiter, answer)
                    elif stage == "error":
                        with self.assertRaises(LookupError) as caught:
                            await waiter
                        self.assertIs(caught.exception, failure)
                    await self.until(lambda: len(owner_observations) == 1
                                     and self.policy.remaining.security_remaining == 0)
                    self.assertEqual(owner_observations,
                                     ["cancelled" if stage == "owner_cancel" else failure if fail else None])
                    self.assertEqual(len(producer_calls), 1)
                    self.assertNotEqual(producer_calls[0], self.loop_thread)

    async def test_r1_borrowed_wrong_loop_and_legacy_cancellation(self):
        other_loop = asyncio.new_event_loop()
        other = other_loop.create_future()
        try:
            def producer(request):
                return other
            registration = ProducerRegistration(
                producer, ResultPolicy.BORROWED_FUTURE, external_owner=other,
            )
            with self.assertRaises(ResultContractError):
                await self.invoke(registration)
            self.snapshot(registration, published=1, pending=0, claimed=0, violations=1, unresolved=1)
            self.assertFalse(other.done())
        finally:
            other.cancel()
            other_loop.close()

        legacy = self.loop.create_future()
        entered = asyncio.Event()

        def old_producer(request):
            entered.set()
            return legacy

        waiter = self.start(self.invoke(None, staged=False, producer=old_producer))
        await asyncio.wait_for(entered.wait(), 2)
        await self.cancel(waiter)
        self.assertTrue(legacy.cancelled())

    async def test_r1_invalid_registration_precedes_prechecks_and_admission(self):
        called = []

        def producer(request):
            called.append(True)
            return principal()

        async def native(request):
            called.append(True)
            return principal()

        async def async_disposer(value):
            return None

        invalid = (
            None,
            ProducerRegistration(producer, "unknown"),
            self.standard(lambda request: None),
            ProducerRegistration(producer, ResultPolicy.OWNED_CUSTOM),
            ProducerRegistration(producer, ResultPolicy.OWNED_CUSTOM, OwnedWrapper, async_disposer),
            ProducerRegistration(producer, ResultPolicy.OWNED_CUSTOM, asyncio.Future, lambda value: None),
            ProducerRegistration(producer, ResultPolicy.BORROWED_FUTURE),
            ProducerRegistration(producer, ResultPolicy.STANDARD, external_owner=object()),
        )
        for registration in invalid:
            with self.assertRaises(ResultConfigurationError):
                await self.invoke(registration, producer=producer)
            with self.assertRaises(ResultConfigurationError):
                install_authorization_middleware(
                    FastAPI(), producer, blocking_work=self.policy, resolver_registration=registration,
                )
        with self.assertRaises(ResultConfigurationError):
            await self.invoke(ProducerRegistration(native, ResultPolicy.BORROWED_FUTURE, external_owner=object()))
        resolver = oidc_session_auth_resolver(COOKIE)
        guard = oidc_csrf_guard(OidcRuntime(client=None, cookie_name=COOKIE, csrf_cookie_name=CSRF))
        with patch.object(OidcSessionResolver, "session_token", side_effect=AssertionError("precheck ran")):
            with self.assertRaises(ResultConfigurationError):
                await resolve_principal(resolver, self.request(), blocking_work=self.policy)
        with patch.object(OidcCsrfGuard, "precheck", side_effect=AssertionError("precheck ran")):
            with self.assertRaises(ResultConfigurationError):
                await _csrf_allowed(guard, self.request(), self.policy)
        with self.assertRaises(ResultConfigurationError):
            install_authorization_middleware(
                FastAPI(), producer, csrf_guard=guard, blocking_work=self.policy,
                resolver_registration=self.standard(producer),
            )
        self.assertEqual(called, [])
        self.assertEqual(self.policy.remaining.security_remaining, 0)

    async def test_r1_runtime_violations_fail_closed_and_no_inferred_disposal(self):
        created, entered, protected = [], [], []

        async def body():
            entered.append(True)
            return principal()

        def undeclared(request):
            value = OwnedWrapper(body())
            created.append(value.body)
            return value

        def wrong_immediate(request):
            return 1

        async def nested(request):
            value = body()
            created.append(value)
            return value

        for operation in (undeclared, wrong_immediate, nested):
            registration = self.standard(operation)
            app = FastAPI()
            install_authorization_middleware(
                app, operation, blocking_work=self.policy, resolver_registration=registration,
            )

            @app.get(PATH)
            async def endpoint():
                protected.append(True)
                return {}

            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app, raise_app_exceptions=False),
                base_url="http://testserver",
            ) as client:
                response = await client.get(PATH)
                self.assertEqual(response.status_code, 500)
                self.assertNotIn("retry-after", response.headers)
                self.assertNotIn("set-cookie", response.headers)
            self.snapshot(registration, violations=1, disposal_attempts=0)
        self.assertEqual(protected, [])
        self.assertEqual(entered, [])
        self.assertTrue(all(inspect.getcoroutinestate(x) == inspect.CORO_CREATED for x in created))
        for value in created:
            value.close()

        async def suspended_body():
            await asyncio.sleep(0)
            return principal()

        suspended = suspended_body()
        suspended.send(None)
        self.assertEqual(inspect.getcoroutinestate(suspended), inspect.CORO_SUSPENDED)
        try:
            def invalid_native(request):
                return suspended
            registration = self.standard(invalid_native)
            with self.assertRaises(ResultContractError):
                await self.invoke(registration)
            self.snapshot(registration, violations=1, claimed=0, disposal_attempts=0)
            self.assertEqual(inspect.getcoroutinestate(suspended), inspect.CORO_SUSPENDED)
        finally:
            suspended.close()

        async def authorized(request):
            return principal()

        app = FastAPI()
        guard_registration = self.standard(wrong_immediate)
        install_authorization_middleware(
            app, authorized, csrf_guard=wrong_immediate, blocking_work=self.policy,
            resolver_registration=self.standard(authorized), csrf_registration=guard_registration,
        )

        @app.post(MUTATE)
        async def forbidden():
            protected.append(True)
            return {}

        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app, raise_app_exceptions=False),
            base_url="http://testserver",
        ) as client:
            response = await client.post(MUTATE)
            self.assertEqual(response.status_code, 500)
            self.assertNotIn("retry-after", response.headers)
            self.assertNotIn("set-cookie", response.headers)
        self.snapshot(guard_registration, violations=1, disposal_attempts=0)
        self.assertEqual(protected, [])

    async def test_r1_disposer_failures_preserve_cancellation_and_unresolved(self):
        for failure in ("raise", "return"):
            for early in (False, True):
                hold = self.hold()
                created, attempts = [], []

                async def body():
                    self.fail("abandoned owned body executed")

                def producer(request):
                    value = OwnedWrapper(body())
                    created.append(value)
                    if not early:
                        hold.block()
                    return value

                def disposer(value):
                    attempts.append(get_ident())
                    if failure == "raise":
                        raise RuntimeError("controlled disposer failure")
                    return False

                registration = self.owned(producer, disposer)
                original = _ResultHandoff.publish

                def paused(cell, value):
                    original(cell, value)
                    if early and cell._registration is registration:
                        hold.block()

                with patch.object(_ResultHandoff, "publish", paused):
                    waiter = self.start(self.invoke(registration))
                    await self.until(hold.entered.is_set)
                    waiter.cancel("original cancellation")
                    with self.assertRaises(asyncio.CancelledError) as cancelled:
                        await waiter
                    self.assertEqual(cancelled.exception.args, ("original cancellation",))
                    if early:
                        self.snapshot(registration, pending=0, disposal_failures=1, unresolved=1)
                    hold.close()
                    await self.until(lambda: self.policy.remaining.security_remaining == 0
                                     and registration.acknowledgements.snapshot()["unresolved"] == 1)
                self.snapshot(registration, pending=0, claimed=0, disposal_attempts=1,
                              disposed=0, disposal_failures=1, unresolved=1)
                self.assertEqual(attempts, [self.loop_thread])
                self.assertEqual(inspect.getcoroutinestate(created[0].body), inspect.CORO_CREATED)
                created[0].body.close()  # Diagnostic producer-fixture cleanup only.

    async def test_r1_closing_drain_and_delayed_or_rejected_acknowledgement(self):
        for reject in (False, True):
            policy = BlockingWork()
            hold = self.hold()
            callbacks, created, attempts, entered = [], [], [], []

            async def body():
                entered.append(True)
                return principal()

            def producer(request):
                value = OwnedWrapper(body())
                created.append(value)
                hold.block()
                return value

            def dispose(value):
                attempts.append(get_ident())
                value.body.close()

            registration = self.owned(producer, dispose)
            real_schedule = self.loop.call_soon_threadsafe

            def schedule(callback, *args, **kwargs):
                if type(getattr(callback, "__self__", None)) is _ResultHandoff:
                    if reject:
                        raise RuntimeError("controlled delivery rejection")
                    callbacks.append((callback, args))
                    return None
                return real_schedule(callback, *args, **kwargs)

            with patch.object(self.loop, "call_soon_threadsafe", schedule):
                waiter = self.start(resolve_principal(
                    producer, self.request(), blocking_work=policy, registration=registration,
                ))
                await self.until(hold.entered.is_set)
                policy.close()
                await self.cancel(waiter)
                self.assertEqual((await policy.drain(0.01)).security_remaining, 1)
                hold.close()
                self.assertTrue((await policy.drain(5)).drained)
                self.assertEqual(attempts, [])
                self.assertEqual(entered, [])
                self.assertEqual(inspect.getcoroutinestate(created[0].body), inspect.CORO_CREATED)
                if reject:
                    self.snapshot(registration, pending=0, scheduling_failures=1, unresolved=1,
                                  disposed=0, disposal_attempts=0, scheduled=0)
                    created[0].body.close()
                else:
                    self.snapshot(registration, pending=1, scheduled=1, disposed=0, disposal_attempts=0)
                    self.assertEqual(len(callbacks), 1)
                    callback, args = callbacks[0]
                    callback(*args)
                    callback(*args)
                    self.assertEqual(attempts, [self.loop_thread])
                    self.assertEqual(inspect.getcoroutinestate(created[0].body), inspect.CORO_CLOSED)
                    self.snapshot(registration, pending=0, claimed=0, disposal_attempts=1, disposed=1)
                self.assertEqual(policy.remaining.security_remaining, 0)

    async def test_r1_failed_entry_before_claim_preserves_original_error(self):
        for published in (False, True):
            created, entered = [], []
            failure = LookupError("controlled publication failure")

            async def native(request):
                entered.append(True)
                return principal()

            registration = self.standard(native)
            publish = _ResultHandoff.publish

            def fail(cell, value):
                created.append(value)
                if published:
                    publish(cell, value)
                raise failure

            with patch.object(_ResultHandoff, "publish", fail):
                with self.assertRaises(LookupError) as caught:
                    await self.invoke(registration)
            self.assertIs(caught.exception, failure)
            self.assertEqual(entered, [])
            self.assertEqual(inspect.getcoroutinestate(created[0]), inspect.CORO_CLOSED)
            self.snapshot(registration, published=int(published), pending=0, claimed=0,
                          disposal_attempts=1, disposed=1, unresolved=0)
            self.assertEqual(self.policy.remaining.security_remaining, 0)

        created, disposed = [], []

        async def body():
            self.fail("unclaimed owned body must not execute")

        def producer(request):
            wrapped = OwnedWrapper(body())
            created.append(wrapped)
            return wrapped

        def dispose(value):
            disposed.append(get_ident())
            value.body.close()

        registration = self.owned(producer, dispose)
        failure = LookupError("controlled claim failure")
        with patch.object(_ResultHandoff, "claim", side_effect=failure):
            with self.assertRaises(LookupError) as caught:
                await self.invoke(registration)
        self.assertIs(caught.exception, failure)
        self.assertEqual(disposed, [self.loop_thread])
        self.assertEqual(inspect.getcoroutinestate(created[0].body), inspect.CORO_CLOSED)
        self.snapshot(registration, published=1, pending=0, claimed=0,
                      disposal_attempts=1, disposed=1, unresolved=0)
        self.assertEqual(self.policy.remaining.security_remaining, 0)

    async def test_r1_all_policies_immediate_and_borrowed_guard(self):
        for guard in (False, True):
            answer = False if guard else None
            calls = []

            def immediate(request):
                calls.append(get_ident())
                return answer

            def dispose(value):
                self.fail("immediate result must not be disposed")

            for registration in (
                self.standard(immediate), self.owned(immediate, dispose),
                ProducerRegistration(immediate, ResultPolicy.BORROWED_FUTURE, external_owner=object()),
            ):
                self.assertIs(await self.invoke(registration, guard=guard), answer)
                self.snapshot(registration, published=1, claimed=1, pending=0, disposal_attempts=0)
            self.assertEqual(len(calls), 3)
            self.assertTrue(all(thread != self.loop_thread for thread in calls))

        source = self.loop.create_future()
        outcomes = []
        owner = {"source": source, "outcomes": outcomes}
        source.add_done_callback(lambda future: outcomes.append(future.result()))

        def guard_producer(request):
            return source

        registration = ProducerRegistration(guard_producer, ResultPolicy.BORROWED_FUTURE,
                                            external_owner=owner)
        waiter = self.start(self.invoke(registration, guard=True))
        await self.until(lambda: registration.acknowledgements.snapshot()["claimed"] == 1)
        await self.cancel(waiter)
        self.assertFalse(source.done())
        source.set_result(False)
        self.assertIs(await self.invoke(registration, guard=True), False)
        await self.until(lambda: outcomes == [False])
        self.snapshot(registration, published=2, claimed=2, pending=0, disposal_attempts=0)

    def _r2_compose(self, registration, *, guard):
        app = FastAPI()
        if guard:
            resolver = static_auth_resolver(principal())
            install_authorization_middleware(
                app, resolver, csrf_guard=registration.producer,
                blocking_work=self.policy, resolver_registration=self.standard(resolver),
                csrf_registration=registration,
            )
        else:
            install_authorization_middleware(
                app, registration.producer, blocking_work=self.policy,
                resolver_registration=registration,
            )
        return app

    async def test_r2_deferred_disposer_declarations_rejected_before_all_boundaries(self):
        producer_calls, created, body_calls, disposer_bodies = [], [], [], []

        async def async_dispose(*args):
            disposer_bodies.append("coroutine")

        def generator_dispose(*args):
            disposer_bodies.append("generator")
            yield None

        async def async_generator_dispose(*args):
            disposer_bodies.append("async_generator")
            yield None

        forms = []
        for label, operation in (
            ("coroutine", async_dispose), ("generator", generator_dispose),
            ("async_generator", async_generator_dispose),
        ):
            class Instance:
                __call__ = operation
                dispose = operation

            class Static:
                __call__ = staticmethod(operation)

            class ClassMethod:
                __call__ = classmethod(operation)

            class PartialMethod:
                __call__ = partialmethod(operation)
                dispose = partialmethod(operation)

            class PartialAttribute:
                __call__ = partial(operation)

            class WrappedInstance:
                __call__ = staticmethod(partial(Instance()))

            class InheritedPartial(partial):
                pass

            class OverridePartial(partial):
                __call__ = operation

            class NoDynamicLookup(partial):
                def __getattribute__(self, name):
                    raise AssertionError("disposer attribute lookup executed")

            instance = Instance()
            inner = partial(instance)
            inner.keep_binding = True  # Retain a real nested partial, not flattening.
            nested = partial(inner)
            self.assertIs(nested.func, inner)
            pm = PartialMethod()
            for form, disposer in (
                ("function", operation), ("bound_method", instance.dispose),
                ("instance", instance), ("partial_function", partial(operation)),
                ("partial_method", partial(instance.dispose)),
                ("partial_instance", partial(instance)), ("nested_partial", nested),
                ("function_call", operation.__call__),
                ("partial_call", partial(instance).__call__),
                ("static_instance", Static()), ("class_instance", ClassMethod()),
                ("partialmethod_instance", pm), ("partialmethod_bound", pm.dispose),
                ("partialmethod_unbound", partial(PartialMethod.dispose, pm)),
                ("partial_attribute", PartialAttribute()),
                ("wrapped_instance", WrappedInstance()),
                ("inherited_partial", InheritedPartial(instance)),
                ("override_partial", OverridePartial(lambda value: None)),
                ("no_dynamic_lookup", NoDynamicLookup(instance)),
            ):
                forms.append((label + "_" + form, disposer))

        @coroutine
        def generator_coroutine_dispose(value):
            disposer_bodies.append("generator_coroutine")
            yield None

        @inspect.markcoroutinefunction
        def marked_dispose(value):
            disposer_bodies.append("marked")
            return async_dispose(value)

        forms.extend((("generator_coroutine", generator_coroutine_dispose),
                      ("marked", marked_dispose)))

        async def body():
            body_calls.append(True)
            return principal()

        def producer(request):
            producer_calls.append(True)
            result = OwnedWrapper(body())
            created.append(result)
            return result

        known_resolver = oidc_session_auth_resolver(COOKIE)
        known_guard = oidc_csrf_guard(OidcRuntime(client=None, cookie_name=COOKIE, csrf_cookie_name=CSRF))
        with (
            patch.object(BlockingWork, "run_security", side_effect=AssertionError("admission reached")) as admission,
            patch.object(_ResultHandoff, "publish", side_effect=AssertionError("publication reached")) as publish,
            patch.object(_ResultHandoff, "_dispose_owned", side_effect=AssertionError("disposal reached")) as dispose,
            patch.object(OidcSessionResolver, "session_token", side_effect=AssertionError("resolver precheck reached")) as precheck_resolver,
            patch.object(OidcCsrfGuard, "precheck", side_effect=AssertionError("guard precheck reached")) as precheck_guard,
            patch.object(OidcSessionResolver, "__call__", side_effect=AssertionError("resolver invoked")) as call_resolver,
            patch.object(OidcCsrfGuard, "__call__", side_effect=AssertionError("guard invoked")) as call_guard,
            warnings.catch_warnings(record=True) as observed,
        ):
            warnings.simplefilter("always", RuntimeWarning)
            for label, disposer in forms:
                for guard in (False, True):
                    for operation in (producer, known_guard if guard else known_resolver):
                        with self.subTest(form=label, guard=guard, oidc=operation is not producer):
                            registration = self.owned(operation, disposer)
                            with self.assertRaises(ResultConfigurationError):
                                self._r2_compose(registration, guard=guard)
                            with self.assertRaises(ResultConfigurationError):
                                await self.invoke(registration, guard=guard)
                            self.assertTrue(all(value == 0 for value in registration.acknowledgements.snapshot().values()))
                            self.assertEqual(self.policy.remaining.security_remaining, 0)
            for boundary in (admission, publish, dispose, precheck_resolver, precheck_guard,
                             call_resolver, call_guard):
                boundary.assert_not_called()
            self.assertEqual((producer_calls, created, body_calls, disposer_bodies), ([], [], [], []))
            gc.collect()  # Diagnostic observation only; no cleanup path is invoked.
            self.assertFalse(any("was never awaited" in str(w.message) for w in observed))

    async def test_r2_synchronous_disposer_forms_consume_and_abandon_both_contracts(self):
        for guard in (False, True):
            for abandoned in (False, True):
                for form in ("function", "bound", "instance", "partial", "partial_instance",
                             "nested", "partialmethod_bound", "partialmethod_unbound",
                             "static", "class", "sync_wrapper", "override_partial",
                             "no_dynamic_lookup", "opaque_descriptor"):
                    with self.subTest(guard=guard, abandoned=abandoned, form=form):
                        hold = self.hold() if abandoned else None
                        answer = True if guard else principal()
                        calls, created, bodies, attempts, bindings = [], [], [], [], []

                        async def body():
                            bodies.append(get_ident())
                            return answer

                        def producer(request):
                            calls.append(get_ident())
                            value = OwnedWrapper(body())
                            created.append(value)
                            if hold is not None:
                                hold.block()
                            return value

                        def dispose(value):
                            attempts.append(get_ident())
                            self.assertIs(value, created[0])
                            value.body.close()

                        class Sync:
                            def __call__(self, value):
                                dispose(value)

                            dispose_bound = __call__
                            dispose_partial = partialmethod(__call__)

                        class Static:
                            __call__ = staticmethod(dispose)

                        class ClassMethod:
                            @classmethod
                            def __call__(cls, value):
                                dispose(value)

                        async def lazy_metadata(value):
                            self.fail("metadata is not the actual invocation")

                        @wraps(lazy_metadata)
                        def sync_wrapper(value):
                            dispose(value)

                        class OverridePartial(partial):
                            def __call__(self, value):
                                dispose(value)

                        class NoDynamicLookup:
                            def __getattribute__(self, name):
                                raise AssertionError("disposer attribute lookup executed")

                            def __call__(self, value):
                                dispose(value)

                        class OpaqueDescriptor:
                            def __get__(self, instance, owner):
                                bindings.append(get_ident())
                                return dispose

                            async def __call__(self, value):
                                self.fail("descriptor's own callable must not be invoked")

                        class WithDescriptor:
                            __call__ = OpaqueDescriptor()

                        instance = Sync()
                        inner = partial(instance)
                        inner.keep_binding = True
                        nested = partial(inner)
                        self.assertIs(nested.func, inner)
                        disposer = {
                            "function": dispose, "bound": instance.dispose_bound,
                            "instance": instance, "partial": partial(dispose),
                            "partial_instance": partial(instance), "nested": nested,
                            "partialmethod_bound": instance.dispose_partial,
                            "partialmethod_unbound": partial(Sync.dispose_partial, instance),
                            "static": Static(), "class": ClassMethod(),
                            "sync_wrapper": sync_wrapper,
                            "override_partial": OverridePartial(lazy_metadata),
                            "no_dynamic_lookup": NoDynamicLookup(),
                            "opaque_descriptor": WithDescriptor(),
                        }[form]
                        registration = self.owned(producer, disposer)
                        app = self._r2_compose(registration, guard=guard)
                        self.assertEqual((calls, created, bodies, attempts, bindings), ([], [], [], [], []))
                        with warnings.catch_warnings(record=True) as observed:
                            warnings.simplefilter("always", RuntimeWarning)
                            if abandoned:
                                task = self.start(self.invoke(registration, guard=guard))
                                await self.until(hold.entered.is_set)
                                self.assertEqual(inspect.getcoroutinestate(created[0].body), inspect.CORO_CREATED)
                                await self.cancel(task)
                                self.assertEqual(self.policy.remaining.security_remaining, 1)
                                self.assertEqual(attempts, [])
                                hold.close()
                                await self.until(lambda: self.policy.remaining.security_remaining == 0
                                                 and registration.acknowledgements.snapshot()["disposed"] == 1)
                                self.assertEqual(attempts, [self.loop_thread])
                                self.assertEqual(bodies, [])
                                self.snapshot(registration, published=1, pending=0, claimed=0,
                                              disposal_attempts=1, disposed=1, unresolved=0)
                            else:
                                protected = []

                                @app.get(PATH)
                                @app.post(MUTATE)
                                async def endpoint():
                                    protected.append(True)
                                    return {}

                                async with httpx.AsyncClient(
                                    transport=httpx.ASGITransport(app=app), base_url="http://testserver",
                                ) as client:
                                    response = await client.request("POST" if guard else "GET", MUTATE if guard else PATH)
                                self.assertEqual(response.status_code, 200)
                                self.assertEqual(protected, [True])
                                self.assertEqual(bodies, [self.loop_thread])
                                self.assertEqual(attempts, [])
                                self.snapshot(registration, published=1, pending=0, claimed=1,
                                              disposal_attempts=0, disposed=0, unresolved=0)
                            self.assertEqual(len(calls), 1)
                            self.assertNotEqual(calls[0], self.loop_thread)
                            self.assertEqual(len(created), 1)
                            self.assertEqual(inspect.getcoroutinestate(created[0].body), inspect.CORO_CLOSED)
                            self.assertEqual(bindings, [self.loop_thread] if abandoned and form == "opaque_descriptor" else [])
                            self.assertEqual(self.policy.remaining.security_remaining, 0)
                            self.assertFalse(any("was never awaited" in str(w.message) for w in observed))

    async def test_r2_generator_based_owned_result_with_explicit_sync_adapter(self):
        for guard in (False, True):
            for abandoned in (False, True):
                with self.subTest(guard=guard, abandoned=abandoned):
                    hold = self.hold() if abandoned else None
                    answer = True if guard else principal()
                    created, calls, bodies, attempts = [], [], [], []

                    async def body():
                        bodies.append(get_ident())
                        return answer

                    @coroutine
                    def adapted(inner):
                        return (yield from inner.__await__())

                    def producer(request):
                        calls.append(get_ident())
                        inner = body()
                        result = adapted(inner)
                        created.append((result, inner))
                        if hold is not None:
                            hold.block()
                        return result

                    def dispose(value):
                        attempts.append(get_ident())
                        result, inner = created[0]
                        self.assertIs(value, result)
                        # The known adapter owns both objects. Closing only an
                        # unstarted generator does not close its native body.
                        result.close()
                        inner.close()

                    registration = ProducerRegistration(
                        producer, ResultPolicy.OWNED_CUSTOM, GeneratorType, partial(dispose),
                    )
                    self._r2_compose(registration, guard=guard)
                    with warnings.catch_warnings(record=True) as observed:
                        warnings.simplefilter("always", RuntimeWarning)
                        if abandoned:
                            task = self.start(self.invoke(registration, guard=guard))
                            await self.until(hold.entered.is_set)
                            self.assertEqual(inspect.getgeneratorstate(created[0][0]), inspect.GEN_CREATED)
                            self.assertEqual(inspect.getcoroutinestate(created[0][1]), inspect.CORO_CREATED)
                            await self.cancel(task)
                            self.assertEqual(self.policy.remaining.security_remaining, 1)
                            hold.close()
                            await self.until(lambda: self.policy.remaining.security_remaining == 0
                                             and registration.acknowledgements.snapshot()["disposed"] == 1)
                            self.assertEqual(attempts, [self.loop_thread])
                            self.assertEqual(bodies, [])
                            self.snapshot(registration, published=1, pending=0, claimed=0,
                                          disposal_attempts=1, disposed=1, unresolved=0)
                        else:
                            self.assertIs(await self.invoke(registration, guard=guard), answer)
                            self.assertEqual(bodies, [self.loop_thread])
                            self.assertEqual(attempts, [])
                            self.snapshot(registration, published=1, pending=0, claimed=1,
                                          disposal_attempts=0, disposed=0, unresolved=0)
                        self.assertEqual(len(calls), 1)
                        self.assertNotEqual(calls[0], self.loop_thread)
                        self.assertEqual(inspect.getgeneratorstate(created[0][0]), inspect.GEN_CLOSED)
                        self.assertEqual(inspect.getcoroutinestate(created[0][1]), inspect.CORO_CLOSED)
                        self.assertFalse(any("was never awaited" in str(w.message) for w in observed))

    async def test_r2_valid_sync_disposer_runtime_failures_preserve_original_outcome(self):
        for guard in (False, True):
            for failure in ("raise", "return"):
                for trigger in ("cancel", "claim_error"):
                    with self.subTest(guard=guard, failure=failure, trigger=trigger):
                        hold = self.hold() if trigger == "cancel" else None
                        created, calls, attempts, bodies = [], [], [], []
                        original = LookupError("controlled claim failure")

                        async def body():
                            bodies.append(True)
                            return True if guard else principal()

                        def producer(request):
                            calls.append(get_ident())
                            value = OwnedWrapper(body())
                            created.append(value)
                            if hold is not None:
                                hold.block()
                            return value

                        def dispose(value):
                            attempts.append(get_ident())
                            if failure == "raise":
                                raise RuntimeError("controlled disposer failure")
                            return False

                        registration = self.owned(producer, partial(dispose))
                        self._r2_compose(registration, guard=guard)
                        try:
                            if trigger == "cancel":
                                task = self.start(self.invoke(registration, guard=guard))
                                await self.until(hold.entered.is_set)
                                task.cancel("original cancellation")
                                with self.assertRaises(asyncio.CancelledError) as caught:
                                    await task
                                self.assertEqual(caught.exception.args, ("original cancellation",))
                                self.assertEqual(self.policy.remaining.security_remaining, 1)
                                hold.close()
                            else:
                                with patch.object(_ResultHandoff, "claim", side_effect=original):
                                    with self.assertRaises(LookupError) as caught:
                                        await self.invoke(registration, guard=guard)
                                self.assertIs(caught.exception, original)
                            await self.until(lambda: self.policy.remaining.security_remaining == 0
                                             and registration.acknowledgements.snapshot()["unresolved"] == 1)
                            self.assertEqual(len(calls), 1)
                            self.assertNotEqual(calls[0], self.loop_thread)
                            self.assertEqual(attempts, [self.loop_thread])
                            self.assertEqual(bodies, [])
                            self.assertEqual(inspect.getcoroutinestate(created[0].body), inspect.CORO_CREATED)
                            self.snapshot(registration, published=1, pending=0, claimed=0,
                                          disposal_attempts=1, disposed=0, disposal_failures=1, unresolved=1)
                        finally:
                            if hold is not None:
                                hold.close()
                            for value in created:
                                value.body.close()  # Diagnostic fixture cleanup after observation.

    def _r3_transparent_forms(self, operation):
        """Inventory by effective slot, not just descriptor class name."""
        class Static(staticmethod):
            pass

        class Class(classmethod):
            pass

        class PartialMethod(partialmethod):
            pass

        class Partial(partial):
            pass

        class Static2(Static):
            pass

        class Class2(Class):
            pass

        class PartialMethod2(PartialMethod):
            pass

        class Partial2(Partial):
            pass

        class Instance:
            __call__ = operation

        def unused(*args):
            self.fail("overridden native target invoked")

        forms = {}
        for st, cm, pm, pt in ((Static, Class, PartialMethod, Partial),
                               (Static2, Class2, PartialMethod2, Partial2)):
            class StaticOwner:
                __call__ = st(operation)

            class ClassOwner:
                __call__ = cm(operation)

            class PartialOwner:
                __call__ = pt(operation)

            class MethodOwner:
                __call__ = pm(operation)
                dispose = pm(operation)

            class NestedStatic:
                __call__ = st(pt(Instance()))

            class NestedClass:
                __call__ = cm(st(operation))

            class NestedPartialMethod:
                __call__ = pm(st(operation))

            class NestedClassMethod:
                __call__ = pm(cm(operation))

            class OverrideStaticCall(st):
                __call__ = operation

            class OverridePartialCall(pt):
                __call__ = operation

            class OverrideClassCall(cm):
                __call__ = operation

            class OverrideMethodCall(pm):
                __call__ = operation

            class StaticBinding(st):
                def __get__(self, instance, owner=None):
                    raise AssertionError("direct invocation must not bind descriptor")

            class StaticCallIgnored(st):
                __call__ = unused

            class PartialCallIgnored(pt):
                __call__ = unused

            class StaticBindingOwner:
                __call__ = StaticCallIgnored(operation)

            class PartialMethodBinding(pm):
                def __get__(self, instance, owner=None):
                    raise AssertionError("already captured native wrapper must not bind again")

            class ExplicitWrapperOwner:
                dispose = PartialMethodBinding(operation)

            instance = MethodOwner()
            nested = pt(Instance())
            nested.keep_binding = True
            direct_static = st(operation)
            direct_partial = pt(operation)
            explicit = partialmethod._make_unbound_method(ExplicitWrapperOwner.__dict__["dispose"])
            for name, disposer in (
                ("static_direct", direct_static),
                ("static_native_call", direct_static.__call__),
                ("static_special", StaticOwner()),
                ("class_special", ClassOwner()),
                ("partial_direct", direct_partial),
                ("partial_native_call", direct_partial.__call__),
                ("partial_special", PartialOwner()),
                ("partialmethod_special", instance),
                ("partialmethod_bound", instance.dispose),
                ("partialmethod_unbound", partial(MethodOwner.dispose, instance)),
                ("nested_partial", partial(nested)),
                ("nested_static", NestedStatic()),
                ("nested_class_static", NestedClass()),
                ("nested_partialmethod_static", NestedPartialMethod()),
                ("nested_partialmethod_class", NestedClassMethod()),
                ("static_call_override", OverrideStaticCall(unused)),
                ("partial_call_override", OverridePartialCall(unused)),
                ("class_call_override", OverrideClassCall(unused)),
                ("partialmethod_call_override", OverrideMethodCall(unused)),
                ("static_direct_binding_override", StaticBinding(operation)),
                ("static_binding_ignores_call_override", StaticBindingOwner()),
                ("explicit_static_base_call", staticmethod.__call__.__get__(StaticCallIgnored(operation))),
                ("explicit_partial_base_call", partial.__call__.__get__(PartialCallIgnored(operation))),
                ("explicit_partialmethod_wrapper", partial(explicit, ExplicitWrapperOwner())),
            ):
                forms[st.__name__ + "_" + name] = disposer
        return forms

    async def test_r3_effective_deferred_declarations_rejected_before_all_boundaries(self):
        from app.server.security import _invoke

        calls, created, bodies, disposer_bodies = [], [], [], []

        async def coroutine_disposer(*args):
            disposer_bodies.append(True)

        def generator_disposer(*args):
            disposer_bodies.append(True)
            yield None

        async def async_generator_disposer(*args):
            disposer_bodies.append(True)
            yield None

        @coroutine
        def generator_coroutine(*args):
            disposer_bodies.append(True)
            yield None

        @inspect.markcoroutinefunction
        def marked(*args):
            disposer_bodies.append(True)
            return coroutine_disposer(*args)

        forms = []
        for operation in (coroutine_disposer, generator_disposer, async_generator_disposer,
                          generator_coroutine, marked):
            forms.extend((operation.__name__ + "_" + name, disposer)
                         for name, disposer in self._r3_transparent_forms(operation).items())

        async def body():
            bodies.append(True)
            return principal()

        def producer(request):
            calls.append(True)
            result = OwnedWrapper(body())
            created.append(result)
            return result

        resolver = oidc_session_auth_resolver(COOKIE)
        csrf = oidc_csrf_guard(OidcRuntime(client=None, cookie_name=COOKIE, csrf_cookie_name=CSRF))
        with (
            patch.object(BlockingWork, "run_security", side_effect=AssertionError("admission reached")) as admission,
            patch.object(_ResultHandoff, "publish", side_effect=AssertionError("publication reached")) as publish,
            patch.object(_ResultHandoff, "_dispose_owned", side_effect=AssertionError("disposal reached")) as dispose,
            patch.object(OidcSessionResolver, "session_token", side_effect=AssertionError("precheck reached")) as precheck_resolver,
            patch.object(OidcCsrfGuard, "precheck", side_effect=AssertionError("precheck reached")) as precheck_guard,
            patch.object(OidcSessionResolver, "__call__", side_effect=AssertionError("producer reached")) as call_resolver,
            patch.object(OidcCsrfGuard, "__call__", side_effect=AssertionError("producer reached")) as call_guard,
            warnings.catch_warnings(record=True) as observed,
        ):
            warnings.simplefilter("always", RuntimeWarning)
            for label, disposer in forms:
                for guard in (False, True):
                    for operation in (producer, csrf if guard else resolver):
                        with self.subTest(form=label, guard=guard, oidc=operation is not producer):
                            registration = self.owned(operation, disposer)
                            with self.assertRaises(ResultConfigurationError):
                                self._r2_compose(registration, guard=guard)
                            with self.assertRaises(ResultConfigurationError):
                                await _invoke(operation, self.request(), self.policy, registration=registration,
                                              expected=bool if guard else AuthPrincipal)
                            with self.assertRaises(ResultConfigurationError):
                                await self.invoke(registration, guard=guard)
                            self.assertFalse(any(registration.acknowledgements.snapshot().values()))
                            self.assertEqual(self.policy.remaining.security_remaining, 0)
            for boundary in (admission, publish, dispose, precheck_resolver, precheck_guard,
                             call_resolver, call_guard):
                boundary.assert_not_called()
            self.assertEqual((calls, created, bodies, disposer_bodies), ([], [], [], []))
            gc.collect()
            self.assertFalse(any("was never awaited" in str(w.message) for w in observed))

    def _r3_opaque_forms(self, dispose, bindings):
        async def deferred(*args):
            self.fail("opaque target must not execute")

        class StaticOverride(staticmethod):
            __call__ = dispose

        class PartialOverride(partial):
            __call__ = dispose

        class ClassOverride(classmethod):
            __call__ = dispose

        class MethodOverride(partialmethod):
            __call__ = dispose

        class StaticBinding(staticmethod):
            def __get__(self, instance, owner=None):
                bindings.append(get_ident())
                return dispose

        class ClassBinding(classmethod):
            def __get__(self, instance, owner=None):
                bindings.append(get_ident())
                return dispose

        class MethodBinding(partialmethod):
            def __get__(self, instance, owner=None):
                bindings.append(get_ident())
                return dispose

        class PartialBinding(partial):
            def __get__(self, instance, owner=None):
                bindings.append(get_ident())
                return dispose

        class StaticOwner:
            __call__ = StaticBinding(deferred)

        class ClassOwner:
            __call__ = ClassBinding(deferred)

        class MethodOwner:
            __call__ = MethodBinding(deferred)

        class PartialOwner:
            __call__ = PartialBinding(deferred)

        @wraps(deferred)
        def opaque(*args):
            dispose(*args)

        # Arbitrary wrapper metadata does not establish native binding.
        opaque.__partialmethod__ = partialmethod(deferred)
        opaque._partialmethod = partialmethod(deferred)
        return {
            "static_override": StaticOverride(deferred),
            "partial_override": PartialOverride(deferred),
            "class_override": ClassOverride(deferred),
            "partialmethod_override": MethodOverride(deferred),
            "static_binding_override": StaticOwner(),
            "class_binding_override": ClassOwner(),
            "partialmethod_binding_override": MethodOwner(),
            "partial_binding_override": PartialOwner(),
            "opaque_metadata": opaque,
        }

    async def test_r3_synchronous_effective_forms_consume_and_abandon(self):
        for guard in (False, True):
            for abandoned in (False, True):
                # Obtain the names independently of live result construction.
                def unused(*args):
                    self.fail("inventory-only callable invoked")

                names = tuple(self._r3_transparent_forms(unused)) + tuple(self._r3_opaque_forms(unused, []))
                for name in names:
                    with self.subTest(form=name, guard=guard, abandoned=abandoned):
                        hold = self.hold() if abandoned else None
                        calls, created, bodies, attempts, bindings = [], [], [], [], []
                        answer = True if guard else principal()

                        async def body():
                            bodies.append(get_ident())
                            return answer

                        def producer(request):
                            calls.append(get_ident())
                            result = OwnedWrapper(body())
                            created.append(result)
                            if hold is not None:
                                hold.block()
                            return result

                        def dispose(*args):
                            attempts.append(get_ident())
                            self.assertIs(args[-1], created[0])
                            args[-1].body.close()

                        forms = self._r3_transparent_forms(dispose)
                        forms.update(self._r3_opaque_forms(dispose, bindings))
                        registration = self.owned(producer, forms[name])
                        app = self._r2_compose(registration, guard=guard)
                        self.assertEqual((calls, created, bodies, attempts, bindings), ([], [], [], [], []))
                        try:
                            with warnings.catch_warnings(record=True) as observed:
                                warnings.simplefilter("always", RuntimeWarning)
                                if abandoned:
                                    task = self.start(self.invoke(registration, guard=guard))
                                    await self.until(hold.entered.is_set)
                                    self.assertEqual(inspect.getcoroutinestate(created[0].body), inspect.CORO_CREATED)
                                    task.cancel("original cancellation")
                                    with self.assertRaises(asyncio.CancelledError) as caught:
                                        await task
                                    self.assertEqual(caught.exception.args, ("original cancellation",))
                                    self.assertEqual(self.policy.remaining.security_remaining, 1)
                                    self.assertEqual((attempts, bindings), ([], []))
                                    hold.close()
                                    await self.until(lambda: self.policy.remaining.security_remaining == 0
                                                     and registration.acknowledgements.snapshot()["disposed"] == 1)
                                    self.assertEqual(attempts, [self.loop_thread])
                                    self.assertEqual(bodies, [])
                                    self.snapshot(registration, published=1, pending=0, claimed=0,
                                                  disposal_attempts=1, disposed=1, disposal_failures=0, unresolved=0)
                                else:
                                    protected = []

                                    @app.get(PATH)
                                    @app.post(MUTATE)
                                    async def endpoint():
                                        protected.append(True)
                                        return {}

                                    async with httpx.AsyncClient(
                                        transport=httpx.ASGITransport(app=app), base_url="http://testserver",
                                    ) as client:
                                        response = await client.request("POST" if guard else "GET", MUTATE if guard else PATH)
                                    self.assertEqual(response.status_code, 200)
                                    self.assertEqual(protected, [True])
                                    self.assertEqual(bodies, [self.loop_thread])
                                    self.assertEqual(attempts, [])
                                    self.snapshot(registration, published=1, pending=0, claimed=1,
                                                  disposal_attempts=0, disposed=0, unresolved=0)
                                self.assertEqual(len(calls), 1)
                                self.assertNotEqual(calls[0], self.loop_thread)
                                self.assertEqual(len(created), 1)
                                self.assertEqual(inspect.getcoroutinestate(created[0].body), inspect.CORO_CLOSED)
                                expected_bindings = [self.loop_thread] if abandoned and name in (
                                    "static_binding_override", "class_binding_override",
                                    "partialmethod_binding_override", "partial_binding_override",
                                ) else []
                                self.assertEqual(bindings, expected_bindings)
                                self.assertEqual(self.policy.remaining.security_remaining, 0)
                                self.assertFalse(any("was never awaited" in str(w.message) for w in observed))
                        finally:
                            if hold is not None:
                                hold.close()
                            for result in created:
                                if inspect.getcoroutinestate(result.body) == inspect.CORO_CREATED:
                                    result.body.close()  # Diagnostic cleanup only after assertion failure.

    async def test_r3_native_partialmethod_identity_and_private_helper_failure(self):
        from app.server.security import _invoke
        from types import FunctionType

        async def deferred(*args):
            self.fail("deferred disposer invoked")

        def producer(request):
            self.fail("invalid declaration reached producer")

        class Derived(partialmethod):
            pass

        class Owner:
            dispose = Derived(deferred)

        owner = Owner()
        native = Owner.dispose
        helper = partialmethod._make_unbound_method
        self.assertIn(native.__code__, helper.__code__.co_consts)
        self.assertEqual(native.__code__.co_freevars, ("self",))
        self.assertIs(native.__closure__[0].cell_contents, Owner.__dict__["dispose"])
        # The captured native binding, not mutable metadata, is the authority.
        native.__partialmethod__ = partialmethod(lambda *args: None)
        native._partialmethod = native.__partialmethod__
        def make_cell(value):
            return (lambda: value).__closure__[0]

        invalid = FunctionType(native.__code__, native.__globals__, closure=(make_cell(object()),))
        empty_cell = make_cell(object())
        del empty_cell.cell_contents
        empty = FunctionType(native.__code__, native.__globals__, closure=(empty_cell,))
        for disposer in (partial(native, owner), partial(invalid, owner), partial(empty, owner)):
            for guard in (False, True):
                registration = self.owned(producer, disposer)
                with self.assertRaises(ResultConfigurationError):
                    self._r2_compose(registration, guard=guard)
                with self.assertRaises(ResultConfigurationError):
                    await _invoke(producer, self.request(), self.policy, registration=registration,
                                  expected=bool if guard else AuthPrincipal)
                with self.assertRaises(ResultConfigurationError):
                    await self.invoke(registration, guard=guard)
                self.assertFalse(any(registration.acknowledgements.snapshot().values()))
        with patch.object(partialmethod, "_make_unbound_method", None):
            for guard in (False, True):
                registration = self.owned(producer, partial(native, owner))
                with self.assertRaises(ResultConfigurationError):
                    self._r2_compose(registration, guard=guard)
                with self.assertRaises(ResultConfigurationError):
                    await self.invoke(registration, guard=guard)
                self.assertFalse(any(registration.acknowledgements.snapshot().values()))
        self.assertEqual(self.policy.remaining.security_remaining, 0)

    @staticmethod
    def _r4_call_chain(operation, depth):
        for _ in range(depth):
            operation = operation.__call__
        return operation

    def _r4_native_forms(self, operation):
        from types import MethodType, MethodWrapperType

        chain = self._r4_call_chain
        targets = {
            "function": operation,
            "method": MethodType(operation, object()),
            "partial": partial(operation),
            "static": staticmethod(operation),
        }
        forms = {
            f"{name}_{depth}": chain(target, depth)
            for name, target in targets.items()
            for depth in (2, 3, 4, 8, 32, 128)
        }
        inner = chain(operation, 3)

        class Partial(partial):
            pass

        class Static(staticmethod):
            pass

        class OverridePartial(partial):
            def __call__(self, *args):
                raise AssertionError("overridden invocation entered")

        class OverrideStatic(staticmethod):
            def __call__(self, *args):
                raise AssertionError("overridden invocation entered")

        class Owner:
            __call__ = Static(Partial(inner))
            dispose = partialmethod(operation)

        class OverrideGet(staticmethod):
            def __get__(self, *args):
                raise AssertionError("direct invocation bound a descriptor")

        forms.update({
            "mixed_partial": chain(partial(inner), 5),
            "mixed_static": chain(Static(partial(chain(Static(operation), 4))), 5),
            "mixed_instance": chain(Static(Owner()), 4),
            "mixed_bound_partialmethod": chain(Owner().dispose, 5),
            "mixed_unbound_partialmethod": chain(partial(Owner.dispose, Owner()), 5),
            "mixed_explicit_partial_base": chain(partial.__call__.__get__(OverridePartial(operation)), 6),
            "mixed_explicit_static_base": chain(staticmethod.__call__.__get__(OverrideStatic(operation)), 6),
            "mixed_direct_binding_override": chain(OverrideGet(operation), 5),
            "mixed_explicit_wrapper_base": MethodWrapperType.__call__.__get__(chain(operation, 4)),
        })
        return forms

    def _r4_native_storage_forms(self, operation):
        # These traps are never invoked during registration; native storage and
        # captured partialmethod fields remain authoritative behind the chain.
        chain = self._r4_call_chain

        class PartialTrap(partial):
            def __getattribute__(self, name):
                if name == "func":
                    raise AssertionError("dynamic partial target lookup")
                return super().__getattribute__(name)

        class StaticTrap(staticmethod):
            @property
            def __func__(self):
                raise AssertionError("dynamic staticmethod target lookup")

        class PartialMethodTrap(partialmethod):
            @property
            def __dict__(self):
                raise AssertionError("dynamic partialmethod storage lookup")

        class Owner:
            dispose = PartialMethodTrap(operation)

        class Meta(type):
            def __getattribute__(self, name):
                if name in ("__mro__", "__dict__"):
                    raise AssertionError("dynamic metaclass storage lookup")
                return super().__getattribute__(name)

        class CallableOwner(metaclass=Meta):
            __call__ = staticmethod(operation)

        return {
            "partial_storage": chain(partial.__call__.__get__(PartialTrap(operation)), 4),
            "static_storage": chain(staticmethod.__call__.__get__(StaticTrap(operation)), 4),
            "captured_partialmethod_storage": chain(partial(Owner.dispose, Owner()), 4),
            "native_type_storage": chain(partial(CallableOwner()), 4),
        }

    async def test_r4_compositional_deferred_declarations_rejected_at_all_boundaries(self):
        from app.server.security import _invoke

        calls, created, bodies, disposer_bodies = [], [], [], []

        async def deferred(*args):
            disposer_bodies.append("coroutine")

        def generator(*args):
            disposer_bodies.append("generator")
            yield None

        async def async_generator(*args):
            disposer_bodies.append("async_generator")
            yield None

        @coroutine
        def generator_coroutine(*args):
            disposer_bodies.append("generator_coroutine")
            yield None

        @inspect.markcoroutinefunction
        def marked(*args):
            disposer_bodies.append("marked")
            return deferred(*args)

        categories = (deferred, generator, async_generator, generator_coroutine, marked)
        forms = {}
        for target in categories:
            forms.update({(target.__name__, name): value
                          for name, value in self._r4_native_forms(target).items()})
            forms.update({(target.__name__, name): value
                          for name, value in self._r4_native_storage_forms(target).items()})
        self.assertEqual(len(forms), 185)  # 40 reported, 125 extended, 20 storage forms.

        # Independent equivalents of the original eight and historical eighteen.
        def instance(target):
            return type("CallableDisposer", (), {"__call__": target})()

        original = (deferred, instance(deferred), partial(deferred), generator,
                    partial(generator), instance(generator), async_generator,
                    instance(async_generator))
        forms.update({("original", str(index)): value for index, value in enumerate(original)})
        for target in categories[:3]:
            variants = self._r3_transparent_forms(target)
            for name in ("static_direct", "static_native_call", "static_special",
                         "partialmethod_special", "partialmethod_bound", "partialmethod_unbound"):
                forms[("historical_" + target.__name__, name)] = variants["Static_" + name]
        self.assertEqual(len(forms), 211)

        async def body():
            bodies.append(True)
            return principal()

        def producer(request):
            calls.append(True)
            result = OwnedWrapper(body())
            created.append(result)
            return result

        resolver = oidc_session_auth_resolver(COOKIE)
        csrf = oidc_csrf_guard(OidcRuntime(client=None, cookie_name=COOKIE, csrf_cookie_name=CSRF))
        with (
            patch.object(BlockingWork, "run_security", side_effect=AssertionError("admission reached")) as admission,
            patch.object(_ResultHandoff, "publish", side_effect=AssertionError("publication reached")) as publish,
            patch.object(_ResultHandoff, "_dispose_owned", side_effect=AssertionError("disposal reached")) as dispose,
            patch.object(OidcSessionResolver, "session_token", side_effect=AssertionError("precheck reached")) as precheck_resolver,
            patch.object(OidcCsrfGuard, "precheck", side_effect=AssertionError("precheck reached")) as precheck_guard,
            patch.object(OidcSessionResolver, "__call__", side_effect=AssertionError("producer reached")) as call_resolver,
            patch.object(OidcCsrfGuard, "__call__", side_effect=AssertionError("producer reached")) as call_guard,
            patch.object(OidcCsrfGuard, "validate_proof", side_effect=AssertionError("protected action reached")) as proof,
            warnings.catch_warnings(record=True) as observed,
        ):
            warnings.simplefilter("always", RuntimeWarning)
            for label, disposer in forms.items():
                for guard in (False, True):
                    for operation in (producer, csrf if guard else resolver):
                        with self.subTest(form=label, guard=guard, oidc=operation is not producer):
                            registration = self.owned(operation, disposer)
                            with self.assertRaises(ResultConfigurationError):
                                self._r2_compose(registration, guard=guard)
                            with self.assertRaises(ResultConfigurationError):
                                await _invoke(operation, self.request(), self.policy, registration=registration,
                                              expected=bool if guard else AuthPrincipal)
                            with self.assertRaises(ResultConfigurationError):
                                await self.invoke(registration, guard=guard)
                            self.assertFalse(any(registration.acknowledgements.snapshot().values()))
                            self.assertEqual(self.policy.remaining.security_remaining, 0)
            for spy in (admission, publish, dispose, precheck_resolver, precheck_guard,
                        call_resolver, call_guard, proof):
                spy.assert_not_called()
            self.assertEqual((calls, created, bodies, disposer_bodies), ([], [], [], []))
            gc.collect()
            self.assertFalse(any("was never awaited" in str(w.message) for w in observed))

    async def test_r4_compositional_synchronous_forms_consume_and_abandon(self):
        chain = self._r4_call_chain

        def inventory(dispose, bindings):
            forms = self._r4_native_forms(dispose)
            forms.update(self._r4_native_storage_forms(dispose))
            forms.update({"opaque_" + name: chain(staticmethod(value), 4)
                          for name, value in self._r3_opaque_forms(dispose, bindings).items()})
            return forms

        def unused(*args):
            self.fail("inventory-only callable invoked")

        names = tuple(inventory(unused, []))
        self.assertEqual(len(names), 46)
        for name in names:
            for guard in (False, True):
                for abandoned in (False, True):
                    with self.subTest(form=name, guard=guard, abandoned=abandoned):
                        hold = self.hold() if abandoned else None
                        calls, created, bodies, attempts, bindings = [], [], [], [], []
                        answer = True if guard else principal()

                        async def body():
                            bodies.append(get_ident())
                            return answer

                        def producer(request):
                            calls.append(get_ident())
                            result = OwnedWrapper(body())
                            created.append(result)
                            if hold is not None:
                                hold.block()
                            return result

                        def dispose(*args):
                            attempts.append(get_ident())
                            self.assertIs(args[-1], created[0])
                            args[-1].body.close()

                        registration = self.owned(producer, inventory(dispose, bindings)[name])
                        app = self._r2_compose(registration, guard=guard)
                        self.assertEqual((calls, created, bodies, attempts, bindings), ([], [], [], [], []))
                        try:
                            with warnings.catch_warnings(record=True) as observed:
                                warnings.simplefilter("always", RuntimeWarning)
                                if abandoned:
                                    task = self.start(self.invoke(registration, guard=guard))
                                    await self.until(hold.entered.is_set)
                                    self.assertEqual(inspect.getcoroutinestate(created[0].body), inspect.CORO_CREATED)
                                    task.cancel("original cancellation")
                                    with self.assertRaises(asyncio.CancelledError) as caught:
                                        await task
                                    self.assertEqual(caught.exception.args, ("original cancellation",))
                                    self.assertEqual(self.policy.remaining.security_remaining, 1)
                                    self.assertEqual((attempts, bindings), ([], []))
                                    hold.close()
                                    await self.until(lambda: self.policy.remaining.security_remaining == 0
                                                     and registration.acknowledgements.snapshot()["disposed"] == 1)
                                    self.assertEqual(attempts, [self.loop_thread])
                                    self.assertEqual(bodies, [])
                                    self.snapshot(registration, published=1, pending=0, claimed=0,
                                                  disposal_attempts=1, disposed=1, disposal_failures=0, unresolved=0)
                                else:
                                    protected = []

                                    @app.get(PATH)
                                    @app.post(MUTATE)
                                    async def endpoint(request: Request):
                                        protected.append(request.state.auth_principal)
                                        return {}

                                    async with httpx.AsyncClient(
                                        transport=httpx.ASGITransport(app=app), base_url="http://testserver",
                                    ) as client:
                                        response = await client.request("POST" if guard else "GET", MUTATE if guard else PATH)
                                    self.assertEqual(response.status_code, 200)
                                    self.assertEqual(protected, [principal() if guard else answer])
                                    self.assertEqual(bodies, [self.loop_thread])
                                    self.assertEqual(attempts, [])
                                    self.snapshot(registration, published=1, pending=0, claimed=1,
                                                  disposal_attempts=0, disposed=0, disposal_failures=0, unresolved=0)
                                self.assertEqual(len(calls), 1)
                                self.assertNotEqual(calls[0], self.loop_thread)
                                self.assertEqual(len(created), 1)
                                self.assertEqual(inspect.getcoroutinestate(created[0].body), inspect.CORO_CLOSED)
                                expected_bindings = [self.loop_thread] if abandoned and name in (
                                    "opaque_static_binding_override", "opaque_class_binding_override",
                                    "opaque_partialmethod_binding_override", "opaque_partial_binding_override",
                                ) else []
                                self.assertEqual(bindings, expected_bindings)
                                self.assertEqual(self.policy.remaining.security_remaining, 0)
                                self.assertFalse(any("was never awaited" in str(w.message) for w in observed))
                        finally:
                            if hold is not None:
                                hold.close()
                            for result in created:
                                if inspect.getcoroutinestate(result.body) == inspect.CORO_CREATED:
                                    result.body.close()  # Diagnostic cleanup after observation.

    async def test_r4_nested_synchronous_runtime_failures_preserve_original_outcome(self):
        chain = self._r4_call_chain
        for guard in (False, True):
            for variant in ("function", "partial"):
                for trigger in ("cancel", "claim_error"):
                    for failure in ("raise", "return"):
                        with self.subTest(guard=guard, variant=variant, trigger=trigger, failure=failure):
                            hold = self.hold() if trigger == "cancel" else None
                            created, calls, attempts, bodies = [], [], [], []
                            original = LookupError("controlled claim failure")

                            async def body():
                                bodies.append(True)
                                return True if guard else principal()

                            def producer(request):
                                calls.append(get_ident())
                                value = OwnedWrapper(body())
                                created.append(value)
                                if hold is not None:
                                    hold.block()
                                return value

                            def dispose(value):
                                attempts.append(get_ident())
                                self.assertIs(value, created[0])
                                if failure == "raise":
                                    raise RuntimeError("controlled disposal failure")
                                return False

                            registration = self.owned(producer, chain(dispose if variant == "function" else partial(dispose), 4))
                            self._r2_compose(registration, guard=guard)
                            try:
                                if trigger == "cancel":
                                    task = self.start(self.invoke(registration, guard=guard))
                                    await self.until(hold.entered.is_set)
                                    task.cancel("original cancellation")
                                    with self.assertRaises(asyncio.CancelledError) as caught:
                                        await task
                                    self.assertEqual(caught.exception.args, ("original cancellation",))
                                    self.assertEqual(self.policy.remaining.security_remaining, 1)
                                    self.assertEqual(attempts, [])
                                    hold.close()
                                else:
                                    with patch.object(_ResultHandoff, "claim", side_effect=original):
                                        with self.assertRaises(LookupError) as caught:
                                            await self.invoke(registration, guard=guard)
                                    self.assertIs(caught.exception, original)
                                await self.until(lambda: self.policy.remaining.security_remaining == 0
                                                 and registration.acknowledgements.snapshot()["unresolved"] == 1)
                                self.assertEqual(len(calls), 1)
                                self.assertNotEqual(calls[0], self.loop_thread)
                                self.assertEqual(attempts, [self.loop_thread])
                                self.assertEqual(bodies, [])
                                self.assertEqual(inspect.getcoroutinestate(created[0].body), inspect.CORO_CREATED)
                                self.snapshot(registration, published=1, pending=0, claimed=0,
                                              disposal_attempts=1, disposed=0, disposal_failures=1, unresolved=1)
                            finally:
                                if hold is not None:
                                    hold.close()
                                for value in created:
                                    value.body.close()  # Diagnostic fixture cleanup after observation.

    async def test_r4_nested_private_helper_and_noninvocation_wrapper_controls(self):
        from app.server.security import _invoke, _deferred_disposer
        from types import FunctionType

        chain = self._r4_call_chain

        async def deferred(*args):
            self.fail("deferred disposer invoked")

        def producer(request):
            self.fail("invalid declaration reached producer")

        class Owner:
            dispose = partialmethod(deferred)

        owner = Owner()
        native = Owner.dispose
        self.assertEqual(native.__code__.co_freevars, ("self",))
        self.assertIn(native.__code__, partialmethod._make_unbound_method.__code__.co_consts)
        self.assertIs(native.__closure__[0].cell_contents, Owner.__dict__["dispose"])
        native.__partialmethod__ = partialmethod(lambda *args: None)
        native._partialmethod = native.__partialmethod__

        def cell(value):
            return (lambda: value).__closure__[0]

        invalid = FunctionType(native.__code__, native.__globals__, closure=(cell(object()),))
        empty_cell = cell(object())
        del empty_cell.cell_contents
        empty = FunctionType(native.__code__, native.__globals__, closure=(empty_cell,))

        async def reject(disposer):
            for guard in (False, True):
                registration = self.owned(producer, disposer)
                with self.assertRaises(ResultConfigurationError):
                    self._r2_compose(registration, guard=guard)
                with self.assertRaises(ResultConfigurationError):
                    await _invoke(producer, self.request(), self.policy, registration=registration,
                                  expected=bool if guard else AuthPrincipal)
                with self.assertRaises(ResultConfigurationError):
                    await self.invoke(registration, guard=guard)
                self.assertFalse(any(registration.acknowledgements.snapshot().values()))

        for operation in (native, invalid, empty):
            await reject(chain(partial(operation, owner), 8))
        for helper in (None, lambda self: None):
            with patch.object(partialmethod, "_make_unbound_method", helper):
                await reject(chain(partial(native, owner), 8))

        # A wrapper of another native slot is not proof of deferred invocation.
        # In particular, its receiver must not be mistaken for the target of
        # an unrelated native method. No user callable is executed here.
        unrelated = deferred.__str__
        self.assertFalse(_deferred_disposer(chain(unrelated, 8)))
        self.assertEqual(self.policy.remaining.security_remaining, 0)
