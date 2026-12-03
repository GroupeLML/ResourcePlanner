from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from enum import Enum
from functools import partial, partialmethod
import inspect
from threading import Lock
from types import CoroutineType, FunctionType, GeneratorType, MethodType, MethodWrapperType
from typing import Any, TypeVar

import anyio

from fastapi import Request
from fastapi.responses import JSONResponse
from sqlalchemy.exc import DBAPIError, DisconnectionError, IntegrityError
from sqlalchemy.exc import TimeoutError as PoolTimeoutError

from ..application.security import (
    AuthPrincipal,
    PERMISSION_ADMIN_SETTINGS,
    PERMISSION_ADMIN_USERS,
    PERMISSION_APPROVE_DEMANDS,
    PERMISSION_CONTRIBUTE_DELIVERY,
    PERMISSION_EXECUTE_VERIFICATION,
    PERMISSION_MANAGE_VERIFICATION,
    PERMISSION_MANAGE_COMMUNICATIONS,
    PERMISSION_MANAGE_DEMANDS,
    PERMISSION_MANAGE_PLANNING,
    PERMISSION_MANAGE_RESOURCES,
    PERMISSION_MANAGE_WORK_PACKAGES,
    PERMISSION_READ,
    PERMISSION_READ_DEMANDS,
    PERMISSION_READ_PROJECTS,
    PERMISSION_READ_WORK_PACKAGES,
    PERMISSION_SYNC_PROJECTS,
)
from .concurrency import AdmissionRejected, BlockingWork
from .performance import performance_phase


AuthResolverResult = AuthPrincipal | None | Awaitable[AuthPrincipal | None]
AuthResolver = Callable[[Request], AuthResolverResult]
CsrfGuardResult = bool | Awaitable[bool]
CsrfGuard = Callable[[Request], CsrfGuardResult]
_UNSAFE_METHODS = {"POST", "PUT", "PATCH", "DELETE"}

_PUBLIC_PREFIXES = ("/assets/",)
_PUBLIC_PATHS = {
    "/",
    "/health",
    "/ready",
    "/docs",
    "/docs/",
    "/openapi.json",
    "/redoc",
    "/favicon.ico",
    "/api/v1/auth/login",
    "/api/v1/auth/callback",
    "/api/v1/auth/break-glass",
}


def required_module_read_permissions(method: str, path: str) -> tuple[str, ...]:
    """Positive capabilities for full or indirectly exposed module data (ADR-030).

    Personal schedules and minimal Planning reads remain governed by ADR-027.
    Classify exposed data rather than denying all routes by verb or prefix.
    """
    if str(method).upper() not in {"GET", "HEAD"} or not path.startswith("/api/v1/"):
        return ()

    def under(prefix: str) -> bool:
        return path == prefix or path.startswith(prefix + "/")

    if under("/api/v1/demands") or under("/api/v1/coordinator-dashboard"):
        return (PERMISSION_READ_DEMANDS,)
    if (
        under("/api/v1/projects")
        or under("/api/v1/task-catalog")
        or under("/api/v1/business-contacts")
        or under("/api/v1/integrations/acumatica/projects")
    ):
        return (PERMISSION_READ_PROJECTS,)
    if under("/api/v1/work-packages"):
        return (PERMISSION_READ_WORK_PACKAGES,)
    if under("/api/v1/medium-term"):
        # Project budgets, WorkPackage load and demand/segment information.
        return (PERMISSION_READ_PROJECTS, PERMISSION_READ_WORK_PACKAGES, PERMISSION_READ_DEMANDS)
    if under("/api/v1/delivery") or under("/api/v1/verification/work-packages"):
        # plan_id and export links must not bypass their WorkPackage context.
        return (PERMISSION_READ_PROJECTS, PERMISSION_READ_WORK_PACKAGES)
    if under("/api/v1/assets/requirements") or under("/api/v1/assets/shifts"):
        return (PERMISSION_READ_PROJECTS, PERMISSION_READ_DEMANDS)
    if under("/api/v1/segments"):
        # Raw segments and their history are not minimal Planning shift projections.
        return (PERMISSION_READ_DEMANDS,)
    if under("/api/v1/shifts") and path.endswith("/history"):
        return (PERMISSION_READ_DEMANDS,)
    if under("/api/v1/allocations") and path.endswith("/operational-responsibility"):
        return (PERMISSION_READ_DEMANDS,)
    return ()


