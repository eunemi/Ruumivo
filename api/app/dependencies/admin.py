"""Reusable FastAPI administrative RBAC dependencies (fail-closed, PostgreSQL-authoritative)."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
import time
from typing import Annotated

from fastapi import Depends, Request

from app.core.config import Settings, get_settings
from app.core.errors import (
    AdminAuthorizationNotConfiguredError,
    AdminAuthorizationUnavailableError,
    AdminEmailVerificationRequiredError,
    AdminPermissionDeniedError,
    AdminStepUpRequiredError,
)
from app.dependencies.auth import get_current_user
from app.integrations.supabase import create_storage_admin_supabase_client
from app.middleware.request_id import get_current_request_id
from app.schemas.admin import ADMIN_PERMISSION_KEYS, AdminAuditRecordInput, AdminContext
from app.schemas.auth import AuthenticatedUser
from app.services.admin_rbac import AdminRbacBackend, SupabaseAdminRbacRepository


async def get_admin_rbac_backend(request: Request) -> AdminRbacBackend:
    """Resolves the authoritative RBAC backend or fails closed with HTTP 503."""
    injected = getattr(request.app.state, "admin_rbac_backend", None)
    if injected is not None:
        return injected

    settings: Settings = getattr(request.app.state, "settings", None) or get_settings()
    if not settings.is_storage_admin_configured:
        raise AdminAuthorizationUnavailableError(
            message="Authoritative administrative database access is not configured."
        )
    http_client = getattr(request.app.state, "supabase_http_client", None)
    admin_client = await create_storage_admin_supabase_client(settings, http_client=http_client)
    return SupabaseAdminRbacRepository(admin_client)


async def _audit_denied(
    backend: AdminRbacBackend,
    *,
    user: AuthenticatedUser,
    action: str,
    reason: str,
) -> None:
    await backend.record_audit_event(
        AdminAuditRecordInput(
            actor_user_id=user.user_id,
            action=action,
            resource_type="admin_endpoint",
            resource_id=None,
            request_id=get_current_request_id(),
            outcome="denied",
            change_summary={"has_aal2": user.aal == "aal2"},
            reason=reason,
        )
    )


async def get_current_admin(
    request: Request,
    current_user: Annotated[AuthenticatedUser, Depends(get_current_user)],
) -> AdminContext:
    """Verifies admin RBAC enablement, email verification, and live PostgreSQL `admin.access`."""
    settings: Settings = getattr(request.app.state, "settings", None) or get_settings()
    if not settings.admin_rbac_enabled:
        raise AdminAuthorizationNotConfiguredError()

    if settings.admin_require_verified_email and current_user.email_verified is not True:
        raise AdminEmailVerificationRequiredError()

    backend = await get_admin_rbac_backend(request)
    roles, permissions = await backend.get_user_effective_access(current_user.user_id)
    if "admin.access" not in permissions:
        await _audit_denied(
            backend,
            user=current_user,
            action="admin.access",
            reason="Authenticated account lacks active admin.access permission.",
        )
        raise AdminPermissionDeniedError()

    return AdminContext(user=current_user, roles=roles, permissions=permissions)


async def require_admin_access(
    admin: Annotated[AdminContext, Depends(get_current_admin)],
) -> AdminContext:
    """Alias enforcing baseline `admin.access` permission."""
    return admin


def require_permission(permission_key: str) -> Callable[..., Awaitable[AdminContext]]:
    """Dependency factory enforcing one exact recognized permission (deny-by-default)."""
    is_known = permission_key in ADMIN_PERMISSION_KEYS and "*" not in permission_key

    async def _guard(
        request: Request,
        admin: Annotated[AdminContext, Depends(get_current_admin)],
    ) -> AdminContext:
        if not is_known or not admin.has_permission(permission_key):
            backend = await get_admin_rbac_backend(request)
            await _audit_denied(
                backend,
                user=admin.user,
                action="admin.permission.check",
                reason=f"Denied missing or unrecognized permission ({permission_key[:64]}).",
            )
            raise AdminPermissionDeniedError()
        return admin

    return _guard


def require_all_permissions(
    *permission_keys: str,
) -> Callable[..., Awaitable[AdminContext]]:
    """Dependency factory enforcing every listed recognized permission."""
    all_known = bool(permission_keys) and all(
        k in ADMIN_PERMISSION_KEYS and "*" not in k for k in permission_keys
    )

    async def _guard(
        request: Request,
        admin: Annotated[AdminContext, Depends(get_current_admin)],
    ) -> AdminContext:
        if not all_known or not all(admin.has_permission(k) for k in permission_keys):
            backend = await get_admin_rbac_backend(request)
            await _audit_denied(
                backend,
                user=admin.user,
                action="admin.permissions.check",
                reason="Denied missing required permission set.",
            )
            raise AdminPermissionDeniedError()
        return admin

    return _guard


def require_recent_authentication(
    max_age_seconds: int | None = None,
) -> Callable[..., Awaitable[AdminContext]]:
    """Enforces MFA (`aal2` when required) and fresh authentication window for sensitive ops."""

    async def _guard(
        request: Request,
        admin: Annotated[AdminContext, Depends(get_current_admin)],
    ) -> AdminContext:
        settings: Settings = getattr(request.app.state, "settings", None) or get_settings()
        effective_max_age = (
            max_age_seconds
            if max_age_seconds is not None
            else settings.admin_recent_auth_max_age_seconds
        )
        if settings.admin_require_mfa_for_sensitive_ops and admin.user.aal != "aal2":
            backend = await get_admin_rbac_backend(request)
            await _audit_denied(
                backend,
                user=admin.user,
                action="admin.step_up.check",
                reason="Sensitive operation denied without verified aal2 MFA session.",
            )
            raise AdminStepUpRequiredError()

        auth_ts = admin.user.authenticated_at
        now_ts = int(time.time())
        if auth_ts is None or (now_ts - auth_ts) > effective_max_age or auth_ts > (now_ts + 60):
            backend = await get_admin_rbac_backend(request)
            await _audit_denied(
                backend,
                user=admin.user,
                action="admin.recent_auth.check",
                reason="Sensitive operation denied due to missing or stale authentication timestamp.",
            )
            raise AdminStepUpRequiredError(
                message="Please re-authenticate recently to perform this sensitive operation."
            )
        return admin

    return _guard


async def require_ai_admin(
    admin: Annotated[AdminContext, Depends(require_permission("ai.usage.read"))],
) -> AuthenticatedUser:
    """Integrates existing PART 12.13 AI cost-monitoring endpoints with centralized RBAC.

    Strictly denies catalogue managers, analysts, ordinary users, and even default SUPER_ADMIN
    unless `ai.usage.read` is explicitly granted via authorized assignment.
    """
    return admin.user
