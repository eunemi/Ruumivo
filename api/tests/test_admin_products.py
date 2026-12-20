"""Offline unit, FastAPI endpoint, RBAC, lifecycle, and SQL hygiene tests for PART 13.5."""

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
from app.schemas.products import (
    BrandOption,
    CategoryOption,
    ProductClassificationsRequest,
    ProductCreateRequest,
    ProductDetailResponse,
    ProductLifecycleRequest,
    ProductListResponse,
    ProductLookupOptionsResponse,
    ProductSortField,
    ProductStatsResponse,
    ProductSummaryResponse,
    ProductUpdateRequest,
    PublicationReadinessResponse,
    SortOrder,
    StyleOption,
    VariantCreateRequest,
    VariantResponse,
    VariantUpdateRequest,
    normalize_product_slug,
    normalize_sku,
)
from app.schemas.rooms import ROOM_TYPES
from app.services.products import (
    ProductPublicationValidator,
    _map_outcome,
    filter_and_paginate_products,
)
from tests.jwt_fixtures import TEST_PUBLISHABLE_KEY, TEST_SUPABASE_URL, EphemeralEcKeypair
from tests.test_admin_rbac import _InMemoryAdminRbacBackend, _make_token

REPO_ROOT = Path(__file__).resolve().parents[2]
MIGRATION_PATH = REPO_ROOT / "supabase/migrations/20261220000300_furniture_product_management.sql"
SQL_TEST_PATH = REPO_ROOT / "supabase/tests/furniture_product_management_verification.sql"