def required_permission(method: str, path: str) -> str | None:
    verb = str(method).upper()
    if not path.startswith("/api/v1/"):
        return None
    if path in {"/api/v1/auth/me", "/api/v1/auth/logout"}:
        return None
    if path.startswith("/api/v1/dev/user-switcher"):
        return None
    if (
        path.startswith("/api/v1/admin/settings")
        or path.startswith("/api/v1/admin/approval-scopes")
        or path.startswith("/api/v1/admin/resource-classes")
    ):
        return PERMISSION_ADMIN_SETTINGS
    if path.startswith("/api/v1/admin/users") or path.startswith("/api/v1/admin/erp-users"):
        return PERMISSION_ADMIN_USERS
    if path.startswith("/api/v1/communications"):
        return PERMISSION_MANAGE_COMMUNICATIONS
    if path in {
        "/api/v1/demand-requesters",
        "/api/v1/demand-project-candidates",
    }:
        return PERMISSION_MANAGE_DEMANDS
    if (
        path.startswith("/api/v1/integrations/acumatica/projects/tasks/sync")
        or path == "/api/v1/integrations/acumatica/projects/sync"
        or (
            path.startswith("/api/v1/integrations/acumatica/projects/")
            and path.endswith("/tasks/sync")
        )
        or path.startswith("/api/v1/integrations/acumatica/erp-sync")
    ):
        return PERMISSION_SYNC_PROJECTS
    if verb == "GET":
        return PERMISSION_READ
    if (
        verb == "POST"
        and path.startswith("/api/v1/planning/resources/")
        and path.endswith("/reorder")
    ):
        return PERMISSION_READ
    if (
        path.startswith("/api/v1/assets/")
        and "/approvers/" in path
    ):
        return PERMISSION_ADMIN_SETTINGS
    if (
        path.startswith("/api/v1/assets/requirements/")
        and (path.endswith("/reservation") or path.endswith("/operator"))
    ):
        return PERMISSION_MANAGE_PLANNING
    if (
        path.startswith("/api/v1/assets/project-reservations")
        or path.startswith("/api/v1/assets/resource-period-reservations")
        or path.startswith("/api/v1/assets/segment-reservations")
    ):
        return PERMISSION_MANAGE_PLANNING
    if (
        path.startswith("/api/v1/assets/shifts/")
        and path.endswith("/assignment")
    ):
        return PERMISSION_MANAGE_PLANNING
    if path.startswith("/api/v1/assets/") and "/unavailability" in path:
        return PERMISSION_MANAGE_PLANNING
    if path.startswith("/api/v1/assets"):
        return PERMISSION_MANAGE_RESOURCES
    if (
        path.startswith("/api/v1/resources")
        or path.startswith("/api/v1/availability-rules")
        or path.startswith("/api/v1/competencies")
        or path.startswith("/api/v1/business-contacts")
        or path.startswith("/api/v1/task-catalog")
        or (
            path.startswith("/api/v1/projects/")
            and (
                path.endswith("/project-manager-contact")
                or path.endswith("/operational-responsible")
                or "/co-managers/" in path
            )
        )
    ):
        return PERMISSION_MANAGE_RESOURCES
    if path.startswith("/api/v1/work-packages"):
        return PERMISSION_MANAGE_WORK_PACKAGES
    if path.startswith("/api/v1/delivery"):
        return PERMISSION_CONTRIBUTE_DELIVERY
    if path.startswith("/api/v1/verification"):
        if "/executions" in path:
            return PERMISSION_EXECUTE_VERIFICATION
        return PERMISSION_MANAGE_VERIFICATION
    if path.startswith("/api/v1/demands"):
        if (
            path.endswith("/approve")
            or path.endswith("/approval-votes")
            or path.endswith("/correction")
            or path.endswith("/accept-cancellation")
            or path.endswith("/reject-cancellation")
            or path.endswith("/emergency-plan")
        ):
            return PERMISSION_APPROVE_DEMANDS
        return PERMISSION_MANAGE_DEMANDS
    if (
        path.startswith("/api/v1/segments")
        or path.startswith("/api/v1/allocations")
        or path.startswith("/api/v1/quick-shifts")
        or path.startswith("/api/v1/planning/")
    ):
        return PERMISSION_MANAGE_PLANNING
    if (
        path in {
            "/api/v1/integrations/acumatica/projects/sync",
            "/api/v1/integrations/acumatica/employees/sync",
            "/api/v1/integrations/acumatica/users/sync",
        }
        or (
            path.startswith("/api/v1/integrations/acumatica/projects/")
            and path.endswith("/tasks/sync")
        )
    ):
        return PERMISSION_SYNC_PROJECTS
    return "__unassigned_mutation__"


