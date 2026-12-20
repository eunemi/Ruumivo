"""Protected administrative authentication, RBAC discovery, and gated role-assignment endpoints."""

from __future__ import annotations

from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Depends, Path, Request, Response, status

from app.core.config import Settings, get_settings
from app.core.errors import (
    AdminAuthorizationNotConfiguredError,
    AppError,
    ErrorResponse,
)
from app.dependencies.admin import (
    get_admin_rbac_backend,
    require_admin_access,
    require_permission,
    require_recent_authentication,
)
from app.middleware.request_id import get_current_request_id
from app.schemas.admin import (
    AdminContext,
    AdminMeResponse,
    AdminPermissionsMeResponse,
    AdminPermissionSummary,
    AdminRoleAssignRequest,
    AdminRoleMutationResponse,
    AdminRoleRevokeRequest,
    AdminRoleSummary,
    AdminUserRoleAssignment,
)
from app.services.admin_rbac import AdminRbacBackend

router = APIRouter(prefix="/admin", tags=["admin-rbac"])

_COMMON_ERRORS: dict[int | str, dict[str, Any]] = {
    status.HTTP_401_UNAUTHORIZED: {"model": ErrorResponse, "description": "Authentication required."},
    status.HTTP_403_FORBIDDEN: {"model": ErrorResponse, "description": "Insufficient admin permissions."},
    status.HTTP_409_CONFLICT: {"model": ErrorResponse, "description": "Conflict or protected invariant."},
    status.HTTP_503_SERVICE_UNAVAILABLE: {"model": ErrorResponse, "description": "Authorization service unavailable."},
}


def _apply_no_store(response: Response) -> None:
    response.headers["Cache-Control"] = "private, no-store"
    response.headers["Pragma"] = "no-cache"


def _require_role_mutations_enabled(request: Request) -> None:
    settings: Settings = getattr(request.app.state, "settings", None) or get_settings()
    if not settings.admin_role_mutations_enabled:
        raise AdminAuthorizationNotConfiguredError(
            message="Administrative role mutations are disabled in this environment."
        )


@router.get(
    "/me",
    response_model=AdminMeResponse,
    status_code=status.HTTP_200_OK,
    summary="Return verified administrative identity, roles, and effective permissions",
    responses=_COMMON_ERRORS,
)
async def get_admin_me(
    response: Response,
    admin: Annotated[AdminContext, Depends(require_admin_access)],
) -> AdminMeResponse:
    _apply_no_store(response)
    return AdminMeResponse(
        user_id=admin.user.user_id,
        roles=list(admin.roles),
        permissions=sorted(admin.permissions),
        aal=admin.user.aal,
        email_verified=admin.user.email_verified,
    )


@router.get(
    "/permissions/me",
    response_model=AdminPermissionsMeResponse,
    status_code=status.HTTP_200_OK,
    summary="Return effective permission keys for the authenticated administrator",
    responses=_COMMON_ERRORS,
)
async def get_admin_permissions_me(
    response: Response,
    admin: Annotated[AdminContext, Depends(require_admin_access)],
) -> AdminPermissionsMeResponse:
    _apply_no_store(response)
    return AdminPermissionsMeResponse(
        user_id=admin.user.user_id,
        permissions=sorted(admin.permissions),
    )


@router.get(
    "/roles",
    response_model=list[AdminRoleSummary],
    status_code=status.HTTP_200_OK,
    summary="List administrative roles and their configured permission mappings",
    responses=_COMMON_ERRORS,
)
async def list_admin_roles(
    response: Response,
    _admin: Annotated[AdminContext, Depends(require_permission("admin.roles.read"))],
    backend: Annotated[AdminRbacBackend, Depends(get_admin_rbac_backend)],
) -> list[AdminRoleSummary]:
    _apply_no_store(response)
    return await backend.list_roles()


@router.get(
    "/permissions",
    response_model=list[AdminPermissionSummary],
    status_code=status.HTTP_200_OK,
    summary="List granular RBAC permissions without wildcards",
    responses=_COMMON_ERRORS,
)
async def list_admin_permissions(
    response: Response,
    _admin: Annotated[AdminContext, Depends(require_permission("admin.roles.read"))],
    backend: Annotated[AdminRbacBackend, Depends(get_admin_rbac_backend)],
) -> list[AdminPermissionSummary]:
    _apply_no_store(response)
    return await backend.list_permissions()