class _InMemoryProductBackend:
    """Thread-safe test fake mirroring PART 13.5 SQL RPC invariants & RBAC checks."""

    def __init__(self, rbac: _InMemoryAdminRbacBackend) -> None:
        self._lock = threading.Lock()
        self._rbac = rbac
        self.categories: dict[str, dict[str, Any]] = {}
        self.brands: dict[str, dict[str, Any]] = {}
        self.styles: dict[str, dict[str, Any]] = {}
        self.products: dict[str, dict[str, Any]] = {}
        self.variants: dict[str, dict[str, Any]] = {}
        self.product_styles: dict[str, set[str]] = {}
        self.product_rooms: dict[str, set[str]] = {}
        self.verified_primary_images: set[str] = set()
        self.variant_has_deps: set[str] = set()
        self.product_active_offers: dict[str, int] = {}
        self.missing_required_attrs: dict[str, int] = {}
        self.audit_actions: list[str] = []

    def _has_perm(self, user_id: UUID, perm: str) -> bool:
        now = datetime.now(UTC)
        for assignment in self._rbac.assignments.values():
            if assignment["user_id"] != user_id:
                continue
            if assignment.get("revoked_at") is not None:
                continue
            expires = assignment.get("expires_at")
            if expires is not None and expires <= now:
                continue
            role_id = assignment["role_id"]
            if perm in self._rbac.role_perms.get(role_id, set()):
                return True
        return False

    def _can_edit_product(self, user_id: UUID, product_id: str, sub_perm: str) -> bool:
        prod = self.products.get(product_id)
        if not prod:
            return False
        if not self._has_perm(user_id, sub_perm):
            return False
        status_perm = (
            "catalogue.products.update_draft"
            if prod["publication_status"] == "draft"
            else "catalogue.products.update_published"
        )
        return self._has_perm(user_id, status_perm)

    def _evaluate(self, pid: str) -> PublicationReadinessResponse:
        p = self.products[pid]
        cat = self.categories.get(p["category_id"])
        cat_active = bool(cat and cat.get("is_active", False))
        brand = self.brands.get(p["brand_id"]) if p.get("brand_id") else None
        active_vars = sum(
            1 for v in self.variants.values() if v["product_id"] == pid and v["is_active"]
        )
        return ProductPublicationValidator.evaluate(
            name=p["name"],
            slug=p["slug"],
            category_effectively_active=cat_active,
            brand_id=p.get("brand_id"),
            brand_is_active=bool(brand and brand.get("is_active", False)) if brand else False,
            short_description=p.get("short_description"),
            description=p.get("description"),
            active_variant_count=active_vars,
            missing_required_attribute_count=self.missing_required_attrs.get(pid, 0),
            has_primary_verified_image=pid in self.verified_primary_images,
            active_offer_count=self.product_active_offers.get(pid, 0),
        )

    def _to_summary(self, p: dict[str, Any]) -> ProductSummaryResponse:
        pid = p["id"]
        p_vars = [v for v in self.variants.values() if v["product_id"] == pid]
        return ProductSummaryResponse(
            id=UUID(pid),
            name=p["name"],
            slug=p["slug"],
            category_id=UUID(p["category_id"]),
            category_name=self.categories.get(p["category_id"], {}).get("name", "Unknown"),
            brand_id=UUID(p["brand_id"]) if p.get("brand_id") else None,
            brand_name=self.brands.get(p["brand_id"], {}).get("name") if p.get("brand_id") else None,
            manufacturer_model_number=p.get("manufacturer_model_number"),
            publication_status=p["publication_status"],
            variant_count=len(p_vars),
            active_variant_count=sum(1 for v in p_vars if v["is_active"]),
            primary_image_path=f"catalogue/{pid}/primary.jpg" if pid in self.verified_primary_images else None,
            primary_image_alt="Primary image" if pid in self.verified_primary_images else None,
            style_ids=[UUID(s) for s in sorted(self.product_styles.get(pid, set()))],
            room_types=sorted(self.product_rooms.get(pid, set())),
            published_at=p.get("published_at"),
            archived_at=p.get("archived_at"),
            created_at=p["created_at"],
            updated_at=p["updated_at"],
        )

    def _to_detail(self, pid: str) -> ProductDetailResponse:
        p = self.products[pid]
        summary = self._to_summary(p)
        p_vars = [VariantResponse(**v) for v in self.variants.values() if v["product_id"] == pid]
        p_vars.sort(key=lambda v: (not v.is_default, v.variant_name.lower(), str(v.id)))
        return ProductDetailResponse(
            **summary.model_dump(),
            short_description=p.get("short_description"),
            description=p.get("description"),
            variants=p_vars,
            media_count=1 if pid in self.verified_primary_images else 0,
            attribute_count=0,
            active_offer_count=self.product_active_offers.get(pid, 0),
            readiness=self._evaluate(pid),
        )

    async def get_lookup_options(self) -> ProductLookupOptionsResponse:
        with self._lock:
            return ProductLookupOptionsResponse(
                categories=[
                    CategoryOption(
                        id=UUID(cid),
                        slug=c["slug"],
                        name=c["name"],
                        parent_id=None,
                        is_active=c["is_active"],
                    )
                    for cid, c in self.categories.items()
                ],
                brands=[
                    BrandOption(id=UUID(bid), slug=b["slug"], name=b["name"])
                    for bid, b in self.brands.items()
                    if b["is_active"]
                ],
                styles=[
                    StyleOption(id=UUID(sid), slug=s["slug"], name=s["name"], category=s["category"])
                    for sid, s in self.styles.items()
                ],
                room_types=list(ROOM_TYPES),
            )

    async def list_products(
        self,
        *,
        page: int,
        limit: int,
        search: str | None,
        publication_status: str | None,
        category_id: UUID | None,
        brand_id: UUID | None,
        style_id: UUID | None,
        room_type: str | None,
        has_active_variant: bool | None,
        sort_by: ProductSortField,
        sort_order: SortOrder,
    ) -> ProductListResponse:
        with self._lock:
            summaries = [self._to_summary(p) for p in self.products.values()]
            sku_idx: dict[str, set[str]] = {}
            for v in self.variants.values():
                sku_idx.setdefault(v["product_id"], set()).add(v["sku"].lower())
            stats = ProductStatsResponse(
                total_products=len(summaries),
                draft_products=sum(1 for s in summaries if s.publication_status == "draft"),
                published_products=sum(1 for s in summaries if s.publication_status == "published"),
                archived_products=sum(1 for s in summaries if s.publication_status == "archived"),
            )
            return filter_and_paginate_products(
                summaries,
                sku_idx,
                stats,
                page=page,
                limit=limit,
                search=search,
                publication_status=publication_status,
                category_id=category_id,
                brand_id=brand_id,
                style_id=style_id,
                room_type=room_type,
                has_active_variant=has_active_variant,
                sort_by=sort_by,
                sort_order=sort_order,
            )

    async def get_product(self, product_id: UUID) -> ProductDetailResponse:
        with self._lock:
            pid = str(product_id)
            if pid not in self.products:
                _map_outcome("not_found")
            return self._to_detail(pid)

    async def get_readiness(self, product_id: UUID) -> PublicationReadinessResponse:
        with self._lock:
            pid = str(product_id)
            if pid not in self.products:
                _map_outcome("not_found")
            return self._evaluate(pid)

    async def create_product(
        self,
        *,
        actor_user_id: UUID,
        payload: ProductCreateRequest,
        request_id: str | None,
    ) -> ProductDetailResponse:
        _ = request_id
        with self._lock:
            if not self._has_perm(actor_user_id, "catalogue.products.create"):
                _map_outcome("forbidden")
            if str(payload.category_id) not in self.categories:
                _map_outcome("invalid_reference", "Category not found.")
            if payload.brand_id and str(payload.brand_id) not in self.brands:
                _map_outcome("invalid_reference", "Brand not found.")
            if any(p["slug"] == payload.slug for p in self.products.values()):
                _map_outcome("duplicate_slug")
            pid = str(uuid4())
            now = datetime.now(UTC)
            self.products[pid] = {
                "id": pid,
                "category_id": str(payload.category_id),
                "brand_id": str(payload.brand_id) if payload.brand_id else None,
                "name": payload.name,
                "slug": payload.slug,
                "short_description": payload.short_description,
                "description": payload.description,
                "manufacturer_model_number": payload.manufacturer_model_number,
                "publication_status": "draft",
                "published_at": None,
                "archived_at": None,
                "created_at": now,
                "updated_at": now,
            }
            self.audit_actions.append("catalogue.product.create")
            return self._to_detail(pid)

    async def update_product(
        self,
        *,
        actor_user_id: UUID,
        product_id: UUID,
        payload: ProductUpdateRequest,
        request_id: str | None,
    ) -> ProductDetailResponse:
        _ = request_id
        with self._lock:
            pid = str(product_id)
            p = self.products.get(pid)
            if not p:
                _map_outcome("not_found")
                raise AssertionError("unreachable")
            req_perm = (
                "catalogue.products.update_draft"
                if p["publication_status"] == "draft"
                else "catalogue.products.update_published"
            )
            if not self._has_perm(actor_user_id, req_perm):
                _map_outcome("forbidden")
            if payload.expected_updated_at is not None and p["updated_at"] != payload.expected_updated_at:
                _map_outcome("conflict")
            fs = payload.model_fields_set
            if "slug" in fs and p["publication_status"] == "published" and payload.slug != p["slug"]:
                _map_outcome("published_slug_locked")
            if "slug" in fs and payload.slug != p["slug"]:
                if any(k != pid and v["slug"] == payload.slug for k, v in self.products.items()):
                    _map_outcome("duplicate_slug")
            snapshot = dict(p)
            if "name" in fs:
                p["name"] = payload.name
            if "slug" in fs:
                p["slug"] = payload.slug
            if "category_id" in fs:
                if str(payload.category_id) not in self.categories:
                    _map_outcome("invalid_reference", "Category not found.")
                p["category_id"] = str(payload.category_id)
            if "brand_id" in fs:
                if payload.brand_id and str(payload.brand_id) not in self.brands:
                    _map_outcome("invalid_reference", "Brand not found.")
                p["brand_id"] = str(payload.brand_id) if payload.brand_id else None
            if "short_description" in fs:
                p["short_description"] = payload.short_description
            if "description" in fs:
                p["description"] = payload.description
            if "manufacturer_model_number" in fs:
                p["manufacturer_model_number"] = payload.manufacturer_model_number
            if p["publication_status"] == "published" and not self._evaluate(pid).is_ready:
                self.products[pid] = snapshot
                _map_outcome("published_integrity_violation")
            p["updated_at"] = datetime.now(UTC) + timedelta(microseconds=1)
            self.audit_actions.append("catalogue.product.update")
            return self._to_detail(pid)

    async def replace_classifications(
        self,
        *,
        actor_user_id: UUID,
        product_id: UUID,
        payload: ProductClassificationsRequest,
        request_id: str | None,
    ) -> ProductDetailResponse:
        _ = request_id
        with self._lock:
            pid = str(product_id)
            p = self.products.get(pid)
            if not p:
                _map_outcome("not_found")
                raise AssertionError("unreachable")
            req_perm = (
                "catalogue.products.update_draft"
                if p["publication_status"] == "draft"
                else "catalogue.products.update_published"
            )
            if not self._has_perm(actor_user_id, req_perm):
                _map_outcome("forbidden")
            for sid in payload.style_ids:
                if str(sid) not in self.styles:
                    _map_outcome("invalid_reference", "Style not found.")
            self.product_styles[pid] = {str(s) for s in payload.style_ids}
            self.product_rooms[pid] = set(payload.room_types)
            self.audit_actions.append("catalogue.product.classifications_update")
            return self._to_detail(pid)

    async def transition_status(
        self,
        *,
        actor_user_id: UUID,
        product_id: UUID,
        target_status: str,
        payload: ProductLifecycleRequest,
        request_id: str | None,
    ) -> ProductDetailResponse:
        _ = request_id
        with self._lock:
            pid = str(product_id)
            p = self.products.get(pid)
            if not p:
                _map_outcome("not_found")
                raise AssertionError("unreachable")
            if payload.expected_updated_at is not None and p["updated_at"] != payload.expected_updated_at:
                _map_outcome("conflict")
            if p["publication_status"] == target_status:
                return self._to_detail(pid)
            if p["publication_status"] == "archived" and target_status == "published":
                _map_outcome("invalid_transition")
            if target_status == "published":
                if not self._evaluate(pid).is_ready:
                    _map_outcome("not_ready")
                p["publication_status"] = "published"
                p["published_at"] = datetime.now(UTC)
                p["archived_at"] = None
                self.audit_actions.append("catalogue.product.publish")
            elif target_status == "draft":
                action = (
                    "catalogue.product.unpublish"
                    if p["publication_status"] == "published"
                    else "catalogue.product.restore"
                )
                p["publication_status"] = "draft"
                p["archived_at"] = None
                self.audit_actions.append(action)
            else:
                p["publication_status"] = "archived"
                p["archived_at"] = datetime.now(UTC)
                self.audit_actions.append("catalogue.product.archive")
            p["updated_at"] = datetime.now(UTC) + timedelta(microseconds=1)
            return self._to_detail(pid)

    async def list_variants(self, product_id: UUID) -> list[VariantResponse]:
        return (await self.get_product(product_id)).variants

    async def get_variant(self, product_id: UUID, variant_id: UUID) -> VariantResponse:
        with self._lock:
            v = self.variants.get(str(variant_id))
            if not v or v["product_id"] != str(product_id):
                _map_outcome("not_found")
                raise AssertionError("unreachable")
            return VariantResponse(**v)

    async def create_variant(
        self,
        *,
        actor_user_id: UUID,
        product_id: UUID,
        payload: VariantCreateRequest,
        request_id: str | None,
    ) -> VariantResponse:
        _ = request_id
        with self._lock:
            pid = str(product_id)
            if not self._can_edit_product(actor_user_id, pid, "catalogue.variants.manage"):
                _map_outcome("forbidden")
            if any(v["sku"] == payload.sku for v in self.variants.values()):
                _map_outcome("duplicate_sku")
            if payload.is_default and payload.is_active:
                for v in self.variants.values():
                    if v["product_id"] == pid:
                        v["is_default"] = False
            vid = str(uuid4())
            now = datetime.now(UTC)
            row = {
                "id": vid,
                "product_id": pid,
                "sku": payload.sku,
                "variant_name": payload.variant_name,
                "is_default": payload.is_default,
                "manufacturer_variant_identifier": payload.manufacturer_variant_identifier,
                "color_name": payload.color_name,
                "color_hex": payload.color_hex,
                "width_mm": payload.width_mm,
                "depth_mm": payload.depth_mm,
                "height_mm": payload.height_mm,
                "weight_grams": payload.weight_grams,
                "is_active": payload.is_active,
                "created_at": now,
                "updated_at": now,
            }
            self.variants[vid] = row
            self.audit_actions.append("catalogue.variant.create")
            return VariantResponse(**row)

    async def update_variant(
        self,
        *,
        actor_user_id: UUID,
        product_id: UUID,
        variant_id: UUID,
        payload: VariantUpdateRequest,
        request_id: str | None,
    ) -> VariantResponse:
        _ = request_id
        with self._lock:
            pid = str(product_id)
            vid = str(variant_id)
            if not self._can_edit_product(actor_user_id, pid, "catalogue.variants.manage"):
                _map_outcome("forbidden")
            v = self.variants.get(vid)
            if not v or v["product_id"] != pid:
                _map_outcome("not_found")
                raise AssertionError("unreachable")
            if payload.expected_updated_at is not None and v["updated_at"] != payload.expected_updated_at:
                _map_outcome("conflict")
            fs = payload.model_fields_set
            if "sku" in fs and payload.sku != v["sku"]:
                if any(k != vid and x["sku"] == payload.sku for k, x in self.variants.items()):
                    _map_outcome("duplicate_sku")
            if (
                "is_active" in fs
                and payload.is_active is False
                and v["is_active"]
                and self.products[pid]["publication_status"] == "published"
            ):
                remaining = sum(
                    1
                    for k, x in self.variants.items()
                    if x["product_id"] == pid and x["is_active"] and k != vid
                )
                if remaining < 1:
                    _map_outcome("published_integrity_violation")
            if "is_default" in fs and payload.is_default is True:
                for k, x in self.variants.items():
                    if x["product_id"] == pid and k != vid:
                        x["is_default"] = False
            for field in (
                "sku",
                "variant_name",
                "is_default",
                "manufacturer_variant_identifier",
                "color_name",
                "color_hex",
                "width_mm",
                "depth_mm",
                "height_mm",
                "weight_grams",
                "is_active",
            ):
                if field in fs:
                    v[field] = getattr(payload, field)
            v["updated_at"] = datetime.now(UTC) + timedelta(microseconds=1)
            self.audit_actions.append("catalogue.variant.update")
            return VariantResponse(**v)

    async def delete_variant(
        self,
        *,
        actor_user_id: UUID,
        product_id: UUID,
        variant_id: UUID,
        request_id: str | None,
    ) -> None:
        _ = request_id
        with self._lock:
            pid = str(product_id)
            vid = str(variant_id)
            if not self._can_edit_product(actor_user_id, pid, "catalogue.variants.manage"):
                _map_outcome("forbidden")
            v = self.variants.get(vid)
            if not v or v["product_id"] != pid:
                _map_outcome("not_found")
                raise AssertionError("unreachable")
            if vid in self.variant_has_deps:
                _map_outcome("has_dependencies")
            if self.products[pid]["publication_status"] == "published" and v["is_active"]:
                remaining = sum(
                    1
                    for k, x in self.variants.items()
                    if x["product_id"] == pid and x["is_active"] and k != vid
                )
                if remaining < 1:
                    _map_outcome("published_integrity_violation")
            del self.variants[vid]
            self.audit_actions.append("catalogue.variant.delete")