def _error(status_code: int, code: str, message: str, *, context: dict[str, Any] | None = None) -> JSONResponse:
    return JSONResponse(
        status_code=status_code,
        content={
            "error": {
                "code": code,
                "message": message,
                "context": dict(context or {}),
            }
        },
    )


def static_auth_resolver(principal: AuthPrincipal | None) -> AuthResolver:
    def resolve(_request: Request) -> AuthPrincipal | None:
        return principal

    return resolve


T = TypeVar("T")


class ResultPolicy(Enum):
    STANDARD = "standard"
    OWNED_CUSTOM = "owned_custom"
    BORROWED_FUTURE = "borrowed_future"


class ResultConfigurationError(ValueError):
    """Invalid bounded producer registration, before execution."""


class ResultContractError(RuntimeError):
    """A registered producer violated its declared result contract."""


class ResultAcknowledgements:
    """Fixed-cardinality observations; no result, identity or exception retention.

    A nonzero pending count means publication without disposition acknowledgement.
    Unresolved is cumulative: a failed disposition is not successful recovery.
    Future composition must observe these separately from BlockingWork.drain().
    """

    def __init__(self) -> None:
        self._lock = Lock()
        self._counts = dict(
            published=0, pending=0, claimed=0, discarded=0, scheduled=0,
            disposal_attempts=0, disposed=0, disposal_failures=0,
            scheduling_failures=0, violations=0, unresolved=0,
        )

    def _change(self, **deltas: int) -> None:
        with self._lock:
            for name, delta in deltas.items():
                self._counts[name] += delta

    def snapshot(self) -> dict[str, int]:
        with self._lock:
            return self._counts.copy()


@dataclass(frozen=True, slots=True)
class ProducerRegistration:
    """Audited binding; declarations are guarantees, not ownership discovery.

    STANDARD transfers fresh exclusive native coroutines only. OWNED_CUSTOM
    declares the exact custom result type and a synchronous nonexecuting,
    loop-affine disposer. BORROWED_FUTURE declares an external owner who
    retains and observes its independently bounded serving-loop Future/Task.
    Producers retain responsibility for construction/pre-publication failures.
    """

    producer: Callable[..., Any] = field(repr=False)
    policy: ResultPolicy
    owned_type: type | None = field(default=None, repr=False)
    disposer: Callable[[Any], None] | None = field(default=None, repr=False)
    external_owner: object | None = field(default=None, repr=False)
    acknowledgements: ResultAcknowledgements = field(
        default_factory=ResultAcknowledgements, init=False, repr=False, compare=False,
    )


def _native_async_function(operation: Callable[..., Any]) -> bool:
    # Only actual Python functions/methods prove safe native invocation.
    # Marked sync functions, partials and arbitrary callable objects are workers.
    function = operation.__func__ if type(operation) is MethodType else operation
    return type(function) is FunctionType and bool(function.__code__.co_flags & inspect.CO_COROUTINE)


