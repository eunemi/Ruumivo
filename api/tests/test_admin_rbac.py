"""Offline unit, FastAPI endpoint, concurrency, and SQL hygiene tests for PART 13.2 Admin RBAC."""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime, timedelta
from pathlib import Path
import re
import threading
import time
from typing import Any
import unittest
from uuid import UUID, uuid4

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.core.config import get_settings
from app.core.errors import register_exception_handlers
from app.core.security import SupabaseJwtVerifier
from app.api.v1.router import api_v1_router
from app.schemas.admin import (
    ADMIN_PERMISSION_KEYS,
    DEFAULT_ROLE_PERMISSION_MATRIX,
    SENSITIVE_AI_PERMISSIONS,
    AdminAuditRecordInput,
    AdminPermissionSummary,
    AdminRoleAssignRequest,
    AdminRoleSummary,
    AdminUserRoleAssignment,
)
from app.services.admin_rbac import (
    can_edit_furniture_product_with_permissions,
    resolve_effective_permissions,
)
from tests.jwt_fixtures import (
    TEST_PUBLISHABLE_KEY,
    TEST_SUPABASE_URL,
    EphemeralEcKeypair,
)

REPO_ROOT = Path(__file__).resolve().parents[2]
MIGRATION_PATH = REPO_ROOT / "supabase/migrations/20261220000100_admin_rbac_and_audit.sql"
SQL_TEST_PATH = REPO_ROOT / "supabase/tests/admin_rbac_verification.sql"


