"""Canonical RBAC permission registry, role defaults, and Pydantic v2 admin contracts (PART 13.2)."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.schemas.auth import AuthenticatedUser

# Canonical role keys matching supabase/migrations/20261220000100_admin_rbac_and_audit.sql.
AdminRoleKey = Literal[
    "SUPER_ADMIN",
    "CATALOGUE_MANAGER",
    "PRODUCT_EDITOR",
    "READ_ONLY_ANALYST",
]

# Canonical 31-permission registry (zero wildcards; deny-by-default for unrecognized strings).
ADMIN_PERMISSION_KEYS: frozenset[str] = frozenset(
    {
        # Administrative access (6)
        "admin.access",
        "admin.roles.read",
        "admin.roles.assign",
        "admin.roles.revoke",
        "admin.permissions.manage",
        "admin.audit.read",
        # Catalogue access (2)
        "catalogue.read",
        "catalogue.analytics.read",
        # Category management (3)
        "catalogue.categories.create",
        "catalogue.categories.update",
        "catalogue.categories.archive",
        # Product management (6)
        "catalogue.products.create",
        "catalogue.products.update_draft",
        "catalogue.products.update_published",
        "catalogue.products.publish",
        "catalogue.products.archive",
        "catalogue.products.delete",
        # Variants, media, attributes, brands, retailers, offers, import (7)
        "catalogue.variants.manage",
        "catalogue.media.manage",
        "catalogue.attributes.manage",
        "catalogue.brands.manage",
        "catalogue.retailers.manage",
        "catalogue.offers.manage",
        "catalogue.import.execute",
        # Sensitive AI & financial operations (7 — explicitly unassigned by default)
        "ai.usage.read",
        "ai.pricing.manage",
        "ai.quotas.manage",
        "ai.credits.manage",
        "ai.budgets.manage",
        "ai.execution.disable",
        "ai.execution.enable",
    }
)

SENSITIVE_AI_PERMISSIONS: frozenset[str] = frozenset(
    {
        "ai.usage.read",
        "ai.pricing.manage",
        "ai.quotas.manage",
        "ai.credits.manage",
        "ai.budgets.manage",
        "ai.execution.disable",
        "ai.execution.enable",
    }
)

# Reference matrix mirroring SQL migration defaults (used only for verification & tests;
# PostgreSQL remains the sole runtime authority).
DEFAULT_ROLE_PERMISSION_MATRIX: dict[str, frozenset[str]] = {
    "SUPER_ADMIN": frozenset(
        {
            "admin.access",
            "admin.roles.read",
            "admin.roles.assign",
            "admin.roles.revoke",
            "admin.permissions.manage",
            "admin.audit.read",
            "catalogue.read",
            "catalogue.analytics.read",
            "catalogue.categories.create",
            "catalogue.categories.update",
            "catalogue.categories.archive",
            "catalogue.products.create",
            "catalogue.products.update_draft",
            "catalogue.products.update_published",
            "catalogue.products.publish",
            "catalogue.products.archive",
            "catalogue.variants.manage",
            "catalogue.media.manage",
            "catalogue.attributes.manage",
            "catalogue.brands.manage",
            "catalogue.retailers.manage",
            "catalogue.offers.manage",
        }
    ),
    "CATALOGUE_MANAGER": frozenset(
        {
            "admin.access",
            "catalogue.read",
            "catalogue.analytics.read",
            "catalogue.categories.create",
            "catalogue.categories.update",
            "catalogue.categories.archive",
            "catalogue.products.create",
            "catalogue.products.update_draft",
            "catalogue.products.update_published",
            "catalogue.products.publish",
            "catalogue.products.archive",
            "catalogue.variants.manage",
            "catalogue.media.manage",
            "catalogue.attributes.manage",
            "catalogue.brands.manage",
            "catalogue.retailers.manage",
            "catalogue.offers.manage",
        }
    ),
    "PRODUCT_EDITOR": frozenset(
        {
            "admin.access",
            "catalogue.read",
            "catalogue.products.create",
            "catalogue.products.update_draft",
            "catalogue.variants.manage",
            "catalogue.media.manage",
            "catalogue.attributes.manage",
        }
    ),
    "READ_ONLY_ANALYST": frozenset(
        {
            "admin.access",
            "catalogue.read",
            "catalogue.analytics.read",
        }
    ),
}


class AdminContext(BaseModel):
    """Server-resolved administrative authorization context (never derived from client metadata)."""

    model_config = ConfigDict(frozen=True)

    user: AuthenticatedUser
    roles: tuple[str, ...]
    permissions: frozenset[str]

    def has_permission(self, permission_key: str) -> bool:
        return permission_key in ADMIN_PERMISSION_KEYS and permission_key in self.permissions


class AdminMeResponse(BaseModel):
    """Minimal authenticated admin identity summary returned by GET /api/v1/admin/me."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    user_id: UUID
    roles: list[str]
    permissions: list[str]
    aal: str | None = None
    email_verified: bool | None = None


class AdminPermissionsMeResponse(BaseModel):
    """Effective sorted permission set for the authenticated administrator."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    user_id: UUID
    permissions: list[str]


class AdminRoleSummary(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    id: UUID
    role_key: str
    name: str
    description: str
    is_protected: bool
    is_active: bool
    permissions: list[str] = Field(default_factory=list)


class AdminPermissionSummary(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    id: UUID
    permission_key: str
    category: Literal["admin", "catalogue", "ai"]
    is_sensitive: bool
    description: str


class AdminUserRoleAssignment(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    id: UUID
    user_id: UUID
    role_id: UUID
    role_key: str
    assigned_by: UUID | None = None
    assigned_at: datetime
    revoked_at: datetime | None = None
    revoked_by: UUID | None = None
    expires_at: datetime | None = None


class AdminRoleAssignRequest(BaseModel):
    """Strict request contract preventing forged actor/id/permission overrides."""

    model_config = ConfigDict(extra="forbid")

    role_key: str = Field(min_length=3, max_length=64, pattern=r"^[A-Z][A-Z0-9_]{2,63}$")
    reason: str = Field(min_length=3, max_length=400)
    expires_at: datetime | None = None

    @field_validator("reason")
    @classmethod
    def _clean_reason(cls, value: str) -> str:
        cleaned = value.strip()
        if len(cleaned) < 3:
            raise ValueError("Reason must contain at least 3 non-whitespace characters.")
        if "\x00" in cleaned:
            raise ValueError("Reason contains invalid control characters.")
        return cleaned


class AdminRoleRevokeRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reason: str = Field(min_length=3, max_length=400)

    @field_validator("reason")
    @classmethod
    def _clean_reason(cls, value: str) -> str:
        cleaned = value.strip()
        if len(cleaned) < 3:
            raise ValueError("Reason must contain at least 3 non-whitespace characters.")
        if "\x00" in cleaned:
            raise ValueError("Reason contains invalid control characters.")
        return cleaned


class AdminRoleMutationResponse(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    outcome: str
    assignment_id: UUID | None = None
    target_user_id: UUID
    role_key: str | None = None
    expires_at: datetime | None = None


class AdminAuditRecordInput(BaseModel):
    """Sanitized audit payload omitting tokens, secrets, prompts, or raw media."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    actor_user_id: UUID | None = None
    action: str
    resource_type: str
    resource_id: str | None = None
    request_id: str | None = None
    outcome: Literal["granted", "denied", "succeeded", "failed"]
    change_summary: dict[str, Any] | None = None
    reason: str