def _deferred_disposer(operation: Callable[..., Any]) -> bool:
    """Recognize declared lazy invocation forms without executing user code.

    Inspect actual Python code and transparent stdlib bindings, not arbitrary
    __wrapped__ metadata or a custom descriptor's dynamic binding. A genuinely
    synchronous callable can still violate its declared contract at runtime.
    """
    seen: set[int] = set()
    descriptor = False
    while operation is not None and id(operation) not in seen:
        seen.add(id(operation))
        kind = type(operation)
        if descriptor:
            getter = inspect.getattr_static(kind, "__get__", None)
            if getter is not None and not any(kind is cls for cls in (
                FunctionType, MethodType, staticmethod, classmethod, partialmethod,
            )) and not (issubclass(kind, partial) and
                        getter is inspect.getattr_static(partial, "__get__", None)):
                # Unknown descriptors may bind to a different callable. Do not
                # execute their binding or infer behavior from their internals.
                return False
        descriptor = False
        if kind is FunctionType:
            if operation.__code__.co_flags & (
                inspect.CO_COROUTINE | inspect.CO_GENERATOR | inspect.CO_ASYNC_GENERATOR
            ):
                return True
            # Python 3.12 does not classify unbound partialmethod wrappers.
            # Recognize the actual stdlib wrapper code and captured binding,
            # rather than trusting a user-supplied _partialmethod attribute.
            if any(operation.__code__ is code
                   for code in partialmethod._make_unbound_method.__code__.co_consts):
                binding = operation.__closure__[0].cell_contents
                if type(binding) is partialmethod:
                    operation = binding
                    continue
            # Retain the explicit markcoroutinefunction rejection. Avoid the
            # 3.13 inspect partialmethod unwrapping of arbitrary metadata.
            if inspect.getattr_static(operation, "__partialmethod__", None) is None:
                return inspect.iscoroutinefunction(operation)
            return False
        if kind is MethodType or kind is staticmethod:
            operation = operation.__func__
            continue
        if kind is classmethod:
            operation = operation.__func__
            descriptor = True
            continue
        if kind is partialmethod:
            operation = operation.func
            descriptor = True
            continue
        if kind is MethodWrapperType:
            if operation.__name__ != "__call__":
                return False
            operation = operation.__self__
            continue
        call = inspect.getattr_static(kind, "__call__", None)
        if issubclass(kind, partial) and call is partial.__call__:
            # Bypass a partial subclass's arbitrary attribute lookup; only
            # follow the underlying function when the native call is retained.
            operation = partial.func.__get__(operation)
        else:
            operation = call
            descriptor = True
    return False


def _validate_registration(
    operation: Callable[..., Any], registration: ProducerRegistration | None,
) -> ProducerRegistration:
    if (
        type(registration) is not ProducerRegistration
        or registration.producer is not operation
        or not callable(operation)
        or type(registration.policy) is not ResultPolicy
    ):
        raise ResultConfigurationError("invalid bounded authentication producer registration")
    policy = registration.policy
    owned_type = registration.owned_type
    disposer = registration.disposer
    owner = registration.external_owner
    valid = False
    if policy is ResultPolicy.STANDARD:
        valid = owned_type is None and disposer is None and owner is None
    elif policy is ResultPolicy.OWNED_CUSTOM:
        valid = (
            isinstance(owned_type, type)
            and not issubclass(owned_type, (CoroutineType, asyncio.Future))
            and (issubclass(owned_type, Awaitable) or owned_type is GeneratorType)
            and callable(disposer)
            and not _deferred_disposer(disposer)
            and owner is None
        )
    elif policy is ResultPolicy.BORROWED_FUTURE:
        valid = owned_type is None and disposer is None and owner is not None
    if not valid or (_native_async_function(operation) and policy is not ResultPolicy.STANDARD):
        raise ResultConfigurationError("incompatible bounded authentication result policy")
    return registration


