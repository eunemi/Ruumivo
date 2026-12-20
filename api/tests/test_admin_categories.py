"""Offline unit, FastAPI endpoint, hierarchy integrity, and SQL hygiene tests for PART 13.4."""

from __future__ import annotations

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

from app.api.v1.router import api_v1_router
from app.core.config import get_settings
from app.core.errors import register_exception_handlers
from app.core.security import SupabaseJwtVerifier
from app.schemas.admin import DEFAULT_ROLE_PERMISSION_MATRIX
from app.schemas.categories import (
    CategoryCreateRequest,
    CategoryLifecycleRequest,
    CategoryLifecycleResponse,
    CategoryListResponse,
    CategoryReorderRequest,
    CategoryReorderResponse,
    CategoryResponse,
    CategorySortField,
    CategoryTreeResponse,
    CategoryUpdateRequest,
    SortOrder,
    normalize_category_slug,
)
from app.services.categories import (
    _map_rpc_outcome,
    build_category_tree,
    enrich_categories,
    filter_and_paginate_categories,
)
from tests.jwt_fixtures import TEST_PUBLISHABLE_KEY, TEST_SUPABASE_URL, EphemeralEcKeypair
from tests.test_admin_rbac import _InMemoryAdminRbacBackend, _make_token

REPO_ROOT = Path(__file__).resolve().parents[2]
MIGRATION_PATH = REPO_ROOT / "supabase/migrations/20261220000200_furniture_category_management.sql"
PROPOSAL_SEED_PATH = REPO_ROOT / "supabase/seeds/furniture_category_hierarchy_proposal.sql"
SQL_TEST_PATH = REPO_ROOT / "supabase/tests/furniture_category_management_verification.sql"


