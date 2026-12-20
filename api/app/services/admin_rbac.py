"""Authoritative PostgreSQL-backed Admin RBAC resolution, guard helpers, and audit logging."""

from __future__ import annotations

from collections.abc import Iterable
from datetime import UTC, datetime
from typing import Any, Protocol
from uuid import UUID

from supabase import AsyncClient

from app.core.errors import (
    AdminAuthorizationUnavailableError,
    AdminPrivilegeEscalationError,
    LastSuperAdminProtectedError,
)
from app.core.logging import get_logger
from app.schemas.admin import (
    ADMIN_PERMISSION_KEYS,
    AdminAuditRecordInput,
    AdminPermissionSummary,
    AdminRoleSummary,
    AdminUserRoleAssignment,
)

_logger = get_logger("ruumivo.api.admin_rbac")


def resolve_effective_permissions(
    *,
    assignments: Iterable[dict[str, Any]],
    roles_by_id: dict[str, dict[str, Any]],
    permissions_by_role_id: dict[str, set[str]],
    now: datetime | None = None,
) -> tuple[tuple[str, ...], frozenset[str]]:
    """Pure permission resolver excluding revoked, expired, inactive, and unknown permissions.

    Multiple active roles are combined by union of explicitly recognized permissions;
    if `admin.access` is absent, returns empty roles and permissions (deny-by-default).
    """
    reference_now = now or datetime.now(UTC)
    if reference_now.tzinfo is None:
        reference_now = reference_now.replace(tzinfo=UTC)

    active_roles: set[str] = set()
    effective_perms: set[str] = set()

    for row in assignments:
        if row.get("revoked_at") is not None:
            continue
        raw_exp = row.get("expires_at")
        if raw_exp is not None:
            exp_dt = (
                raw_exp
                if isinstance(raw_exp, datetime)
                else datetime.fromisoformat(str(raw_exp).replace("Z", "+00:00"))
            )
            if exp_dt.tzinfo is None:
                exp_dt = exp_dt.replace(tzinfo=UTC)
            if exp_dt <= reference_now:
                continue

        role_id = str(row.get("role_id") or "")
        role_row = roles_by_id.get(role_id)
        if not role_row or not bool(role_row.get("is_active", False)):
            continue
        role_key = str(role_row.get("role_key") or "")
        if role_key:
            active_roles.add(role_key)
        for perm in permissions_by_role_id.get(role_id, set()):
            # Strictly reject wildcard or unrecognized permission keys.
            if "*" in perm or perm not in ADMIN_PERMISSION_KEYS:
                continue
            effective_perms.add(perm)

    if "admin.access" not in effective_perms:
        return (), frozenset()
    return tuple(sorted(active_roles)), frozenset(effective_perms)


def can_edit_furniture_product_with_permissions(
    *,
    permissions: frozenset[str],
    publication_status: str,
    sub_permission: str,
) -> bool:
    """Prevents PRODUCT_EDITOR from indirectly editing published/archived records."""
    if "admin.access" not in permissions or sub_permission not in permissions:
        return False
    if publication_status == "draft":
        return "catalogue.products.update_draft" in permissions
    return "catalogue.products.update_published" in permissions


class AdminRbacBackend(Protocol):
    """Testable protocol for authoritative PostgreSQL RBAC reads and atomic RPC writes."""

    async def get_user_effective_access(
        self, user_id: UUID
    ) -> tuple[tuple[str, ...], frozenset[str]]: ...

    async def list_roles(self) -> list[AdminRoleSummary]: ...

    async def list_permissions(self) -> list[AdminPermissionSummary]: ...

    async def list_user_role_assignments(
        self, user_id: UUID
    ) -> list[AdminUserRoleAssignment]: ...

    async def assign_role(
        self,
        *,
        actor_user_id: UUID,
        target_user_id: UUID,
        role_key: str,
        reason: str,
        expires_at: datetime | None,
        request_id: str | None,
    ) -> dict[str, Any]: ...

    async def revoke_role(
        self,
        *,
        actor_user_id: UUID,
        target_user_id: UUID,
        assignment_id: UUID,
        reason: str,
        request_id: str | None,
    ) -> dict[str, Any]: ...

    async def record_audit_event(self, event: AdminAuditRecordInput) -> None: ...


