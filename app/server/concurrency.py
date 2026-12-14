"""Inactive ADR-040 foundation for application-owned blocking work (asyncio)."""
from __future__ import annotations

import asyncio
from collections.abc import Callable
from contextvars import ContextVar
from dataclasses import dataclass
from threading import Lock
from typing import TypeVar

import anyio

T = TypeVar("T")
_inside_unit: ContextVar[bool] = ContextVar("inside_blocking_unit", default=False)


class AdmissionRejected(RuntimeError):
    """No work was submitted: the lane is full or closing."""


@dataclass(frozen=True, slots=True)
class DrainResult:
    security_remaining: int
    readiness_remaining: int

    @property
    def drained(self) -> bool:
        return self.security_remaining == self.readiness_remaining == 0


class _Lane:
    def __init__(self, capacity: int, loop: asyncio.AbstractEventLoop) -> None:
        self._capacity = capacity
        self._loop = loop
        self._limiter = anyio.CapacityLimiter(capacity)
        self._owned: set[asyncio.Task] = set()
        self._idle = asyncio.Event()
        self._idle.set()
        self._closing = False

    async def run(self, unit: Callable[[], T]) -> T:
        if _inside_unit.get():
            raise RuntimeError("nested blocking work is not allowed")
        # Observe both native asyncio and AnyIO cancellation before admission.
        await anyio.lowlevel.checkpoint()
        if self._closing or len(self._owned) >= self._capacity:
            raise AdmissionRejected("blocking work admission unavailable")

        # Admission and ownership registration have no intervening await.
        # The requester never owns or cancels the private submission task.
        lock = Lock()
        started = finished = barred = False

        def retire() -> None:
            nonlocal barred
            if not owner.done() or owner not in self._owned:
                return
            with lock:
                if started and not finished:
                    return
                # A cancelled submission that has not entered the unit may
                # still race with thread startup. Prevent that unit from running.
                barred = True
            self._owned.remove(owner)
            if not self._owned:
                self._idle.set()

        def invoke() -> T:
            nonlocal started, finished
            with lock:
                if barred:
                    raise RuntimeError("blocking work submission withdrawn")
                started = True
            token = _inside_unit.set(True)
            try:
                # The caller supplies a complete synchronous unit: create/use/
                # commit or rollback/close in this thread; return detached values,
                # never a live Session or a result iterator.
                return unit()
            finally:
                _inside_unit.reset(token)
                with lock:
                    finished = True
                # In particular, a native cancellation of the private owner
                # cannot retire a still-running synchronous unit.
                self._loop.call_soon_threadsafe(retire)

        async def submit() -> T:
            return await anyio.to_thread.run_sync(
                invoke, abandon_on_cancel=False, limiter=self._limiter
            )

        def completed(task: asyncio.Task) -> None:
            # Consume abandoned requester outcomes, including worker exceptions.
            if not task.cancelled():
                task.exception()
            retire()

        owner = self._loop.create_task(submit())
        self._owned.add(owner)
        self._idle.clear()
        owner.add_done_callback(completed)
        return await asyncio.shield(owner)


class BlockingWork:
    """Construct once per application on its serving asyncio event loop.

    Cancellation ends the requester's wait, not the accepted unit. The private
    owner retains admission through worker completion and transaction cleanup.
    No SQL execution deadline is imposed. Call close before drain; an unresolved
    drain is not permission to dispose the engine. No shutdown integration here.
    """

    def __init__(self) -> None:
        self._loop = asyncio.get_running_loop()
        self._security = _Lane(4, self._loop)
        self._readiness = _Lane(1, self._loop)

    def _check_loop(self) -> None:
        if asyncio.get_running_loop() is not self._loop:
            raise RuntimeError("blocking work belongs to a different event loop")

    async def run_security(self, unit: Callable[[], T]) -> T:
        self._check_loop()
        return await self._security.run(unit)

    async def run_readiness(self, unit: Callable[[], T]) -> T:
        self._check_loop()
        return await self._readiness.run(unit)

    @property
    def remaining(self) -> DrainResult:
        self._check_loop()
        return DrainResult(len(self._security._owned), len(self._readiness._owned))

    def close(self) -> None:
        self._check_loop()
        self._security._closing = self._readiness._closing = True

    async def drain(self, timeout: float) -> DrainResult:
        """Bound only the observation wait; never cancel or abandon SQL work."""
        self._check_loop()
        if _inside_unit.get():
            raise RuntimeError("blocking units cannot drain their own admission")
        if not self._security._closing or not self._readiness._closing:
            raise RuntimeError("close admission before draining")
        with anyio.move_on_after(timeout):
            await self._security._idle.wait()
            await self._readiness._idle.wait()
        return self.remaining