def _immediate(value: Any, expected: type) -> bool:
    if expected is bool:
        return type(value) is bool
    return value is None or isinstance(value, AuthPrincipal)


def _violation(registration: ProducerRegistration) -> ResultContractError:
    registration.acknowledgements._change(violations=1)
    return ResultContractError("bounded authentication result contract violation")


def _result_kind(value: Any, registration: ProducerRegistration, expected: type) -> str:
    if _immediate(value, expected):
        return "immediate"
    if (
        registration.policy is ResultPolicy.STANDARD
        and inspect.iscoroutine(value)
        and inspect.getcoroutinestate(value) == inspect.CORO_CREATED
    ):
        return "native"
    if (
        registration.policy is ResultPolicy.OWNED_CUSTOM
        and type(value) is registration.owned_type
        and inspect.isawaitable(value)
    ):
        return "custom"
    if registration.policy is ResultPolicy.BORROWED_FUTURE and isinstance(value, asyncio.Future):
        # The worker only carries the reference. Loop affinity is checked
        # on the serving loop before claim; external ownership is declared.
        return "borrowed"
    # Invalid forms are the producer's responsibility; no inferred disposal.
    raise _violation(registration)


class _ResultHandoff:
    """One publication, one atomic claim OR abandonment disposition."""

    def __init__(self, registration: ProducerRegistration, expected: type) -> None:
        self._registration = registration
        self._expected = expected
        self._loop = asyncio.get_running_loop()
        self._lock = Lock()
        self._state = "empty"
        self._abandoned = False
        self._value: Any = None
        self._kind = ""

    @property
    def _observations(self) -> ResultAcknowledgements:
        return self._registration.acknowledgements

    def publish(self, value: Any) -> None:
        # Validate before transferring custody. The producer owns unsupported
        # forms and any resource it concealed; do not speculatively dispose.
        kind = _result_kind(value, self._registration, self._expected)
        with self._lock:
            if self._state != "empty":
                raise _violation(self._registration)
            self._value, self._kind = value, kind
            self._state = "pending"
            self._observations._change(published=1, pending=1)
            abandoned = self._abandoned
        if abandoned:
            # A successful enqueue is NOT a disposal acknowledgement.
            try:
                self._loop.call_soon_threadsafe(self._dispose)
            except BaseException:
                with self._lock:
                    if self._state == "pending":
                        self._state = "unresolved"
                        self._observations._change(pending=-1, scheduling_failures=1, unresolved=1)
                # Loop-affine cleanup cannot be improvised in this worker.
            else:
                self._observations._change(scheduled=1)

    def abandon(self) -> None:
        # Called on the serving loop when delivery fails/caller leaves.
        with self._lock:
            self._abandoned = True
            pending = self._state == "pending"
        if pending:
            self._dispose()

    def abandon_native_entry(self, value: Any) -> None:
        # A native async invocation creates its own exclusive coroutine on
        # this loop. If entry fails before publication, this caller still owns
        # that coroutine. After publication the normal cell owns disposition.
        with self._lock:
            unpublished = self._state == "empty"
            if unpublished:
                self._state = "disposing"
        if not unpublished:
            self.abandon()
            return
        self._dispose_owned(value, "native", pending_delta=0)

    def claim(self) -> tuple[str, Any]:
        with self._lock:
            if self._state != "pending" or self._abandoned:
                raise _violation(self._registration)
            value, kind = self._value, self._kind
            if (
                (kind == "native" and inspect.getcoroutinestate(value) != inspect.CORO_CREATED)
                or (kind == "borrowed" and asyncio.Future.get_loop(value) is not self._loop)
            ):
                self._state = "unresolved"
                self._value = None
                self._observations._change(pending=-1, unresolved=1)
                raise _violation(self._registration)
            self._state = "claimed"
            self._value = None
            self._observations._change(pending=-1, claimed=1)
            return kind, value

    def _dispose(self) -> None:
        # Only the serving loop executes disposal; the lock arbitrates custody,
        # not user code. Do not hold it while invoking the declared operation.
        with self._lock:
            if self._state != "pending" or not self._abandoned:
                return
            self._state = "disposing"
            value, kind = self._value, self._kind
        if kind in {"immediate", "borrowed"}:
            self._observations._change(pending=-1, discarded=1)
            with self._lock:
                self._state = "discarded"
                self._value = None
        else:
            self._dispose_owned(value, kind, pending_delta=-1)

    def _dispose_owned(self, value: Any, kind: str, *, pending_delta: int) -> None:
        if kind == "native" and (
            not inspect.iscoroutine(value) or inspect.getcoroutinestate(value) != inspect.CORO_CREATED
        ):
            # A producer broke exclusivity; never close a started coroutine.
            self._observations._change(pending=pending_delta, violations=1, unresolved=1)
            state = "unresolved"
        else:
            self._observations._change(disposal_attempts=1)
            try:
                if kind == "native":
                    outcome = value.close()
                else:
                    outcome = self._registration.disposer(value)
                if outcome is not None:
                    raise ResultContractError("authentication disposer must return None")
            except BaseException:
                # Preserve the requester's original exception/cancellation.
                # No exception text, retry, detached task or inferred success.
                self._observations._change(pending=pending_delta, disposal_failures=1, unresolved=1)
                state = "unresolved"
            else:
                self._observations._change(pending=pending_delta, disposed=1)
                state = "disposed"
        with self._lock:
            self._state = state
            self._value = None