class _InMemoryAdminRbacBackend:
    """Thread-safe offline RBAC store mirroring PostgreSQL advisory-lock RPC semantics."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self.roles: dict[str, dict[str, Any]] = {}
        self.permissions: dict[str, dict[str, Any]] = {}
        self.role_perms: dict[str, set[str]] = {}
        self.assignments: dict[UUID, dict[str, Any]] = {}
        self.audit_logs: list[AdminAuditRecordInput] = []
        self.verified_emails: set[UUID] = set()
        self.raise_unavailable = False

        for role_key, perms in DEFAULT_ROLE_PERMISSION_MATRIX.items():
            rid = str(uuid4())
            self.roles[role_key] = {
                "id": rid,
                "role_key": role_key,
                "name": role_key.replace("_", " ").title(),
                "description": f"{role_key} synthetic test role",
                "is_protected": True,
                "is_active": True,
            }
            self.role_perms[rid] = set(perms)

        for perm in sorted(ADMIN_PERMISSION_KEYS):
            pid = str(uuid4())
            cat = perm.split(".")[0]
            self.permissions[perm] = {
                "id": pid,
                "permission_key": perm,
                "category": cat if cat in ("admin", "catalogue", "ai") else "admin",
                "is_sensitive": perm in SENSITIVE_AI_PERMISSIONS or perm.endswith((".assign", ".revoke", ".publish", ".delete")),
                "description": f"Synthetic permission {perm}",
            }

    def seed_assignment(
        self,
        *,
        user_id: UUID,
        role_key: str,
        revoked_at: datetime | None = None,
        expires_at: datetime | None = None,
        extra_permissions: set[str] | None = None,
    ) -> UUID:
        with self._lock:
            role_id = self.roles[role_key]["id"]
            if extra_permissions:
                self.role_perms[role_id].update(extra_permissions)
            aid = uuid4()
            self.assignments[aid] = {
                "id": aid,
                "user_id": user_id,
                "role_id": role_id,
                "role_key": role_key,
                "assigned_by": None,
                "assigned_at": datetime.now(UTC) - timedelta(hours=1),
                "revoked_at": revoked_at,
                "revoked_by": None,
                "expires_at": expires_at,
            }
            self.verified_emails.add(user_id)
            return aid

    async def get_user_effective_access(self, user_id: UUID) -> tuple[tuple[str, ...], frozenset[str]]:
        if self.raise_unavailable:
            from app.core.errors import AdminAuthorizationUnavailableError
            raise AdminAuthorizationUnavailableError()
        with self._lock:
            rows = [a for a in self.assignments.values() if a["user_id"] == user_id]
            roles_by_id = {r["id"]: r for r in self.roles.values()}
            return resolve_effective_permissions(
                assignments=rows,
                roles_by_id=roles_by_id,
                permissions_by_role_id={k: set(v) for k, v in self.role_perms.items()},
            )

    async def list_roles(self) -> list[AdminRoleSummary]:
        with self._lock:
            return [
                AdminRoleSummary(
                    id=UUID(r["id"]),
                    role_key=r["role_key"],
                    name=r["name"],
                    description=r["description"],
                    is_protected=r["is_protected"],
                    is_active=r["is_active"],
                    permissions=sorted(self.role_perms[r["id"]]),
                )
                for r in sorted(self.roles.values(), key=lambda x: x["role_key"])
            ]

    async def list_permissions(self) -> list[AdminPermissionSummary]:
        with self._lock:
            return [
                AdminPermissionSummary(
                    id=UUID(p["id"]),
                    permission_key=p["permission_key"],
                    category=p["category"],
                    is_sensitive=p["is_sensitive"],
                    description=p["description"],
                )
                for p in sorted(self.permissions.values(), key=lambda x: x["permission_key"])
            ]

    async def list_user_role_assignments(self, user_id: UUID) -> list[AdminUserRoleAssignment]:
        with self._lock:
            return [
                AdminUserRoleAssignment(
                    id=a["id"],
                    user_id=a["user_id"],
                    role_id=UUID(a["role_id"]),
                    role_key=a["role_key"],
                    assigned_by=a["assigned_by"],
                    assigned_at=a["assigned_at"],
                    revoked_at=a["revoked_at"],
                    revoked_by=a["revoked_by"],
                    expires_at=a["expires_at"],
                )
                for a in self.assignments.values()
                if a["user_id"] == user_id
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
        from app.core.errors import AdminPrivilegeEscalationError

        with self._lock:
            if actor_user_id == target_user_id:
                self.audit_logs.append(
                    AdminAuditRecordInput(
                        actor_user_id=actor_user_id,
                        action="admin.role.assign",
                        resource_type="admin_user_roles",
                        resource_id=str(target_user_id),
                        request_id=request_id,
                        outcome="denied",
                        reason="Self-assignment blocked",
                    )
                )
                raise AdminPrivilegeEscalationError()
            role = self.roles.get(role_key)
            if not role:
                return {"outcome": "role_not_found"}
            actor_rows = [a for a in self.assignments.values() if a["user_id"] == actor_user_id]
            roles_by_id = {r["id"]: r for r in self.roles.values()}
            _, actor_perms = resolve_effective_permissions(
                assignments=actor_rows,
                roles_by_id=roles_by_id,
                permissions_by_role_id={k: set(v) for k, v in self.role_perms.items()},
            )
            if not self.role_perms[role["id"]].issubset(actor_perms):
                raise AdminPrivilegeEscalationError()
            for a in self.assignments.values():
                if a["user_id"] == target_user_id and a["role_id"] == role["id"] and a["revoked_at"] is None:
                    return {"outcome": "already_assigned", "assignment_id": str(a["id"]), "role_key": role_key}
            aid = uuid4()
            self.assignments[aid] = {
                "id": aid,
                "user_id": target_user_id,
                "role_id": role["id"],
                "role_key": role_key,
                "assigned_by": actor_user_id,
                "assigned_at": datetime.now(UTC),
                "revoked_at": None,
                "revoked_by": None,
                "expires_at": expires_at,
            }
            self.audit_logs.append(
                AdminAuditRecordInput(
                    actor_user_id=actor_user_id,
                    action="admin.role.assign",
                    resource_type="admin_user_roles",
                    resource_id=str(aid),
                    request_id=request_id,
                    outcome="succeeded",
                    change_summary={"target_user_id": str(target_user_id), "role_key": role_key},
                    reason=reason,
                )
            )
            return {"outcome": "assigned", "assignment_id": str(aid), "role_key": role_key, "expires_at": expires_at}

    async def revoke_role(
        self,
        *,
        actor_user_id: UUID,
        target_user_id: UUID,
        assignment_id: UUID,
        reason: str,
        request_id: str | None,
    ) -> dict[str, Any]:
        from app.core.errors import LastSuperAdminProtectedError

        with self._lock:
            row = self.assignments.get(assignment_id)
            if not row or row["user_id"] != target_user_id:
                return {"outcome": "not_found"}
            if row["revoked_at"] is not None:
                return {"outcome": "already_revoked", "assignment_id": str(assignment_id)}
            if row["role_key"] == "SUPER_ADMIN":
                now = datetime.now(UTC)
                remaining = [
                    a
                    for a in self.assignments.values()
                    if a["id"] != assignment_id
                    and a["role_key"] == "SUPER_ADMIN"
                    and a["revoked_at"] is None
                    and (a["expires_at"] is None or a["expires_at"] > now)
                ]
                if len(remaining) < 1:
                    raise LastSuperAdminProtectedError()
            row["revoked_at"] = datetime.now(UTC)
            row["revoked_by"] = actor_user_id
            self.audit_logs.append(
                AdminAuditRecordInput(
                    actor_user_id=actor_user_id,
                    action="admin.role.revoke",
                    resource_type="admin_user_roles",
                    resource_id=str(assignment_id),
                    request_id=request_id,
                    outcome="succeeded",
                    change_summary={"target_user_id": str(target_user_id), "role_key": row["role_key"]},
                    reason=reason,
                )
            )
            return {"outcome": "revoked", "assignment_id": str(assignment_id), "role_key": row["role_key"]}

    async def record_audit_event(self, event: AdminAuditRecordInput) -> None:
        with self._lock:
            self.audit_logs.append(event)


def _make_token(
    keypair: EphemeralEcKeypair,
    user_id: UUID,
    *,
    aal: str = "aal1",
    email_verified: bool = True,
    iat_offset: int = 0,
    exp_offset: int = 3600,
    extra: dict[str, Any] | None = None,
) -> str:
    now = int(time.time())
    extra_claims: dict[str, Any] = {
        "auth_time": now + iat_offset,
        "aal": aal,
        "email_verified": email_verified,
    }
    if extra:
        extra_claims.update(extra)
    return keypair.issue_token(
        sub=str(user_id),
        iat_offset=iat_offset,
        exp_offset=exp_offset,
        extra_claims=extra_claims,
    )


class AdminRbacSqlHygieneTests(unittest.TestCase):
    def setUp(self) -> None:
        self.sql = MIGRATION_PATH.read_text(encoding="utf-8")
        self.sql_test = SQL_TEST_PATH.read_text(encoding="utf-8")

    def test_all_rbac_tables_have_rls_and_zero_anon_or_write_grants(self) -> None:
        for tbl in (
            "public.admin_roles",
            "public.admin_permissions",
            "public.admin_role_permissions",
            "public.admin_user_roles",
            "public.admin_audit_logs",
        ):
            self.assertIn(f"CREATE TABLE {tbl}", self.sql)
            self.assertIn(f"'{tbl}'", self.sql)
        self.assertNotIn("GRANT INSERT", self.sql)
        self.assertNotIn("GRANT UPDATE", self.sql)
        self.assertNotIn("GRANT DELETE", self.sql)
        self.assertNotIn("GRANT ALL", self.sql)

    def test_all_31_permissions_and_4_roles_present_without_wildcards(self) -> None:
        self.assertEqual(len(ADMIN_PERMISSION_KEYS), 31)
        for role_key in ("SUPER_ADMIN", "CATALOGUE_MANAGER", "PRODUCT_EDITOR", "READ_ONLY_ANALYST"):
            self.assertIn(f"'{role_key}'", self.sql)
        for perm in ADMIN_PERMISSION_KEYS:
            self.assertNotIn("*", perm)
            self.assertIn(f"'{perm}'", self.sql)

    def test_security_definer_functions_lock_search_path_and_default_ai_unassigned(self) -> None:
        blocks = re.findall(r"CREATE OR REPLACE FUNCTION[\s\S]*?AS \$\$", self.sql)
        self.assertGreaterEqual(len(blocks), 8)
        for blk in blocks:
            self.assertIn("SET search_path = ''", blk)
        self.assertIn("pg_catalog.pg_advisory_xact_lock", self.sql)
        self.assertIn("last_super_admin_protected", self.sql)
        self.assertIn("ROLLBACK;", self.sql_test)
        for role_key, perms in DEFAULT_ROLE_PERMISSION_MATRIX.items():
            self.assertEqual(perms.intersection(SENSITIVE_AI_PERMISSIONS), set(), role_key)
            self.assertNotIn("catalogue.products.delete", perms)
            self.assertNotIn("catalogue.import.execute", perms)


class AdminRbacEndpointsAndSecurityTests(unittest.TestCase):
    def setUp(self) -> None:
        self.keypair = EphemeralEcKeypair("admin-rbac-kid")
        self.settings = get_settings(
            env_file=None,
            app_env="testing",
            supabase_url=TEST_SUPABASE_URL,
            supabase_publishable_key=TEST_PUBLISHABLE_KEY,
            admin_rbac_enabled=True,
            admin_role_mutations_enabled=True,
            admin_require_mfa_for_sensitive_ops=True,
            admin_require_verified_email=True,
            admin_recent_auth_max_age_seconds=900,
        )
        self.backend = _InMemoryAdminRbacBackend()
        self.app = FastAPI()
        self.app.state.settings = self.settings
        self.app.state.admin_rbac_backend = self.backend
        verifier = SupabaseJwtVerifier(self.settings)
        verifier._keys_by_kid = {self.keypair.kid: self.keypair.to_jwk()}
        verifier._jwks_fetched_at = time.monotonic()
        self.app.state.jwt_verifier = verifier
        register_exception_handlers(self.app, self.settings)
        self.app.include_router(api_v1_router, prefix="/api/v1")
        self.client = TestClient(self.app)

        self.super_a = uuid4()
        self.super_b = uuid4()
        self.mgr = uuid4()
        self.editor = uuid4()
        self.analyst = uuid4()
        self.ordinary = uuid4()
        self.ai_viewer = uuid4()

        self.super_a_aid = self.backend.seed_assignment(user_id=self.super_a, role_key="SUPER_ADMIN")
        self.super_b_aid = self.backend.seed_assignment(user_id=self.super_b, role_key="SUPER_ADMIN")
        self.backend.seed_assignment(user_id=self.mgr, role_key="CATALOGUE_MANAGER")
        self.backend.seed_assignment(user_id=self.editor, role_key="PRODUCT_EDITOR")
        self.backend.seed_assignment(user_id=self.analyst, role_key="READ_ONLY_ANALYST")
        # Grant ai.usage.read explicitly on isolated test identity (not default role)
        self.backend.seed_assignment(
            user_id=self.ai_viewer,
            role_key="READ_ONLY_ANALYST",
        )
        # Note: assign dedicated AI role with ai.usage.read only to ai_viewer
        ai_rid = str(uuid4())
        self.backend.roles["AI_COST_VIEWER_TEST"] = {
            "id": ai_rid,
            "role_key": "AI_COST_VIEWER_TEST",
            "name": "AI Viewer Test",
            "description": "Synthetic AI usage read-only test role",
            "is_protected": False,
            "is_active": True,
        }
        self.backend.role_perms[ai_rid] = {"admin.access", "ai.usage.read"}
        self.backend.assignments[uuid4()] = {
            "id": uuid4(),
            "user_id": self.ai_viewer,
            "role_id": ai_rid,
            "role_key": "AI_COST_VIEWER_TEST",
            "assigned_by": None,
            "assigned_at": datetime.now(UTC) - timedelta(hours=1),
            "revoked_at": None,
            "revoked_by": None,
            "expires_at": None,
        }

    def test_anonymous_ordinary_unverified_and_disabled_flags_denied(self) -> None:
        self.assertEqual(self.client.get("/api/v1/admin/me").status_code, 401)
        tok_ord = _make_token(self.keypair, self.ordinary)
        resp_ord = self.client.get("/api/v1/admin/me", headers={"Authorization": f"Bearer {tok_ord}"})
        self.assertEqual(resp_ord.status_code, 403)
        self.assertEqual(resp_ord.headers.get("Cache-Control"), "private, no-store")

        tok_unverified = _make_token(self.keypair, self.super_a, email_verified=False)
        resp_unv = self.client.get("/api/v1/admin/me", headers={"Authorization": f"Bearer {tok_unverified}"})
        self.assertEqual(resp_unv.status_code, 403)
        self.assertEqual(resp_unv.json()["error"]["code"], "ADMIN_EMAIL_NOT_VERIFIED")

        # Expired JWT rejected 401
        tok_exp = _make_token(self.keypair, self.super_a, iat_offset=-7200, exp_offset=-3600)
        self.assertEqual(
            self.client.get("/api/v1/admin/me", headers={"Authorization": f"Bearer {tok_exp}"}).status_code,
            401,
        )

        # Disabled RBAC flag fails closed 403 ADMIN_AUTHORIZATION_NOT_CONFIGURED
        self.app.state.settings = self.settings.model_copy(update={"admin_rbac_enabled": False})
        tok_sa = _make_token(self.keypair, self.super_a)
        resp_off = self.client.get("/api/v1/admin/me", headers={"Authorization": f"Bearer {tok_sa}"})
        self.assertEqual(resp_off.status_code, 403)
        self.assertEqual(resp_off.json()["error"]["code"], "ADMIN_AUTHORIZATION_NOT_CONFIGURED")

    def test_role_separation_revocation_expiration_and_ai_endpoint_integration(self) -> None:
        # Each role gets only its approved permissions.
        tok_mgr = _make_token(self.keypair, self.mgr, aal="aal2")
        mgr_me = self.client.get("/api/v1/admin/me", headers={"Authorization": f"Bearer {tok_mgr}"})
        self.assertEqual(mgr_me.status_code, 200)
        self.assertEqual(mgr_me.headers.get("Cache-Control"), "private, no-store")
        self.assertIn("catalogue.products.publish", mgr_me.json()["permissions"])
        self.assertNotIn("admin.roles.assign", mgr_me.json()["permissions"])
        self.assertNotIn("ai.usage.read", mgr_me.json()["permissions"])

        # Catalogue manager cannot assign roles or read AI cost monitoring.
        assign_attempt = self.client.post(
            f"/api/v1/admin/users/{self.ordinary}/roles",
            json={"role_key": "READ_ONLY_ANALYST", "reason": "Unauthorized escalation"},
            headers={"Authorization": f"Bearer {tok_mgr}"},
        )
        self.assertEqual(assign_attempt.status_code, 403)
        self.assertEqual(
            self.client.get("/api/v1/admin/ai-usage", headers={"Authorization": f"Bearer {tok_mgr}"}).status_code,
            403,
        )

        # Default SUPER_ADMIN also denied AI cost monitoring until explicitly granted ai.usage.read.
        tok_sa = _make_token(self.keypair, self.super_a, aal="aal2")
        self.assertEqual(
            self.client.get("/api/v1/admin/ai-usage", headers={"Authorization": f"Bearer {tok_sa}"}).status_code,
            403,
        )

        # Explicit ai.usage.read holder succeeds.
        tok_ai = _make_token(self.keypair, self.ai_viewer)
        self.assertEqual(
            self.client.get("/api/v1/admin/ai-usage", headers={"Authorization": f"Bearer {tok_ai}"}).status_code,
            200,
        )

        # Product editor cannot indirectly edit published products.
        self.assertTrue(
            can_edit_furniture_product_with_permissions(
                permissions=DEFAULT_ROLE_PERMISSION_MATRIX["PRODUCT_EDITOR"],
                publication_status="draft",
                sub_permission="catalogue.variants.manage",
            )
        )
        self.assertFalse(
            can_edit_furniture_product_with_permissions(
                permissions=DEFAULT_ROLE_PERMISSION_MATRIX["PRODUCT_EDITOR"],
                publication_status="published",
                sub_permission="catalogue.variants.manage",
            )
        )

        # Revoked access token stops working immediately because PostgreSQL is re-read per request.
        tok_sa_b = _make_token(self.keypair, self.super_b, aal="aal2")
        self.assertEqual(
            self.client.get("/api/v1/admin/me", headers={"Authorization": f"Bearer {tok_sa_b}"}).status_code,
            200,
        )
        rev_resp = self.client.request(
            "DELETE",
            f"/api/v1/admin/users/{self.super_b}/roles/{self.super_b_aid}",
            json={"reason": "Rotating secondary admin"},
            headers={"Authorization": f"Bearer {tok_sa}"},
        )
        self.assertEqual(rev_resp.status_code, 200)
        self.assertEqual(
            self.client.get("/api/v1/admin/me", headers={"Authorization": f"Bearer {tok_sa_b}"}).status_code,
            403,
        )

        # Expired assignment excluded.
        expired_user = uuid4()
        self.backend.seed_assignment(
            user_id=expired_user,
            role_key="READ_ONLY_ANALYST",
            expires_at=datetime.now(UTC) - timedelta(seconds=1),
        )
        tok_expired_role = _make_token(self.keypair, expired_user)
        self.assertEqual(
            self.client.get("/api/v1/admin/me", headers={"Authorization": f"Bearer {tok_expired_role}"}).status_code,
            403,
        )

    def test_step_up_mfa_self_promotion_extra_forbid_and_503_outage(self) -> None:
        # Missing aal2 blocks sensitive role assignment even for SUPER_ADMIN.
        tok_aal1 = _make_token(self.keypair, self.super_a, aal="aal1")
        r_mfa = self.client.post(
            f"/api/v1/admin/users/{self.ordinary}/roles",
            json={"role_key": "READ_ONLY_ANALYST", "reason": "No MFA attempt"},
            headers={"Authorization": f"Bearer {tok_aal1}"},
        )
        self.assertEqual(r_mfa.status_code, 403)
        self.assertEqual(r_mfa.json()["error"]["code"], "ADMIN_STEP_UP_REQUIRED")

        # Stale auth_time blocks step-up.
        tok_stale = _make_token(self.keypair, self.super_a, aal="aal2", iat_offset=-1200)
        r_stale = self.client.post(
            f"/api/v1/admin/users/{self.ordinary}/roles",
            json={"role_key": "READ_ONLY_ANALYST", "reason": "Stale auth attempt"},
            headers={"Authorization": f"Bearer {tok_stale}"},
        )
        self.assertEqual(r_stale.status_code, 403)
        self.assertEqual(r_stale.json()["error"]["code"], "ADMIN_STEP_UP_REQUIRED")

        # Self-assignment blocked 403.
        tok_aal2 = _make_token(self.keypair, self.super_a, aal="aal2")
        r_self = self.client.post(
            f"/api/v1/admin/users/{self.super_a}/roles",
            json={"role_key": "CATALOGUE_MANAGER", "reason": "Self assign check"},
            headers={"Authorization": f"Bearer {tok_aal2}"},
        )
        self.assertEqual(r_self.status_code, 403)

        # Forged extra fields rejected 422.
        with self.assertRaises(Exception):
            AdminRoleAssignRequest(
                role_key="READ_ONLY_ANALYST",
                reason="Valid reason",
                actor_user_id=str(self.super_a),  # type: ignore[call-arg]
            )

        # Outage fails closed 503.
        self.backend.raise_unavailable = True
        r_503 = self.client.get("/api/v1/admin/me", headers={"Authorization": f"Bearer {tok_aal2}"})
        self.assertEqual(r_503.status_code, 503)

    def test_concurrent_revocations_protect_final_super_admin(self) -> None:
        results: list[str] = []
        lock = threading.Lock()

        def worker(actor: UUID, target: UUID, aid: UUID) -> None:
            try:
                asyncio.run(
                    self.backend.revoke_role(
                        actor_user_id=actor,
                        target_user_id=target,
                        assignment_id=aid,
                        reason="Concurrent revoke race",
                        request_id="race-test",
                    )
                )
                outcome = "revoked"
            except Exception as exc:
                outcome = type(exc).__name__
            with lock:
                results.append(outcome)

        t1 = threading.Thread(target=worker, args=(self.super_a, self.super_b, self.super_b_aid))
        t2 = threading.Thread(target=worker, args=(self.super_b, self.super_a, self.super_a_aid))
        t1.start()
        t2.start()
        t1.join()
        t2.join()

        self.assertEqual(results.count("revoked"), 1)
        self.assertEqual(results.count("LastSuperAdminProtectedError"), 1)

    def test_wildcard_and_unknown_permissions_denied_by_resolver(self) -> None:
        rid = str(uuid4())
        roles_by_id = {rid: {"id": rid, "role_key": "WEIRD", "is_active": True}}
        _, perms = resolve_effective_permissions(
            assignments=[{"role_id": rid, "revoked_at": None, "expires_at": None}],
            roles_by_id=roles_by_id,
            permissions_by_role_id={rid: {"admin.access", "*", "catalogue.magic.override"}},
        )
        self.assertEqual(perms, frozenset({"admin.access"}))


if __name__ == "__main__":
    unittest.main()
