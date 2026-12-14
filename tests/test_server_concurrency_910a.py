from __future__ import annotations

import asyncio
from contextvars import ContextVar
from threading import Event, Timer
import unittest

import anyio
from sqlalchemy import create_engine, event, text
from sqlalchemy.orm import Session
from sqlalchemy.pool import QueuePool

from app.server.concurrency import AdmissionRejected, BlockingWork, DrainResult


class HeldUnit:
    """A watchdog releases the thread even if the event loop is blocked."""

    def __init__(self, case):
        self.started = Event()
        self.release = Event()
        self.finished = Event()
        self.watchdog = Timer(8, self.release.set)
        self.watchdog.daemon = True
        self.watchdog.start()
        case.addCleanup(self.watchdog.cancel)
        case.addCleanup(self.release.set)

    def __call__(self):
        self.started.set()
        try:
            if not self.release.wait(7):
                raise AssertionError("worker release barrier expired")
            return 42
        finally:
            self.finished.set()


class BlockingWorkTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.work = BlockingWork()
        self.held = []
        self.tasks = []

    async def asyncTearDown(self):
        for unit in self.held:
            unit.release.set()
        self.work.close()
        self.assertTrue((await self.work.drain(3)).drained)
        if self.tasks:
            await asyncio.wait_for(asyncio.gather(*self.tasks, return_exceptions=True), 3)

    def held_unit(self):
        unit = HeldUnit(self)
        self.held.append(unit)
        return unit

    async def wait_started(self, unit):
        with anyio.fail_after(3):
            while not unit.started.is_set():
                await anyio.sleep(0.001)

    async def start(self, lane=None, unit=None):
        unit = unit or self.held_unit()
        task = asyncio.create_task((lane or self.work.run_security)(unit))
        self.tasks.append(task)
        await self.wait_started(unit)
        return task, unit

    async def reject(self, lane):
        called = Event()
        with self.assertRaises(AdmissionRejected):
            await asyncio.wait_for(lane(called.set), 0.5)
        self.assertFalse(called.is_set())

    async def test_four_security_one_readiness_zero_queue(self):
        security = [await self.start() for _ in range(4)]
        probe = await self.start(self.work.run_readiness)
        self.assertEqual(self.work.remaining, DrainResult(4, 1))
        await self.reject(self.work.run_security)
        await self.reject(self.work.run_readiness)
        independent = BlockingWork()
        self.assertEqual(await independent.run_security(lambda: 7), 7)
        independent.close()
        self.assertTrue((await independent.drain(1)).drained)
        for task, unit in security + [probe]:
            self.assertFalse(unit.finished.is_set())
            unit.release.set()
            self.assertEqual(await asyncio.wait_for(task, 2), 42)
        self.assertEqual(self.work.remaining, DrainResult(0, 0))

    async def test_independent_of_saturated_default_limiter(self):
        limiter = anyio.to_thread.current_default_thread_limiter()
        original = limiter.total_tokens
        borrowers = [object() for _ in range(original)]
        for borrower in borrowers:
            limiter.acquire_on_behalf_of_nowait(borrower)
        try:
            self.assertEqual(limiter.available_tokens, 0)
            self.assertEqual(await asyncio.wait_for(self.work.run_security(lambda: 2), 0.5), 2)
            self.assertEqual(await asyncio.wait_for(self.work.run_readiness(lambda: 3), 0.5), 3)
            self.assertEqual(limiter.total_tokens, original)
        finally:
            for borrower in borrowers:
                limiter.release_on_behalf_of(borrower)

    async def test_result_exception_and_context(self):
        context = ContextVar("foundation_test", default="missing")
        token = context.set("propagated")
        try:
            self.assertEqual(await self.work.run_security(context.get), "propagated")
            def fail():
                raise ValueError("synthetic worker failure")
            with self.assertRaisesRegex(ValueError, "synthetic worker failure"):
                await self.work.run_security(fail)
            self.assertEqual(self.work.remaining, DrainResult(0, 0))
            self.assertEqual(await self.work.run_security(lambda: 42), 42)
        finally:
            context.reset(token)

    async def test_cancel_before_submission(self):
        called = Event()
        with anyio.CancelScope() as scope:
            scope.cancel()
            await self.work.run_security(called.set)
        async def native():
            asyncio.current_task().cancel()
            await self.work.run_security(called.set)
        with self.assertRaises(asyncio.CancelledError):
            await asyncio.create_task(native())
        self.assertFalse(called.is_set())
        self.assertEqual(self.work.remaining, DrainResult(0, 0))

    async def test_first_and_repeated_request_cancellation_retain_admission(self):
        held = [await self.start() for _ in range(4)]
        for count, (task, unit) in enumerate(held, 1):
            for _ in range(count):
                task.cancel()
            with self.assertRaises(asyncio.CancelledError):
                await asyncio.wait_for(task, 1)
            self.assertFalse(unit.finished.is_set())
            self.assertEqual(self.work.remaining.security_remaining, 4)
            await self.reject(self.work.run_security)
        held[0][1].release.set()
        with anyio.fail_after(3):
            while self.work.remaining.security_remaining == 4:
                await anyio.sleep(0.001)
        self.assertEqual(await self.work.run_security(lambda: 9), 9)
        self.assertEqual(self.work.remaining.security_remaining, 3)

    async def test_anyio_task_group_cancellation(self):
        unit = self.held_unit()
        async with anyio.create_task_group() as group:
            group.start_soon(self.work.run_readiness, unit)
            await self.wait_started(unit)
            group.cancel_scope.cancel()
        self.assertFalse(unit.finished.is_set())
        self.assertEqual(self.work.remaining.readiness_remaining, 1)
        await self.reject(self.work.run_readiness)

    async def test_private_owner_native_cancellation_cannot_retire_live_unit(self):
        task, unit = await self.start(self.work.run_readiness)
        owner, = self.work._readiness._owned
        owner.cancel()
        owner.cancel()
        with self.assertRaises(asyncio.CancelledError):
            await asyncio.wait_for(task, 1)
        self.assertFalse(unit.finished.is_set())
        self.assertEqual(self.work.remaining.readiness_remaining, 1)
        await self.reject(self.work.run_readiness)
        unit.release.set()
        self.work.close()
        self.assertTrue((await self.work.drain(3)).drained)

    async def test_close_unresolved_drain_and_recovery(self):
        _, security = await self.start()
        _, probe = await self.start(self.work.run_readiness)
        with self.assertRaisesRegex(RuntimeError, "close admission"):
            await self.work.drain(0)
        self.work.close()
        await self.reject(self.work.run_security)
        await self.reject(self.work.run_readiness)
        self.assertEqual(await self.work.drain(0.02), DrainResult(1, 1))
        security.release.set()
        with anyio.fail_after(3):
            while self.work.remaining.security_remaining:
                await anyio.sleep(0.001)
        self.assertEqual(await self.work.drain(0.02), DrainResult(0, 1))
        probe.release.set()
        self.assertTrue((await self.work.drain(3)).drained)
        await self.reject(self.work.run_security)

    async def test_cancelled_drain_observer_does_not_abandon_work(self):
        _, unit = await self.start()
        self.work.close()
        waiter = asyncio.create_task(self.work.drain(5))
        await anyio.sleep(0)
        waiter.cancel()
        with self.assertRaises(asyncio.CancelledError):
            await waiter
        self.assertEqual(self.work.remaining, DrainResult(1, 0))
        self.assertFalse(unit.finished.is_set())
        unit.release.set()
        self.assertTrue((await self.work.drain(3)).drained)

    async def test_abandoned_request_worker_failure_retires_once(self):
        unit = self.held_unit()
        def fail_after_release():
            unit()
            raise ValueError("synthetic late failure")
        task = asyncio.create_task(self.work.run_security(fail_after_release))
        self.tasks.append(task)
        await self.wait_started(unit)
        task.cancel()
        with self.assertRaises(asyncio.CancelledError):
            await task
        self.assertEqual(self.work.remaining, DrainResult(1, 0))
        unit.release.set()
        with anyio.fail_after(3):
            while self.work.remaining.security_remaining:
                await anyio.sleep(0.001)
        self.assertEqual(await self.work.run_security(lambda: 8), 8)
        self.assertEqual(self.work.remaining, DrainResult(0, 0))

    async def test_nested_submission_and_self_drain_rejected(self):
        def nested():
            return anyio.from_thread.run(self.work.run_readiness, lambda: 1)
        with self.assertRaisesRegex(RuntimeError, "nested blocking work"):
            await self.work.run_security(nested)
        def self_drain():
            return anyio.from_thread.run(self.work.drain, 1)
        with self.assertRaisesRegex(RuntimeError, "cannot drain"):
            await self.work.run_security(self_drain)
        self.assertEqual(self.work.remaining, DrainResult(0, 0))

    async def test_worker_owned_queuepool_transaction_cleanup(self):
        engine = create_engine("sqlite://", poolclass=QueuePool, pool_size=5,
                               max_overflow=10, pool_timeout=30,
                               connect_args={"check_same_thread": False})
        try:
            for mode in ("success", "exception", "cancel"):
                unit = self.held_unit()
                outcomes = []
                def transaction():
                    with Session(engine) as session, session.begin():
                        event.listen(session, "after_commit", lambda _: outcomes.append("commit"))
                        event.listen(session, "after_rollback", lambda _: outcomes.append("rollback"))
                        self.assertEqual(session.execute(text("SELECT 1")).scalar_one(), 1)
                        unit()
                        if mode == "exception":
                            raise ValueError("synthetic rollback")
                    return 1
                task = asyncio.create_task(self.work.run_security(transaction))
                self.tasks.append(task)
                try:
                    await self.wait_started(unit)
                    self.assertEqual(engine.pool.checkedout(), 1)
                    if mode == "cancel":
                        task.cancel()
                        task.cancel()
                        with self.assertRaises(asyncio.CancelledError):
                            await task
                        self.assertEqual(engine.pool.checkedout(), 1)
                        self.assertEqual(self.work.remaining.security_remaining, 1)
                    unit.release.set()
                    if mode == "exception":
                        with self.assertRaisesRegex(ValueError, "synthetic rollback"):
                            await asyncio.wait_for(task, 2)
                    elif mode == "success":
                        self.assertEqual(await asyncio.wait_for(task, 2), 1)
                finally:
                    unit.release.set()
                    with anyio.fail_after(3):
                        while self.work.remaining.security_remaining:
                            await anyio.sleep(0.001)
                self.assertEqual(engine.pool.checkedout(), 0)
                self.assertEqual(outcomes, ["rollback" if mode == "exception" else "commit"])
        finally:
            # Do not dispose underneath unresolved owned work, even on failure.
            if self.work.remaining.drained:
                engine.dispose()


if __name__ == "__main__":
    unittest.main()