async def _run_registered(
    registration: ProducerRegistration,
    operation: Callable[[], Any],
    blocking_work: BlockingWork,
    expected: type,
    *,
    native_async: bool = False,
) -> Any:
    handoff = _ResultHandoff(registration, expected)
    if native_async:
        # Native invocation creates and claims on this loop without suspension
        # between publication and consumption. Observe pre-entry cancellation.
        await anyio.lowlevel.checkpoint()
        created = operation()
        try:
            handoff.publish(created)
            kind, value = handoff.claim()
        except BaseException:
            handoff.abandon_native_entry(created)
            raise
    else:
        def invoke() -> None:
            handoff.publish(operation())

        try:
            await blocking_work.run_security(invoke)
            kind, value = handoff.claim()
        except BaseException:
            handoff.abandon()
            raise
    # No suspension between claim and entering the legitimate await. Only an
    # actual registered borrowed Future/Task is shielded, never opaque work.
    if kind == "borrowed":
        value = await asyncio.shield(value)
    elif kind in {"native", "custom"}:
        value = await value
    if not _immediate(value, expected):
        raise _violation(registration)
    return value


async def _invoke(
    operation: Callable[[Request], T | Awaitable[T]],
    request: Request,
    blocking_work: BlockingWork | None,
    *,
    registration: ProducerRegistration | None = None,
    expected: type = AuthPrincipal,
) -> T:
    if blocking_work is None:
        # Explicit temporary pre-910A.3 compatibility boundary only.
        result = operation(request)
        return await result if inspect.isawaitable(result) else result
    registration = _validate_registration(operation, registration)
    return await _run_registered(
        registration, lambda: operation(request), blocking_work, expected,
        native_async=_native_async_function(operation),
    )


async def resolve_principal(
    resolver: AuthResolver,
    request: Request,
    *,
    blocking_work: BlockingWork | None = None,
    registration: ProducerRegistration | None = None,
) -> AuthPrincipal | None:
    if blocking_work is not None:
        registration = _validate_registration(resolver, registration)
        # Only the exact known OIDC implementation owns this precheck.
        from .oidc import OidcSessionResolver

        if type(resolver) is OidcSessionResolver and not resolver.session_token(request):
            return None
    return await _invoke(resolver, request, blocking_work, registration=registration)