class SupabaseAdminRbacRepository:
    """Server-side repository reading live PostgreSQL RBAC state (zero cross-request cache)."""

    def __init__(self, admin_client: AsyncClient) -> None:
        self._client = admin_client

    async def get_user_effective_access(
        self, user_id: UUID
    ) -> tuple[tuple[str, ...], frozenset[str]]:
        try:
            assign_resp = await (
                self._client.table("admin_user_roles")
                .select("role_id, revoked_at, expires_at")
                .eq("user_id", str(user_id))
                .execute()
            )
            roles_resp = await (
                self._client.table("admin_roles")
                .select("id, role_key, is_active")
                .execute()
            )
            rp_resp = await (
                self._client.table("admin_role_permissions")
                .select("role_id, permission_id")
                .execute()
            )
            perms_resp = await (
                self._client.table("admin_permissions")
                .select("id, permission_key")
                .execute()
            )
        except Exception as exc:
            _logger.error("Failed reading authoritative admin RBAC state (%s)", type(exc).__name__)
            raise AdminAuthorizationUnavailableError() from exc

        assignments = assign_resp.data if isinstance(assign_resp.data, list) else []
        roles_by_id = {
            str(r["id"]): r
            for r in (roles_resp.data if isinstance(roles_resp.data, list) else [])
            if isinstance(r, dict) and r.get("id")
        }
        perm_key_by_id = {
            str(p["id"]): str(p["permission_key"])
            for p in (perms_resp.data if isinstance(perms_resp.data, list) else [])
            if isinstance(p, dict) and p.get("id") and p.get("permission_key")
        }
        perms_by_role: dict[str, set[str]] = {}
        for link in (rp_resp.data if isinstance(rp_resp.data, list) else []):
            if not isinstance(link, dict):
                continue
            rid = str(link.get("role_id") or "")
            pkey = perm_key_by_id.get(str(link.get("permission_id") or ""))
            if rid and pkey:
                perms_by_role.setdefault(rid, set()).add(pkey)

        return resolve_effective_permissions(
            assignments=assignments,
            roles_by_id=roles_by_id,
            permissions_by_role_id=perms_by_role,
        )

    async def list_roles(self) -> list[AdminRoleSummary]:
        try:
            roles_resp = await (
                self._client.table("admin_roles")
                .select("id, role_key, name, description, is_protected, is_active")
                .order("role_key")
                .execute()
            )
            rp_resp = await (
                self._client.table("admin_role_permissions")
                .select("role_id, permission_id")
                .execute()
            )
            perms_resp = await (
                self._client.table("admin_permissions")
                .select("id, permission_key")
                .execute()
            )
        except Exception as exc:
            _logger.error("Failed listing admin roles (%s)", type(exc).__name__)
            raise AdminAuthorizationUnavailableError() from exc

        perm_key_by_id = {
            str(p["id"]): str(p["permission_key"])
            for p in (perms_resp.data if isinstance(perms_resp.data, list) else [])
            if isinstance(p, dict) and p.get("id") and p.get("permission_key")
        }
        perms_by_role: dict[str, list[str]] = {}
        for link in (rp_resp.data if isinstance(rp_resp.data, list) else []):
            if isinstance(link, dict):
                rid = str(link.get("role_id") or "")
                pkey = perm_key_by_id.get(str(link.get("permission_id") or ""))
                if rid and pkey:
                    perms_by_role.setdefault(rid, []).append(pkey)

        results: list[AdminRoleSummary] = []
        for row in (roles_resp.data if isinstance(roles_resp.data, list) else []):
            if not isinstance(row, dict):
                continue
            rid = str(row["id"])
            results.append(
                AdminRoleSummary(
                    id=UUID(rid),
                    role_key=str(row["role_key"]),
                    name=str(row["name"]),
                    description=str(row["description"]),
                    is_protected=bool(row.get("is_protected", False)),
                    is_active=bool(row.get("is_active", False)),
                    permissions=sorted(perms_by_role.get(rid, [])),
                )
            )
        return results

    async def list_permissions(self) -> list[AdminPermissionSummary]:
        try:
            resp = await (
                self._client.table("admin_permissions")
                .select("id, permission_key, category, is_sensitive, description")
                .order("permission_key")
                .execute()
            )
        except Exception as exc:
            _logger.error("Failed listing admin permissions (%s)", type(exc).__name__)
            raise AdminAuthorizationUnavailableError() from exc

        rows = resp.data if isinstance(resp.data, list) else []
        return [
            AdminPermissionSummary(
                id=UUID(str(r["id"])),
                permission_key=str(r["permission_key"]),
                category=r["category"],
                is_sensitive=bool(r.get("is_sensitive", False)),
                description=str(r["description"]),
            )
            for r in rows
            if isinstance(r, dict)
        ]

    async def list_user_role_assignments(self, user_id: UUID) -> list[AdminUserRoleAssignment]:
        try:
            assign_resp = await (
                self._client.table("admin_user_roles")
                .select("id, user_id, role_id, assigned_by, assigned_at, revoked_at, revoked_by, expires_at")
                .eq("user_id", str(user_id))
                .order("assigned_at", desc=True)
                .execute()
            )
            roles_resp = await (
                self._client.table("admin_roles").select("id, role_key").execute()
            )
        except Exception as exc:
            _logger.error("Failed listing user role assignments (%s)", type(exc).__name__)
            raise AdminAuthorizationUnavailableError() from exc

        role_key_by_id = {
            str(r["id"]): str(r["role_key"])
            for r in (roles_resp.data if isinstance(roles_resp.data, list) else [])
            if isinstance(r, dict) and r.get("id") and r.get("role_key")
        }
        rows = assign_resp.data if isinstance(assign_resp.data, list) else []
        return [
            AdminUserRoleAssignment(
                id=UUID(str(r["id"])),
                user_id=UUID(str(r["user_id"])),
                role_id=UUID(str(r["role_id"])),
                role_key=role_key_by_id.get(str(r["role_id"]), "UNKNOWN"),
                assigned_by=UUID(str(r["assigned_by"])) if r.get("assigned_by") else None,
                assigned_at=r["assigned_at"],
                revoked_at=r.get("revoked_at"),
                revoked_by=UUID(str(r["revoked_by"])) if r.get("revoked_by") else None,
                expires_at=r.get("expires_at"),
            )
            for r in rows
            if isinstance(r, dict)
        ]

    async def assign_role(
        self,
        *,
        actor_user_id: UUID,
        target_user_id: UUID,
        role_key: str,
        reason: str,
        expires_at: datetime | None,
        request_id: str | None,
    ) -> dict[str, Any]:
        try:
            rpc_resp = await self._client.rpc(
                "assign_admin_role_atomic",
                {
                    "p_actor_user_id": str(actor_user_id),
                    "p_target_user_id": str(target_user_id),
                    "p_role_key": role_key,
                    "p_reason": reason,
                    "p_expires_at": expires_at.isoformat() if expires_at else None,
                    "p_request_id": request_id,
                },
            ).execute()
        except Exception as exc:
            _logger.error("Admin role assignment RPC failed (%s)", type(exc).__name__)
            raise AdminAuthorizationUnavailableError() from exc

        payload = rpc_resp.data if isinstance(rpc_resp.data, dict) else {}
        outcome = str(payload.get("outcome") or "error")
        if outcome in {"self_assignment_blocked", "privilege_escalation_blocked", "forbidden"}:
            raise AdminPrivilegeEscalationError()
        return payload

    async def revoke_role(
        self,
        *,
        actor_user_id: UUID,
        target_user_id: UUID,
        assignment_id: UUID,
        reason: str,
        request_id: str | None,
    ) -> dict[str, Any]:
        try:
            rpc_resp = await self._client.rpc(
                "revoke_admin_role_atomic",
                {
                    "p_actor_user_id": str(actor_user_id),
                    "p_target_user_id": str(target_user_id),
                    "p_assignment_id": str(assignment_id),
                    "p_reason": reason,
                    "p_request_id": request_id,
                },
            ).execute()
        except Exception as exc:
            _logger.error("Admin role revocation RPC failed (%s)", type(exc).__name__)
            raise AdminAuthorizationUnavailableError() from exc

        payload = rpc_resp.data if isinstance(rpc_resp.data, dict) else {}
        outcome = str(payload.get("outcome") or "error")
        if outcome == "last_super_admin_protected":
            raise LastSuperAdminProtectedError()
        if outcome == "forbidden":
            raise AdminPrivilegeEscalationError()
        return payload

    async def record_audit_event(self, event: AdminAuditRecordInput) -> None:
        try:
            await self._client.rpc(
                "record_admin_audit_log",
                {
                    "p_actor_user_id": str(event.actor_user_id) if event.actor_user_id else None,
                    "p_action": event.action,
                    "p_resource_type": event.resource_type,
                    "p_resource_id": event.resource_id,
                    "p_request_id": event.request_id,
                    "p_outcome": event.outcome,
                    "p_change_summary": event.change_summary,
                    "p_reason": event.reason,
                },
            ).execute()
        except Exception as exc:
            # Never emit raw secrets/payloads; log only exception type for ops visibility.
            _logger.warning("Failed writing admin audit event (%s)", type(exc).__name__)