class ProductSqlAndNormalizationTests(unittest.TestCase):
    def test_slug_and_sku_normalization(self) -> None:
        self.assertEqual(normalize_product_slug("Nordic Comfort Sofa!"), "nordic-comfort-sofa")
        with self.assertRaises(ValueError):
            normalize_product_slug("सोफा")
        self.assertEqual(normalize_sku("  rmv-sofa_01/a "), "RMV-SOFA_01/A")
        with self.assertRaises(ValueError):
            normalize_sku("x")

    def test_sql_migration_security_and_transactional_test_hygiene(self) -> None:
        sql = MIGRATION_PATH.read_text(encoding="utf-8")
        sql_test = SQL_TEST_PATH.read_text(encoding="utf-8")
        self.assertIn("idx_furniture_products_model_number", sql)
        self.assertIn("pub-policy-v1.0.0", sql)
        self.assertIn("admin_can_edit_furniture_product", sql)
        self.assertIn("ROLLBACK;", sql_test)
        blocks = re.findall(r"CREATE OR REPLACE FUNCTION[\s\S]*?AS \$\$", sql)
        self.assertGreaterEqual(len(blocks), 8)
        for blk in blocks:
            self.assertIn("SET search_path = ''", blk)
        self.assertNotIn("GRANT INSERT", sql)
        self.assertNotIn("GRANT DELETE", sql)
        self.assertIn("REVOKE ALL ON FUNCTION public.admin_transition_furniture_product_status", sql)
        self.assertIn("GRANT EXECUTE ON FUNCTION public.admin_transition_furniture_product_status", sql)