async def _csrf_allowed(
    guard: CsrfGuard,
    request: Request,
    blocking_work: BlockingWork | None = None,
    *,
    registration: ProducerRegistration | None = None,
) -> bool:
    if blocking_work is not None:
        registration = _validate_registration(guard, registration)
        from .oidc import OidcCsrfGuard

        if type(guard) is OidcCsrfGuard:
            proof = guard.precheck(request)
            if proof is None:
                return False
            return await _run_registered(
                registration, lambda: guard.validate_proof(request, proof), blocking_work, bool,
            )
    return bool(await _invoke(
        guard, request, blocking_work, registration=registration, expected=bool,
    ))


def is_auth_infrastructure_unavailable(exc: Exception) -> bool:
    # SQLAlchemy's pool TimeoutError is not Python's general TimeoutError.
    # Do not treat arbitrary OperationalError/DBAPIError as availability.
    return isinstance(exc, (AdmissionRejected, PoolTimeoutError, DisconnectionError)) or (
        isinstance(exc, DBAPIError)
        and not isinstance(exc, IntegrityError)
        and exc.connection_invalidated
    )


def auth_unavailable_response() -> JSONResponse:
    response = _error(
        503,
        "service_temporarily_unavailable",
        "Le service est temporairement indisponible. Veuillez réessayer dans quelques instants.",
    )
    response.headers["Retry-After"] = "2"
    return response


def install_authorization_middleware(
    app: Any,
    resolver: AuthResolver,
    *,
    csrf_guard: CsrfGuard | None = None,
    blocking_work: BlockingWork | None = None,
    resolver_registration: ProducerRegistration | None = None,
    csrf_registration: ProducerRegistration | None = None,
) -> None:
    if blocking_work is not None:
        _validate_registration(resolver, resolver_registration)
        if csrf_guard is not None:
            _validate_registration(csrf_guard, csrf_registration)
        elif csrf_registration is not None:
            raise ResultConfigurationError("CSRF registration without guard")

    @app.middleware("http")
    async def authorize(request: Request, call_next):
        path = request.url.path
        if path in _PUBLIC_PATHS or any(path.startswith(prefix) for prefix in _PUBLIC_PREFIXES):
            return await call_next(request)
        if not path.startswith("/api/v1/"):
            return await call_next(request)

        with performance_phase("auth"):
            try:
                principal = await resolve_principal(
                    resolver, request, blocking_work=blocking_work,
                    registration=resolver_registration,
                )
            except (AdmissionRejected, PoolTimeoutError, DisconnectionError, DBAPIError) as exc:
                if blocking_work is None or not is_auth_infrastructure_unavailable(exc):
                    raise
                return auth_unavailable_response()
            if principal is None:
                return _error(
                    401,
                    "authentication_required",
                    "Une authentification est requise pour accéder à RessourcePlanner.",
                )
            request.state.auth_principal = principal
            permission = required_permission(request.method, path)
            if permission is not None and not principal.has_permission(permission):
                return _error(
                    403,
                    "permission_denied",
                    "Vous n'avez pas la permission requise pour cette opération.",
                    context={"required_permission": permission},
                )
            for module_permission in required_module_read_permissions(request.method, path):
                if not principal.has_permission(module_permission):
                    return _error(
                        403,
                        "permission_denied",
                        "Vous n\'avez pas la permission requise pour cette opération.",
                        context={"required_permission": module_permission},
                    )
            if (
                csrf_guard is not None
                and principal.auth_mode in {"oidc", "break_glass"}
                and request.method.upper() in _UNSAFE_METHODS
            ):
                try:
                    allowed = await _csrf_allowed(
                        csrf_guard, request, blocking_work, registration=csrf_registration,
                    )
                except (AdmissionRejected, PoolTimeoutError, DisconnectionError, DBAPIError) as exc:
                    if blocking_work is None or not is_auth_infrastructure_unavailable(exc):
                        raise
                    return auth_unavailable_response()
                if not allowed:
                    return _error(
                        403,
                        "csrf_validation_failed",
                        "La requête de modification ne possède pas une preuve CSRF valide.",
                    )
        return await call_next(request)
