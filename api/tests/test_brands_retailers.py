"""Offline unit, RetailerUrlValidator, API/RBAC, logo, and SQL hygiene tests for PART 13.8."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
import io
import math
from pathlib import Path
import re
import threading
import time
from typing import Any
import unittest
from uuid import UUID, uuid4

from fastapi import FastAPI
from fastapi.testclient import TestClient
from PIL import Image

from app.api.v1.router import api_v1_router
from app.core.config import get_settings
from app.core.errors import ImageTooLargeError, UnsupportedImageFormatError, register_exception_handlers
from app.core.security import SupabaseJwtVerifier
from app.schemas.brands_retailers import (
    LOGO_MAX_BYTES,
    BrandCreateRequest,
    BrandListResponse,
    BrandResponse,
    BrandUpdateRequest,
    RetailerCreateRequest,
    RetailerDomainCreateRequest,
    RetailerDomainResponse,
    RetailerListResponse,
    RetailerResponse,
    RetailerUpdateRequest,
)
from app.services.brands_retailers import _map_outcome, process_logo_bytes
from app.services.retailer_urls import (
    ApprovedRetailerDomain,
    RetailerUrlValidator,
    normalize_retailer_hostname,
)
from tests.jwt_fixtures import TEST_PUBLISHABLE_KEY, TEST_SUPABASE_URL, EphemeralEcKeypair
from tests.test_admin_rbac import _InMemoryAdminRbacBackend, _make_token

REPO_ROOT = Path(__file__).resolve().parents[2]
MIGRATION_PATH = REPO_ROOT / "supabase/migrations/20261220000600_furniture_brand_retailer_management.sql"
SQL_TEST_PATH = REPO_ROOT / "supabase/tests/furniture_brand_retailer_verification.sql"


class _InMemoryBrandRetailerBackend:
    def __init__(self, rbac: _InMemoryAdminRbacBackend) -> None:
        self._lock = threading.Lock()
        self._rbac = rbac
        self.brands: dict[str, dict[str, Any]] = {}
        self.retailers: dict[str, dict[str, Any]] = {}
        self.domains: dict[str, dict[str, Any]] = {}
        self.published_brand_ids: set[str] = set()
        self.audit_actions: list[str] = []

    def _has_perm(self, user_id: UUID, perm: str) -> bool:
        now = datetime.now(UTC)
        for a in self._rbac.assignments.values():
            if a["user_id"] != user_id or a.get("revoked_at") is not None:
                continue
            exp = a.get("expires_at")
            if exp is not None and exp <= now:
                continue
            if perm in self._rbac.role_perms.get(a["role_id"], set()):
                return True
        return False

    async def list_brands(self, *, page: int, limit: int, search: str | None, is_active: bool | None) -> BrandListResponse:
        _ = search, is_active
        with self._lock:
            items = [BrandResponse(**b) for b in self.brands.values()]
            return BrandListResponse(items=items, total=len(items), page=page, limit=limit, total_pages=math.ceil(len(items) / limit) if items else 0)

    async def get_brand(self, brand_id: UUID) -> BrandResponse:
        with self._lock:
            b = self.brands.get(str(brand_id))
            if not b:
                _map_outcome("not_found")
                raise AssertionError("unreachable")
            return BrandResponse(**b)

    async def create_brand(self, *, actor_user_id: UUID, payload: BrandCreateRequest, request_id: str | None) -> BrandResponse:
        _ = request_id
        with self._lock:
            if not self._has_perm(actor_user_id, "catalogue.brands.manage"):
                _map_outcome("forbidden")
            if any(b["slug"] == payload.slug for b in self.brands.values()):
                _map_outcome("duplicate_slug")
            bid = str(uuid4())
            now = datetime.now(UTC)
            row = {**payload.model_dump(), "id": bid, "verification_status": "unverified", "is_active": True, "product_count": 0, "created_at": now, "updated_at": now}
            self.brands[bid] = row
            self.audit_actions.append("catalogue.brand.create")
            return BrandResponse(**row)

    async def update_brand(self, *, actor_user_id: UUID, brand_id: UUID, payload: BrandUpdateRequest, request_id: str | None) -> BrandResponse:
        _ = request_id
        with self._lock:
            if not self._has_perm(actor_user_id, "catalogue.brands.manage"):
                _map_outcome("forbidden")
            b = self.brands.get(str(brand_id))
            if not b:
                _map_outcome("not_found")
                raise AssertionError("unreachable")
            if payload.name:
                b["name"] = payload.name
            b["updated_at"] = datetime.now(UTC) + timedelta(microseconds=1)
            self.audit_actions.append("catalogue.brand.update")
            return BrandResponse(**b)

    async def set_brand_active(self, *, actor_user_id: UUID, brand_id: UUID, is_active: bool, expected_updated_at: str | None, request_id: str | None) -> BrandResponse:
        _ = expected_updated_at, request_id
        with self._lock:
            if not self._has_perm(actor_user_id, "catalogue.brands.manage"):
                _map_outcome("forbidden")
            bid = str(brand_id)
            b = self.brands.get(bid)
            if not b:
                _map_outcome("not_found")
                raise AssertionError("unreachable")
            if not is_active and bid in self.published_brand_ids:
                _map_outcome("published_integrity_violation")
            b["is_active"] = is_active
            self.audit_actions.append("catalogue.brand.restore" if is_active else "catalogue.brand.archive")
            return BrandResponse(**b)

    async def list_brand_products(self, brand_id: UUID) -> list[dict[str, Any]]:
        _ = brand_id
        return []

    async def list_retailers(self, *, page: int, limit: int, search: str | None, is_active: bool | None) -> RetailerListResponse:
        _ = search, is_active
        with self._lock:
            items = [RetailerResponse(**r) for r in self.retailers.values()]
            return RetailerListResponse(items=items, total=len(items), page=page, limit=limit, total_pages=math.ceil(len(items) / limit) if items else 0)

    async def get_retailer(self, retailer_id: UUID) -> RetailerResponse:
        with self._lock:
            r = self.retailers.get(str(retailer_id))
            if not r:
                _map_outcome("not_found")
                raise AssertionError("unreachable")
            return RetailerResponse(**r)

    async def create_retailer(self, *, actor_user_id: UUID, payload: RetailerCreateRequest, request_id: str | None) -> RetailerResponse:
        _ = request_id
        with self._lock:
            if not self._has_perm(actor_user_id, "catalogue.retailers.manage"):
                _map_outcome("forbidden")
            if any(r["slug"] == payload.slug for r in self.retailers.values()):
                _map_outcome("duplicate_slug")
            rid = str(uuid4())
            now = datetime.now(UTC)
            row = {**payload.model_dump(), "id": rid, "verification_status": "unverified", "is_active": True, "approved_domain_count": 0, "offer_count": 0, "eligible_offer_count": 0, "created_at": now, "updated_at": now}
            self.retailers[rid] = row
            self.audit_actions.append("catalogue.retailer.create")
            return RetailerResponse(**row)

    async def update_retailer(self, *, actor_user_id: UUID, retailer_id: UUID, payload: RetailerUpdateRequest, request_id: str | None) -> RetailerResponse:
        _ = request_id
        with self._lock:
            if not self._has_perm(actor_user_id, "catalogue.retailers.manage"):
                _map_outcome("forbidden")
            r = self.retailers.get(str(retailer_id))
            if not r:
                _map_outcome("not_found")
                raise AssertionError("unreachable")
            if payload.name:
                r["name"] = payload.name
            r["updated_at"] = datetime.now(UTC) + timedelta(microseconds=1)
            return RetailerResponse(**r)

    async def set_retailer_active(self, *, actor_user_id: UUID, retailer_id: UUID, is_active: bool, expected_updated_at: str | None, request_id: str | None) -> RetailerResponse:
        _ = expected_updated_at, request_id
        with self._lock:
            if not self._has_perm(actor_user_id, "catalogue.retailers.manage"):
                _map_outcome("forbidden")
            r = self.retailers.get(str(retailer_id))
            if not r:
                _map_outcome("not_found")
                raise AssertionError("unreachable")
            r["is_active"] = is_active
            self.audit_actions.append("catalogue.retailer.restore" if is_active else "catalogue.retailer.archive")
            return RetailerResponse(**r)

    async def list_retailer_offers(self, retailer_id: UUID) -> list[dict[str, Any]]:
        _ = retailer_id
        return []

    async def list_retailer_domains(self, retailer_id: UUID) -> list[RetailerDomainResponse]:
        with self._lock:
            return [RetailerDomainResponse(**d) for d in self.domains.values() if d["retailer_id"] == str(retailer_id)]

    async def add_retailer_domain(self, *, actor_user_id: UUID, retailer_id: UUID, payload: RetailerDomainCreateRequest, request_id: str | None) -> RetailerDomainResponse:
        _ = request_id
        with self._lock:
            if not self._has_perm(actor_user_id, "catalogue.retailers.manage"):
                _map_outcome("forbidden")
            if str(retailer_id) not in self.retailers:
                _map_outcome("not_found")
            if any(d["retailer_id"] == str(retailer_id) and d["hostname"] == payload.hostname for d in self.domains.values()):
                _map_outcome("duplicate_domain")
            did = str(uuid4())
            now = datetime.now(UTC)
            row = {"id": did, "retailer_id": str(retailer_id), "hostname": payload.hostname, "allow_subdomains": payload.allow_subdomains, "verification_status": "pending_review", "verification_reference": payload.verification_reference, "verified_at": None, "is_active": False, "created_at": now, "updated_at": now}
            self.domains[did] = row
            self.audit_actions.append("catalogue.retailer.domain_add")
            return RetailerDomainResponse(**row)

    async def revoke_retailer_domain(self, *, actor_user_id: UUID, retailer_id: UUID, domain_id: UUID, request_id: str | None) -> RetailerDomainResponse:
        _ = request_id
        with self._lock:
            if not self._has_perm(actor_user_id, "catalogue.retailers.manage"):
                _map_outcome("forbidden")
            d = self.domains.get(str(domain_id))
            if not d or d["retailer_id"] != str(retailer_id):
                _map_outcome("not_found")
                raise AssertionError("unreachable")
            d["verification_status"] = "revoked"
            d["is_active"] = False
            self.audit_actions.append("catalogue.retailer.domain_revoke")
            return RetailerDomainResponse(**d)

    async def upload_logo(self, *, entity_type: str, entity_id: UUID, actor_user_id: UUID, raw_bytes: bytes, alt_text: str, request_id: str | None) -> dict[str, Any]:
        _ = entity_id, actor_user_id, alt_text, request_id
        data, w, h, _ = await process_logo_bytes(raw_bytes)
        self.audit_actions.append(f"catalogue.{entity_type}.logo_update")
        return {"width": w, "height": h, "size_bytes": len(data)}

    async def clear_logo(self, *, entity_type: str, entity_id: UUID, actor_user_id: UUID, request_id: str | None) -> None:
        _ = entity_type, entity_id, actor_user_id, request_id


class UrlValidatorAndSqlTests(unittest.TestCase):
    def test_hostname_normalization_idna_and_rejections(self) -> None:
        self.assertEqual(normalize_retailer_hostname("Shop.Example.COM."), "shop.example.com")
        self.assertTrue(normalize_retailer_hostname("münchen.example.com").startswith("xn--"))
        for bad in ("*.example.com", "co.in", "com", "127.0.0.1", "localhost", "a.local", "https://shop.example.com", "user@shop.example.com"):
            with self.assertRaises(ValueError, msg=bad):
                normalize_retailer_hostname(bad)

    def test_retailer_url_validator_exact_subdomain_lookalike_and_credentials(self) -> None:
        exact_dom = ApprovedRetailerDomain(hostname="shop.example.com", allow_subdomains=False, verification_status="verified", is_active=True)
        sub_dom = ApprovedRetailerDomain(hostname="example.com", allow_subdomains=True, verification_status="verified", is_active=True)

        self.assertEqual(
            RetailerUrlValidator.validate_url("https://shop.example.com/item/1", retailer_is_active=True, domains=[exact_dom]),
            "https://shop.example.com/item/1",
        )
        # Subdomain rejected on exact match; allowed only when allow_subdomains=True.
        with self.assertRaises(ValueError):
            RetailerUrlValidator.validate_url("https://sub.shop.example.com/item/1", retailer_is_active=True, domains=[exact_dom])
        self.assertEqual(
            RetailerUrlValidator.validate_url("https://in.example.com/item/1", retailer_is_active=True, domains=[sub_dom]),
            "https://in.example.com/item/1",
        )
        # Lookalike, inactive retailer, http, credentials, port, IP rejected.
        for bad_url in (
            "https://evil-shop.example.com/item",
            "https://shop.example.com.evil.com/item",
            "http://shop.example.com/item",
            "https://user:pass@shop.example.com/item",
            "https://shop.example.com:8443/item",
            "https://192.168.1.1/item",
        ):
            with self.assertRaises(ValueError, msg=bad_url):
                RetailerUrlValidator.validate_url(bad_url, retailer_is_active=True, domains=[exact_dom])
        with self.assertRaises(ValueError):
            RetailerUrlValidator.validate_url("https://shop.example.com/item/1", retailer_is_active=False, domains=[exact_dom])

    def test_sql_migration_hygiene(self) -> None:
        sql = MIGRATION_PATH.read_text(encoding="utf-8")
        sql_test = SQL_TEST_PATH.read_text(encoding="utf-8")
        self.assertIn("furniture_retailer_domains", sql)
        self.assertIn("retailer_domain_active_requires_verified", sql)
        self.assertIn("ROLLBACK;", sql_test)
        blocks = re.findall(r"CREATE OR REPLACE FUNCTION[\s\S]*?AS \$\$", sql)
        self.assertGreaterEqual(len(blocks), 8)
        for blk in blocks:
            self.assertIn("SET search_path = ''", blk)


class BrandRetailerApiTests(unittest.IsolatedAsyncioTestCase):
    async def test_logo_processing_limits_and_svg_rejection(self) -> None:
        buf = io.BytesIO()
        Image.new("RGBA", (1500, 750), (10, 20, 30, 128)).save(buf, format="PNG")
        data, w, h, sha = await process_logo_bytes(buf.getvalue())
        self.assertEqual((w, h), (1024, 512))
        self.assertEqual(len(sha), 64)
        self.assertGreater(len(data), 0)
        with self.assertRaises(UnsupportedImageFormatError):
            await process_logo_bytes(b"<svg></svg>")
        with self.assertRaises(ImageTooLargeError):
            await process_logo_bytes(b"x" * (LOGO_MAX_BYTES + 1))


class BrandRetailerEndpointsTests(unittest.TestCase):
    def setUp(self) -> None:
        self.keypair = EphemeralEcKeypair("br-api-kid")
        self.settings = get_settings(
            env_file=None,
            app_env="testing",
            supabase_url=TEST_SUPABASE_URL,
            supabase_publishable_key=TEST_PUBLISHABLE_KEY,
            admin_rbac_enabled=True,
            admin_require_verified_email=True,
        )
        self.rbac = _InMemoryAdminRbacBackend()
        self.backend = _InMemoryBrandRetailerBackend(self.rbac)
        self.app = FastAPI()
        self.app.state.settings = self.settings
        self.app.state.admin_rbac_backend = self.rbac
        self.app.state.brand_retailer_backend = self.backend
        verifier = SupabaseJwtVerifier(self.settings)
        verifier._keys_by_kid = {self.keypair.kid: self.keypair.to_jwk()}
        verifier._jwks_fetched_at = time.monotonic()
        self.app.state.jwt_verifier = verifier
        register_exception_handlers(self.app, self.settings)
        self.app.include_router(api_v1_router, prefix="/api/v1")
        self.client = TestClient(self.app)

        self.mgr = uuid4()
        self.ed = uuid4()
        self.rbac.seed_assignment(user_id=self.mgr, role_key="CATALOGUE_MANAGER")
        self.rbac.seed_assignment(user_id=self.ed, role_key="PRODUCT_EDITOR")
        self.hdr_mgr = {"Authorization": f"Bearer {_make_token(self.keypair, self.mgr)}"}
        self.hdr_ed = {"Authorization": f"Bearer {_make_token(self.keypair, self.ed)}"}

    def test_brand_retailer_domain_lifecycle_and_fail_closed_gates(self) -> None:
        # PRODUCT_EDITOR denied creating brands/retailers.
        self.assertEqual(self.client.post("/api/v1/admin/brands", json={"name": "Nope"}, headers=self.hdr_ed).status_code, 403)
        self.assertEqual(self.client.post("/api/v1/admin/retailers", json={"name": "Nope"}, headers=self.hdr_ed).status_code, 403)

        # Create brand, duplicate slug rejected, permanent DELETE disabled, archive blocked on published ref.
        b = self.client.post("/api/v1/admin/brands", json={"name": "Synthetic Studio", "country_code": "in"}, headers=self.hdr_mgr)
        self.assertEqual(b.status_code, 201)
        bid = b.json()["id"]
        self.assertEqual(b.json()["country_code"], "IN")
        self.assertEqual(self.client.post("/api/v1/admin/brands", json={"name": "Dup", "slug": "synthetic-studio"}, headers=self.hdr_mgr).status_code, 409)
        self.assertEqual(self.client.delete(f"/api/v1/admin/brands/{bid}", headers=self.hdr_mgr).status_code, 403)
        self.backend.published_brand_ids.add(bid)
        self.assertEqual(self.client.post(f"/api/v1/admin/brands/{bid}/archive", json={}, headers=self.hdr_mgr).status_code, 409)
        self.backend.published_brand_ids.discard(bid)
        self.assertEqual(self.client.post(f"/api/v1/admin/brands/{bid}/archive", json={}, headers=self.hdr_mgr).status_code, 200)

        # Create retailer, add domain (starts pending_review + inactive), approval fails closed 403, revoke succeeds.
        r = self.client.post("/api/v1/admin/retailers", json={"name": "Synthetic Shop", "country_code": "IN"}, headers=self.hdr_mgr)
        self.assertEqual(r.status_code, 201)
        rid = r.json()["id"]
        d = self.client.post(f"/api/v1/admin/retailers/{rid}/domains", json={"hostname": "shop.example.com"}, headers=self.hdr_mgr)
        self.assertEqual(d.status_code, 201)
        self.assertEqual(d.json()["verification_status"], "pending_review")
        self.assertFalse(d.json()["is_active"])
        did = d.json()["id"]
        self.assertEqual(
            self.client.patch(f"/api/v1/admin/retailers/{rid}/domains/{did}", json={"action": "approve"}, headers=self.hdr_mgr).status_code,
            403,
        )
        rev = self.client.patch(f"/api/v1/admin/retailers/{rid}/domains/{did}", json={"action": "revoke"}, headers=self.hdr_mgr)
        self.assertEqual(rev.status_code, 200)
        self.assertEqual(rev.json()["verification_status"], "revoked")
        self.assertEqual(self.client.delete(f"/api/v1/admin/retailers/{rid}", headers=self.hdr_mgr).status_code, 403)


if __name__ == "__main__":
    unittest.main()