class ProductApiEndpointsTests(unittest.TestCase):
    def setUp(self) -> None:
        self.keypair = EphemeralEcKeypair("prod-api-kid")
        self.settings = get_settings(
            env_file=None,
            app_env="testing",
            supabase_url=TEST_SUPABASE_URL,
            supabase_publishable_key=TEST_PUBLISHABLE_KEY,
            admin_rbac_enabled=True,
            admin_require_verified_email=True,
        )
        self.rbac = _InMemoryAdminRbacBackend()
        self.backend = _InMemoryProductBackend(self.rbac)
        self.cat_id = str(uuid4())
        self.brand_id = str(uuid4())
        self.style_id = str(uuid4())
        self.backend.categories[self.cat_id] = {"name": "Sofas", "slug": "sofas", "is_active": True}
        self.backend.brands[self.brand_id] = {"name": "Sample Maker", "slug": "sample-maker", "is_active": True}
        self.backend.styles[self.style_id] = {"name": "Japandi", "slug": "japandi", "category": "contemporary"}

        self.app = FastAPI()
        self.app.state.settings = self.settings
        self.app.state.admin_rbac_backend = self.rbac
        self.app.state.product_backend = self.backend
        verifier = SupabaseJwtVerifier(self.settings)
        verifier._keys_by_kid = {self.keypair.kid: self.keypair.to_jwk()}
        verifier._jwks_fetched_at = time.monotonic()
        self.app.state.jwt_verifier = verifier
        register_exception_handlers(self.app, self.settings)
        self.app.include_router(api_v1_router, prefix="/api/v1")
        self.client = TestClient(self.app)

        self.mgr = uuid4()
        self.editor = uuid4()
        self.ro = uuid4()
        self.ord = uuid4()
        self.rbac.seed_assignment(user_id=self.mgr, role_key="CATALOGUE_MANAGER")
        self.rbac.seed_assignment(user_id=self.editor, role_key="PRODUCT_EDITOR")
        self.rbac.seed_assignment(user_id=self.ro, role_key="READ_ONLY_ANALYST")

        self.hdr_mgr = {"Authorization": f"Bearer {_make_token(self.keypair, self.mgr)}"}
        self.hdr_ed = {"Authorization": f"Bearer {_make_token(self.keypair, self.editor)}"}
        self.hdr_ro = {"Authorization": f"Bearer {_make_token(self.keypair, self.ro)}"}
        self.hdr_ord = {"Authorization": f"Bearer {_make_token(self.keypair, self.ord)}"}

    def test_product_variant_lifecycle_rbac_and_filters(self) -> None:
        # Anonymous & ordinary user denied.
        self.assertEqual(self.client.get("/api/v1/admin/products").status_code, 401)
        self.assertEqual(self.client.get("/api/v1/admin/products", headers=self.hdr_ord).status_code, 403)

        # Static `/options` route resolves before `/{product_id}` UUID matcher.
        opts = self.client.get("/api/v1/admin/products/options", headers=self.hdr_ro)
        self.assertEqual(opts.status_code, 200)
        self.assertEqual(opts.headers.get("Cache-Control"), "private, no-store")
        self.assertEqual(len(opts.json()["categories"]), 1)

        # Read-only analyst cannot create.
        self.assertEqual(
            self.client.post(
                "/api/v1/admin/products",
                json={"name": "Blocked Chair", "category_id": self.cat_id},
                headers=self.hdr_ro,
            ).status_code,
            403,
        )

        # Create draft product; auto-derives slug.
        created = self.client.post(
            "/api/v1/admin/products",
            json={
                "name": "Test Modular Sofa",
                "category_id": self.cat_id,
                "brand_id": self.brand_id,
                "short_description": "Three-seater modular sofa.",
                "description": "Long synthetic test description for product lifecycle verification.",
                "manufacturer_model_number": "MDL-2026-A",
            },
            headers=self.hdr_ed,
        )
        self.assertEqual(created.status_code, 201)
        prod = created.json()
        pid = prod["id"]
        self.assertEqual(prod["slug"], "test-modular-sofa")
        self.assertEqual(prod["publication_status"], "draft")

        # Duplicate slug rejected 409.
        dup = self.client.post(
            "/api/v1/admin/products",
            json={"name": "Another", "slug": "test-modular-sofa", "category_id": self.cat_id},
            headers=self.hdr_mgr,
        )
        self.assertEqual(dup.status_code, 409)

        # Zero dimension rejected 422; valid variant with NULL optional dimensions accepted 201.
        bad_dim = self.client.post(
            f"/api/v1/admin/products/{pid}/variants",
            json={"sku": "TST-001", "variant_name": "Default", "width_mm": 0},
            headers=self.hdr_ed,
        )
        self.assertEqual(bad_dim.status_code, 422)

        v1_res = self.client.post(
            f"/api/v1/admin/products/{pid}/variants",
            json={
                "sku": "tst-001",
                "variant_name": "Oatmeal Linen",
                "is_default": True,
                "color_hex": "#e8e2d8",
                "width_mm": 2200,
            },
            headers=self.hdr_ed,
        )
        self.assertEqual(v1_res.status_code, 201)
        v1 = v1_res.json()
        self.assertEqual(v1["sku"], "TST-001")
        self.assertEqual(v1["color_hex"], "#E8E2D8")
        self.assertIsNone(v1["depth_mm"])

        # Duplicate SKU rejected 409; mismatched product/variant returns 404.
        dup_sku = self.client.post(
            f"/api/v1/admin/products/{pid}/variants",
            json={"sku": "TST-001", "variant_name": "Dup"},
            headers=self.hdr_mgr,
        )
        self.assertEqual(dup_sku.status_code, 409)
        self.assertEqual(
            self.client.get(f"/api/v1/admin/products/{uuid4()}/variants/{v1['id']}", headers=self.hdr_ro).status_code,
            404,
        )

        # Classifications replace cleanly.
        cls_res = self.client.put(
            f"/api/v1/admin/products/{pid}/classifications",
            json={"style_ids": [self.style_id, self.style_id], "room_types": ["living_room", "living_room"]},
            headers=self.hdr_ed,
        )
        self.assertEqual(cls_res.status_code, 200)
        self.assertEqual(cls_res.json()["style_ids"], [self.style_id])
        self.assertEqual(cls_res.json()["room_types"], ["living_room"])

        # Search by SKU, model number, room_type, and style_id without duplicate rows.
        by_sku = self.client.get("/api/v1/admin/products?search=TST-001", headers=self.hdr_ro).json()
        self.assertEqual(by_sku["total"], 1)
        by_model = self.client.get("/api/v1/admin/products?search=MDL-2026-A", headers=self.hdr_ro).json()
        self.assertEqual(by_model["total"], 1)
        by_cls = self.client.get(
            f"/api/v1/admin/products?style_id={self.style_id}&room_type=living_room&has_active_variant=true",
            headers=self.hdr_ro,
        ).json()
        self.assertEqual(by_cls["total"], 1)

        # Publication readiness honestly blocks without a verified primary image (PART 13.6).
        readiness = self.client.get(f"/api/v1/admin/products/{pid}/publication-readiness", headers=self.hdr_ro).json()
        self.assertFalse(readiness["is_ready"])
        self.assertTrue(any(i["code"] == "missing_primary_verified_image" for i in readiness["blocking_issues"]))
        self.assertTrue(any(w["code"] == "no_active_offers" for w in readiness["warnings"]))
        self.assertEqual(
            self.client.post(f"/api/v1/admin/products/{pid}/publish", json={}, headers=self.hdr_mgr).status_code,
            409,
        )

        # Mark verified primary image and publish via CATALOGUE_MANAGER; PRODUCT_EDITOR cannot publish.
        self.backend.verified_primary_images.add(pid)
        self.assertEqual(
            self.client.post(f"/api/v1/admin/products/{pid}/publish", json={}, headers=self.hdr_ed).status_code,
            403,
        )
        pub_res = self.client.post(f"/api/v1/admin/products/{pid}/publish", json={}, headers=self.hdr_mgr)
        self.assertEqual(pub_res.status_code, 200)
        pub = pub_res.json()
        self.assertEqual(pub["publication_status"], "published")

        # PRODUCT_EDITOR is blocked from indirect edits to published product (product, classifications, variants).
        self.assertEqual(
            self.client.patch(f"/api/v1/admin/products/{pid}", json={"name": "Hack"}, headers=self.hdr_ed).status_code,
            403,
        )
        self.assertEqual(
            self.client.put(
                f"/api/v1/admin/products/{pid}/classifications",
                json={"style_ids": [], "room_types": []},
                headers=self.hdr_ed,
            ).status_code,
            403,
        )
        self.assertEqual(
            self.client.post(
                f"/api/v1/admin/products/{pid}/variants",
                json={"sku": "TST-002", "variant_name": "Blocked"},
                headers=self.hdr_ed,
            ).status_code,
            403,
        )
        self.assertEqual(
            self.client.patch(
                f"/api/v1/admin/products/{pid}/variants/{v1['id']}",
                json={"variant_name": "Blocked"},
                headers=self.hdr_ed,
            ).status_code,
            403,
        )
        self.assertEqual(
            self.client.delete(
                f"/api/v1/admin/products/{pid}/variants/{v1['id']}",
                headers=self.hdr_ed,
            ).status_code,
            403,
        )

        # Published slug is locked; deactivating/deleting final active variant blocked 409.
        self.assertEqual(
            self.client.patch(
                f"/api/v1/admin/products/{pid}",
                json={"slug": "new-slug"},
                headers=self.hdr_mgr,
            ).status_code,
            409,
        )
        self.assertEqual(
            self.client.patch(
                f"/api/v1/admin/products/{pid}/variants/{v1['id']}",
                json={"is_active": False},
                headers=self.hdr_mgr,
            ).status_code,
            409,
        )
        self.assertEqual(
            self.client.delete(
                f"/api/v1/admin/products/{pid}/variants/{v1['id']}",
                headers=self.hdr_mgr,
            ).status_code,
            409,
        )

        # OCC conflict check on product update.
        updated_ok = self.client.patch(
            f"/api/v1/admin/products/{pid}",
            json={"name": "Test Modular Sofa V2", "expected_updated_at": pub["updated_at"]},
            headers=self.hdr_mgr,
        )
        self.assertEqual(updated_ok.status_code, 200)
        stale = self.client.patch(
            f"/api/v1/admin/products/{pid}",
            json={"name": "Stale Overwrite", "expected_updated_at": pub["updated_at"]},
            headers=self.hdr_mgr,
        )
        self.assertEqual(stale.status_code, 409)

        # Archive -> direct publish rejected 409 -> restore goes to draft.
        arch = self.client.post(f"/api/v1/admin/products/{pid}/archive", json={}, headers=self.hdr_mgr)
        self.assertEqual(arch.status_code, 200)
        self.assertEqual(arch.json()["publication_status"], "archived")
        self.assertEqual(
            self.client.post(f"/api/v1/admin/products/{pid}/publish", json={}, headers=self.hdr_mgr).status_code,
            409,
        )
        restored = self.client.post(f"/api/v1/admin/products/{pid}/restore", json={}, headers=self.hdr_mgr)
        self.assertEqual(restored.status_code, 200)
        self.assertEqual(restored.json()["publication_status"], "draft")

        # Variant dependency blocks delete 409; removing dep allows delete 204.
        self.backend.variant_has_deps.add(v1["id"])
        self.assertEqual(
            self.client.delete(f"/api/v1/admin/products/{pid}/variants/{v1['id']}", headers=self.hdr_mgr).status_code,
            409,
        )
        self.backend.variant_has_deps.discard(v1["id"])
        self.assertEqual(
            self.client.delete(f"/api/v1/admin/products/{pid}/variants/{v1['id']}", headers=self.hdr_mgr).status_code,
            204,
        )

        # Permanent product DELETE always disabled fail-closed 403.
        del_res = self.client.delete(f"/api/v1/admin/products/{pid}", headers=self.hdr_mgr)
        self.assertEqual(del_res.status_code, 403)
        self.assertEqual(del_res.json()["error"]["code"], "PRODUCT_DELETE_DISABLED")

        # Audit trail recorded all major mutations.
        for action in (
            "catalogue.product.create",
            "catalogue.variant.create",
            "catalogue.product.classifications_update",
            "catalogue.product.publish",
            "catalogue.product.update",
            "catalogue.product.archive",
            "catalogue.product.restore",
            "catalogue.variant.delete",
        ):
            self.assertIn(action, self.backend.audit_actions)


if __name__ == "__main__":
    unittest.main()