class _InMemoryCategoryBackend:
    """Thread-safe test fake enforcing depth <= 3, subtree height, cycle guard, OCC & audit."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self.rows: dict[str, dict[str, Any]] = {}
        self.product_counts: dict[str, int] = {}
        self.audit_actions: list[str] = []

    def _enriched(self):
        return enrich_categories(list(self.rows.values()), self.product_counts)

    def _depth_and_subtree_check(self, cid: str | None, parent_id: str | None) -> None:
        anc_depth = 0
        curr = parent_id
        seen: set[str] = set()
        while curr:
            if curr == cid:
                _map_rpc_outcome("validation_failed", "Category hierarchy cycle detected.")
            if curr in seen:
                _map_rpc_outcome("validation_failed", "Category hierarchy cycle detected.")
            seen.add(curr)
            row = self.rows.get(curr)
            if not row:
                _map_rpc_outcome("invalid_parent", "Parent category does not exist.")
            anc_depth += 1
            curr = str(row["parent_id"]) if row.get("parent_id") else None

        desc_height = 0
        if cid:
            def _height(nid: str) -> int:
                kids = [k for k, v in self.rows.items() if str(v.get("parent_id") or "") == nid]
                return 0 if not kids else 1 + max(_height(k) for k in kids)
            desc_height = _height(cid)

        if anc_depth + 1 + desc_height > 3:
            _map_rpc_outcome("validation_failed", "Category hierarchy exceeds maximum supported depth (3).")

    async def list_categories(
        self,
        *,
        page: int,
        limit: int,
        search: str | None,
        is_active: bool | None,
        parent_id: UUID | None,
        root_only: bool,
        sort_by: CategorySortField,
        sort_order: SortOrder,
    ) -> CategoryListResponse:
        with self._lock:
            enriched, stats = self._enriched()
            return filter_and_paginate_categories(
                enriched,
                stats,
                page=page,
                limit=limit,
                search=search,
                is_active=is_active,
                parent_id=parent_id,
                root_only=root_only,
                sort_by=sort_by,
                sort_order=sort_order,
            )

    async def get_tree(self, *, search: str | None, is_active: bool | None) -> CategoryTreeResponse:
        with self._lock:
            enriched, stats = self._enriched()
            return CategoryTreeResponse(
                roots=build_category_tree(enriched, search=search, is_active=is_active),
                stats=stats,
            )

    async def get_category(self, category_id: UUID) -> CategoryResponse:
        with self._lock:
            enriched, _ = self._enriched()
            cat = enriched.get(str(category_id))
            if not cat:
                _map_rpc_outcome("not_found")
                raise AssertionError("unreachable")
            return cat

    async def create_category(
        self,
        *,
        actor_user_id: UUID,
        payload: CategoryCreateRequest,
        request_id: str | None,
    ) -> CategoryResponse:
        _ = actor_user_id, request_id
        with self._lock:
            if any(r["slug"] == payload.slug for r in self.rows.values()):
                _map_rpc_outcome("duplicate_slug")
            pid_str = str(payload.parent_id) if payload.parent_id else None
            self._depth_and_subtree_check(None, pid_str)
            cid = str(uuid4())
            now = datetime.now(UTC)
            self.rows[cid] = {
                "id": cid,
                "parent_id": pid_str,
                "name": payload.name,
                "slug": payload.slug,
                "description": payload.description,
                "image_path": None,
                "sort_order": payload.sort_order,
                "is_active": payload.is_active,
                "created_at": now,
                "updated_at": now,
            }
            self.audit_actions.append("catalogue.category.create")
            enriched, _ = self._enriched()
            return enriched[cid]

    async def update_category(
        self,
        *,
        actor_user_id: UUID,
        category_id: UUID,
        payload: CategoryUpdateRequest,
        request_id: str | None,
    ) -> CategoryResponse:
        _ = actor_user_id, request_id
        with self._lock:
            cid = str(category_id)
            row = self.rows.get(cid)
            if not row:
                _map_rpc_outcome("not_found")
                raise AssertionError("unreachable")
            if payload.expected_updated_at is not None and row["updated_at"] != payload.expected_updated_at:
                _map_rpc_outcome("conflict")
            fields = payload.model_fields_set
            if "slug" in fields and payload.slug != row["slug"]:
                if any(k != cid and v["slug"] == payload.slug for k, v in self.rows.items()):
                    _map_rpc_outcome("duplicate_slug")
                row["slug"] = payload.slug
                self.audit_actions.append("catalogue.category.slug_change")
            if "parent_id" in fields:
                new_pid = str(payload.parent_id) if payload.parent_id else None
                self._depth_and_subtree_check(cid, new_pid)
                row["parent_id"] = new_pid
                self.audit_actions.append("catalogue.category.move")
            if "name" in fields:
                row["name"] = payload.name
            if "description" in fields:
                row["description"] = payload.description
            if "sort_order" in fields:
                row["sort_order"] = payload.sort_order
            if "is_active" in fields:
                row["is_active"] = payload.is_active
            row["updated_at"] = datetime.now(UTC) + timedelta(microseconds=1)
            self.audit_actions.append("catalogue.category.update")
            enriched, _ = self._enriched()
            return enriched[cid]

    async def set_category_active(
        self,
        *,
        actor_user_id: UUID,
        category_id: UUID,
        is_active: bool,
        payload: CategoryLifecycleRequest,
        request_id: str | None,
    ) -> CategoryLifecycleResponse:
        _ = actor_user_id, request_id
        with self._lock:
            cid = str(category_id)
            row = self.rows.get(cid)
            if not row:
                _map_rpc_outcome("not_found")
                raise AssertionError("unreachable")
            if payload.expected_updated_at is not None and row["updated_at"] != payload.expected_updated_at:
                _map_rpc_outcome("conflict")
            enriched_before, _ = self._enriched()
            cat_before = enriched_before[cid]
            affected_products = cat_before.subtree_product_count
            # Count descendants strictly without altering stored child `is_active`.
            desc = 0
            stack = [cid]
            while stack:
                curr = stack.pop()
                kids = [k for k, v in self.rows.items() if str(v.get("parent_id") or "") == curr]
                desc += len(kids)
                stack.extend(kids)
            row["is_active"] = is_active
            row["updated_at"] = datetime.now(UTC) + timedelta(microseconds=1)
            self.audit_actions.append("catalogue.category.restore" if is_active else "catalogue.category.archive")
            enriched_after, _ = self._enriched()
            return CategoryLifecycleResponse(
                category=enriched_after[cid],
                affected_descendants=desc,
                affected_products=affected_products,
            )

    async def reorder_categories(
        self,
        *,
        actor_user_id: UUID,
        payload: CategoryReorderRequest,
        request_id: str | None,
    ) -> CategoryReorderResponse:
        _ = actor_user_id, request_id
        with self._lock:
            pk = str(payload.parent_id) if payload.parent_id else None
            siblings = {k for k, v in self.rows.items() if (str(v["parent_id"]) if v.get("parent_id") else None) == pk}
            submitted = [str(i) for i in payload.ordered_ids]
            if set(submitted) != siblings or len(submitted) != len(siblings):
                _map_rpc_outcome("invalid_reorder_set")
            for idx, cid in enumerate(submitted):
                self.rows[cid]["sort_order"] = idx * 10
            self.audit_actions.append("catalogue.category.reorder")
            return CategoryReorderResponse(parent_id=payload.parent_id, reordered_count=len(submitted))


class CategorySqlAndSlugTests(unittest.TestCase):
    def test_slug_normalization_and_non_latin_rejection(self) -> None:
        self.assertEqual(normalize_category_slug("Sofas and Seating"), "sofas-and-seating")
        self.assertEqual(normalize_category_slug("  TV Units & Media!  "), "tv-units-media")
        with self.assertRaises(ValueError):
            normalize_category_slug("सोफा")

    def test_sql_migration_depth_lock_effective_visibility_and_seed_rules(self) -> None:
        sql = MIGRATION_PATH.read_text(encoding="utf-8")
        seed = PROPOSAL_SEED_PATH.read_text(encoding="utf-8")
        sql_test = SQL_TEST_PATH.read_text(encoding="utf-8")
        self.assertIn("pg_advisory_xact_lock", sql)
        self.assertIn("> 3", sql)
        self.assertIn("is_furniture_category_effectively_active", sql)
        self.assertIn("ROLLBACK;", sql_test)
        blocks = re.findall(r"CREATE OR REPLACE FUNCTION[\s\S]*?AS \$\$", sql)
        self.assertGreaterEqual(len(blocks), 6)
        for blk in blocks:
            self.assertIn("SET search_path = ''", blk)
        self.assertNotIn("GRANT INSERT", sql)
        self.assertNotIn("GRANT DELETE", sql)
        self.assertNotIn("luna-fabric-sofa", seed)
        # All 11 root parents referenced in 2-level proposal seed
        for root_slug in (
            "sofas-and-seating",
            "beds-and-bedroom-furniture",
            "tables",
            "chairs",
            "storage-and-cabinets",
            "lighting",
            "rugs-and-textiles",
            "home-decor",
            "office-furniture",
            "outdoor-and-balcony-furniture",
            "kitchen-and-dining-furniture",
        ):
            self.assertIn(f"'{root_slug}'", seed)


class CategoryApiEndpointsTests(unittest.TestCase):
    def setUp(self) -> None:
        self.keypair = EphemeralEcKeypair("cat-api-kid")
        self.settings = get_settings(
            env_file=None,
            app_env="testing",
            supabase_url=TEST_SUPABASE_URL,
            supabase_publishable_key=TEST_PUBLISHABLE_KEY,
            admin_rbac_enabled=True,
            admin_require_verified_email=True,
        )
        self.rbac = _InMemoryAdminRbacBackend()
        self.cats = _InMemoryCategoryBackend()
        self.app = FastAPI()
        self.app.state.settings = self.settings
        self.app.state.admin_rbac_backend = self.rbac
        self.app.state.category_backend = self.cats
        verifier = SupabaseJwtVerifier(self.settings)
        verifier._keys_by_kid = {self.keypair.kid: self.keypair.to_jwk()}
        verifier._jwks_fetched_at = time.monotonic()
        self.app.state.jwt_verifier = verifier
        register_exception_handlers(self.app, self.settings)
        self.app.include_router(api_v1_router, prefix="/api/v1")
        self.client = TestClient(self.app)

        self.mgr = uuid4()
        self.analyst = uuid4()
        self.editor = uuid4()
        self.ordinary = uuid4()
        self.rbac.seed_assignment(user_id=self.mgr, role_key="CATALOGUE_MANAGER")
        self.rbac.seed_assignment(user_id=self.analyst, role_key="READ_ONLY_ANALYST")
        self.rbac.seed_assignment(user_id=self.editor, role_key="PRODUCT_EDITOR")

        self.hdr_mgr = {"Authorization": f"Bearer {_make_token(self.keypair, self.mgr)}"}
        self.hdr_ro = {"Authorization": f"Bearer {_make_token(self.keypair, self.analyst)}"}
        self.hdr_ed = {"Authorization": f"Bearer {_make_token(self.keypair, self.editor)}"}
        self.hdr_ord = {"Authorization": f"Bearer {_make_token(self.keypair, self.ordinary)}"}

    def test_full_lifecycle_depth_subtree_move_reorder_conflict_and_rbac(self) -> None:
        # Anonymous & ordinary rejected.
        self.assertEqual(self.client.get("/api/v1/admin/categories").status_code, 401)
        self.assertEqual(self.client.get("/api/v1/admin/categories", headers=self.hdr_ord).status_code, 403)

        # Static routes /tree and /reorder resolve cleanly (not matched as UUID).
        tree0 = self.client.get("/api/v1/admin/categories/tree", headers=self.hdr_ro)
        self.assertEqual(tree0.status_code, 200)
        self.assertEqual(tree0.headers.get("Cache-Control"), "private, no-store")

        # Read-only analyst & product editor cannot create categories.
        self.assertEqual(
            self.client.post("/api/v1/admin/categories", json={"name": "Blocked"}, headers=self.hdr_ro).status_code,
            403,
        )
        self.assertEqual(
            self.client.post("/api/v1/admin/categories", json={"name": "Blocked"}, headers=self.hdr_ed).status_code,
            403,
        )

        # Create root 1, root 2, L2 child, L3 grandchild.
        r1 = self.client.post("/api/v1/admin/categories", json={"name": "Sofas and Seating"}, headers=self.hdr_mgr)
        self.assertEqual(r1.status_code, 201)
        r1_data = r1.json()
        self.assertEqual(r1_data["slug"], "sofas-and-seating")

        r2 = self.client.post("/api/v1/admin/categories", json={"name": "Tables", "sort_order": 10}, headers=self.hdr_mgr).json()
        # Duplicate slug rejected 409.
        dup = self.client.post("/api/v1/admin/categories", json={"name": "Tables Copy", "slug": "tables"}, headers=self.hdr_mgr)
        self.assertEqual(dup.status_code, 409)

        l2 = self.client.post("/api/v1/admin/categories", json={"name": "Sectional Sofas", "parent_id": r1_data["id"]}, headers=self.hdr_mgr).json()
        l3 = self.client.post("/api/v1/admin/categories", json={"name": "L-Shaped", "parent_id": l2["id"]}, headers=self.hdr_mgr).json()
        l2b = self.client.post("/api/v1/admin/categories", json={"name": "Coffee Tables", "parent_id": r2["id"]}, headers=self.hdr_mgr).json()

        # Depth 4 rejected 400.
        l4 = self.client.post("/api/v1/admin/categories", json={"name": "Too Deep", "parent_id": l3["id"]}, headers=self.hdr_mgr)
        self.assertEqual(l4.status_code, 400)

        # Subtree move overflow (L2+L3 moved under L2b) rejected 400.
        bad_move = self.client.patch(
            f"/api/v1/admin/categories/{l2['id']}",
            json={"parent_id": l2b["id"]},
            headers=self.hdr_mgr,
        )
        self.assertEqual(bad_move.status_code, 400)

        # Circular move (R1 under L3) rejected 400.
        cycle = self.client.patch(
            f"/api/v1/admin/categories/{r1_data['id']}",
            json={"parent_id": l3["id"]},
            headers=self.hdr_mgr,
        )
        self.assertEqual(cycle.status_code, 400)

        # Rename does NOT silently alter slug.
        renamed = self.client.patch(
            f"/api/v1/admin/categories/{r1_data['id']}",
            json={"name": "Sofas & Lounging", "expected_updated_at": r1_data["updated_at"]},
            headers=self.hdr_mgr,
        )
        self.assertEqual(renamed.status_code, 200)
        self.assertEqual(renamed.json()["slug"], "sofas-and-seating")

        # Stale timestamp returns 409 conflict.
        conflict = self.client.patch(
            f"/api/v1/admin/categories/{r1_data['id']}",
            json={"name": "Stale Overwrite", "expected_updated_at": r1_data["updated_at"]},
            headers=self.hdr_mgr,
        )
        self.assertEqual(conflict.status_code, 409)

        # Invalid reorder set rejected; valid atomic sibling reorder succeeds.
        self.assertEqual(
            self.client.post(
                "/api/v1/admin/categories/reorder",
                json={"parent_id": None, "ordered_ids": [r1_data["id"]]},
                headers=self.hdr_mgr,
            ).status_code,
            400,
        )
        ro = self.client.post(
            "/api/v1/admin/categories/reorder",
            json={"parent_id": None, "ordered_ids": [r2["id"], r1_data["id"]]},
            headers=self.hdr_mgr,
        )
        self.assertEqual(ro.status_code, 200)

        # Search tree preserves ancestor context for matching subcategory.
        search_tree = self.client.get("/api/v1/admin/categories/tree?search=l-shaped", headers=self.hdr_ro).json()
        self.assertEqual(len(search_tree["roots"]), 1)
        self.assertEqual(search_tree["roots"][0]["slug"], "sofas-and-seating")

        # Attach synthetic product count to L3 and verify effective archive & restore preservation.
        self.cats.product_counts[l3["id"]] = 4
        arch = self.client.post(f"/api/v1/admin/categories/{r1_data['id']}/archive", json={}, headers=self.hdr_mgr)
        self.assertEqual(arch.status_code, 200)
        self.assertEqual(arch.json()["affected_descendants"], 2)
        self.assertEqual(arch.json()["affected_products"], 4)

        l3_after = self.client.get(f"/api/v1/admin/categories/{l3['id']}", headers=self.hdr_ro).json()
        self.assertTrue(l3_after["is_active"])
        self.assertFalse(l3_after["effectively_active"])

        # Permanent delete stays disabled fail-closed 403.
        self.assertEqual(
            self.client.delete(f"/api/v1/admin/categories/{r2['id']}", headers=self.hdr_mgr).status_code,
            403,
        )

        # Verify audit trail recorded mutations.
        self.assertIn("catalogue.category.create", self.cats.audit_actions)
        self.assertIn("catalogue.category.reorder", self.cats.audit_actions)
        self.assertIn("catalogue.category.archive", self.cats.audit_actions)
        self.assertEqual(DEFAULT_ROLE_PERMISSION_MATRIX["PRODUCT_EDITOR"].intersection({"catalogue.categories.create"}), set())


if __name__ == "__main__":
    unittest.main()
