from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
import inspect
from threading import Lock
from types import FunctionType, MethodType
from typing import Any, TypeVar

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


def _native_async_function(operation: Callable[..., Any]) -> bool:
    # Inspect only an actual Python function's code (or actual bound method).
    # A marked sync function, wrapper, partial or arbitrary callable is not
    # proof that invoking it on the serving loop cannot run synchronous SQL.
    function = operation.__func__ if type(operation) is MethodType else operation
    return type(function) is FunctionType and bool(function.__code__.co_flags & inspect.CO_COROUTINE)


async def _invoke(
    operation: Callable[[Request], T | Awaitable[T]],
    request: Request,
    blocking_work: BlockingWork | None,
) -> T:
    if blocking_work is None or _native_async_function(operation):
        # None is the explicit, temporary pre-910A.3 composition boundary.
        # No retry or fallback to this path after rejected admission.
        result = operation(request)
    else:
        # A sync callable may return a coroutine. Its invocation belongs to
        # the worker, but its asynchronous body belongs to the serving loop.
        # If the requester disappears before the handoff, close an unclaimed
        # native coroutine on that loop rather than leaving it unawaited.
        loop = asyncio.get_running_loop()
        lock = Lock()
        abandoned = False
        pending = None

        def invoke():
            nonlocal pending
            value = operation(request)
            if inspect.iscoroutine(value):
                with lock:
                    if abandoned:
                        loop.call_soon_threadsafe(lambda: value.close())
                    else:
                        pending = value
            return value

        try:
            result = await blocking_work.run_security(invoke)
        except BaseException:
            # Failure before ownership transfers to the requester. Exactly one
            # side takes responsibility for an unstarted native coroutine.
            with lock:
                abandoned = True
                unclaimed = pending
                pending = None
            if unclaimed is not None:
                unclaimed.close()
            raise
        else:
            # No suspension between the successful handoff and claiming it.
            # Cancellation of the async body is now ordinary await cancellation.
            with lock:
                pending = None

    if inspect.isawaitable(result):
        return await result
    return result


async def resolve_principal(
    resolver: AuthResolver,
    request: Request,
    *,
    blocking_work: BlockingWork | None = None,
) -> AuthPrincipal | None:
    if blocking_work is not None:
        # Only the exact known OIDC implementation owns this precheck.
        # Arbitrary custom resolvers remain authoritative, even without a cookie.
        from .oidc import OidcSessionResolver

        if type(resolver) is OidcSessionResolver and not resolver.session_token(request):
            return None
    return await _invoke(resolver, request, blocking_work)


async def _csrf_allowed(
    guard: CsrfGuard,
    request: Request,
    blocking_work: BlockingWork | None = None,
) -> bool:
    if blocking_work is not None:
        from .oidc import OidcCsrfGuard

        if type(guard) is OidcCsrfGuard:
            proof = guard.precheck(request)
            if proof is None:
                return False
            return await blocking_work.run_security(lambda: guard.validate_proof(request, proof))
    return bool(await _invoke(guard, request, blocking_work))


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
) -> None:
    @app.middleware("http")
    async def authorize(request: Request, call_next):
        path = request.url.path
        if path in _PUBLIC_PATHS or any(path.startswith(prefix) for prefix in _PUBLIC_PREFIXES):
            return await call_next(request)
        if not path.startswith("/api/v1/"):
            return await call_next(request)

        with performance_phase("auth"):
            try:
                principal = await resolve_principal(resolver, request, blocking_work=blocking_work)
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
                    allowed = await _csrf_allowed(csrf_guard, request, blocking_work)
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