@router.get(
    "/users/{user_id}/roles",
    response_model=list[AdminUserRoleAssignment],
    status_code=status.HTTP_200_OK,
    summary="List administrative role assignments for a specific user UUID",
    responses=_COMMON_ERRORS,
)
async def list_user_admin_roles(
    user_id: Annotated[UUID, Path(description="Target Supabase auth.users UUID.")],
    response: Response,
    _admin: Annotated[AdminContext, Depends(require_permission("admin.roles.read"))],
    _step_up: Annotated[AdminContext, Depends(require_recent_authentication())],
    backend: Annotated[AdminRbacBackend, Depends(get_admin_rbac_backend)],
) -> list[AdminUserRoleAssignment]:
    _apply_no_store(response)
    return await backend.list_user_role_assignments(user_id)


@router.post(
    "/users/{user_id}/roles",
    response_model=AdminRoleMutationResponse,
    status_code=status.HTTP_200_OK,
    summary="Assign an authorized admin role (requires step-up MFA and enabled flag)",
    responses=_COMMON_ERRORS,
)
async def assign_user_admin_role(
    user_id: Annotated[UUID, Path(description="Target verified Supabase auth.users UUID.")],
    payload: AdminRoleAssignRequest,
    request: Request,
    response: Response,
    admin: Annotated[AdminContext, Depends(require_permission("admin.roles.assign"))],
    _step_up: Annotated[AdminContext, Depends(require_recent_authentication())],
    backend: Annotated[AdminRbacBackend, Depends(get_admin_rbac_backend)],
) -> AdminRoleMutationResponse:
    _apply_no_store(response)
    _require_role_mutations_enabled(request)
    res = await backend.assign_role(
        actor_user_id=admin.user.user_id,
        target_user_id=user_id,
        role_key=payload.role_key,
        reason=payload.reason,
        expires_at=payload.expires_at,
        request_id=get_current_request_id(),
    )
    outcome = str(res.get("outcome") or "error")
    if outcome in {"role_not_found", "target_user_not_found"}:
        raise AppError(
            status_code=status.HTTP_404_NOT_FOUND,
            code="ADMIN_RESOURCE_NOT_FOUND",
            message="Requested role or user was not found.",
            headers={"Cache-Control": "private, no-store"},
        )
    if outcome in {"target_email_unverified", "invalid_expiration", "invalid_reason", "invalid_user_id"}:
        raise AppError(
            status_code=status.HTTP_400_BAD_REQUEST,
            code="ADMIN_ROLE_ASSIGN_REJECTED",
            message="Role assignment failed validation requirements.",
            headers={"Cache-Control": "private, no-store"},
        )
    return AdminRoleMutationResponse(
        outcome=outcome,
        assignment_id=UUID(str(res["assignment_id"])) if res.get("assignment_id") else None,
        target_user_id=user_id,
        role_key=str(res.get("role_key") or payload.role_key),
        expires_at=res.get("expires_at"),
    )


@router.delete(
    "/users/{user_id}/roles/{assignment_id}",
    response_model=AdminRoleMutationResponse,
    status_code=status.HTTP_200_OK,
    summary="Revoke an admin role assignment (protects final active SUPER_ADMIN)",
    responses=_COMMON_ERRORS,
)
async def revoke_user_admin_role(
    user_id: Annotated[UUID, Path(description="Target Supabase auth.users UUID.")],
    assignment_id: Annotated[UUID, Path(description="Role assignment UUID to revoke.")],
    payload: AdminRoleRevokeRequest,
    request: Request,
    response: Response,
    admin: Annotated[AdminContext, Depends(require_permission("admin.roles.revoke"))],
    _step_up: Annotated[AdminContext, Depends(require_recent_authentication())],
    backend: Annotated[AdminRbacBackend, Depends(get_admin_rbac_backend)],
) -> AdminRoleMutationResponse:
    _apply_no_store(response)
    _require_role_mutations_enabled(request)
    res = await backend.revoke_role(
        actor_user_id=admin.user.user_id,
        target_user_id=user_id,
        assignment_id=assignment_id,
        reason=payload.reason,
        request_id=get_current_request_id(),
    )
    outcome = str(res.get("outcome") or "error")
    if outcome == "not_found":
        raise AppError(
            status_code=status.HTTP_404_NOT_FOUND,
            code="ADMIN_ASSIGNMENT_NOT_FOUND",
            message="Role assignment was not found.",
            headers={"Cache-Control": "private, no-store"},
        )
    return AdminRoleMutationResponse(
        outcome=outcome,
        assignment_id=assignment_id,
        target_user_id=user_id,
        role_key=str(res["role_key"]) if res.get("role_key") else None,
    )
