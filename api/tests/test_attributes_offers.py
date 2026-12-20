"""Offline unit, Decimal pricing, freshness, API/RBAC, and SQL hygiene tests for PART 13.7."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal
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

from app.api.v1.router import api_v1_router
from app.core.config import get_settings
from app.core.errors import register_exception_handlers
from app.core.security import SupabaseJwtVerifier
from app.schemas.attributes_offers import (
    AVAILABILITY_FRESHNESS_HOURS,
    PRICE_FRESHNESS_HOURS,
    AttributeDefinitionCreateRequest,
    AttributeDefinitionListResponse,
    AttributeDefinitionResponse,
    AttributeDefinitionUpdateRequest,
    AttributeValueResponse,
    AttributeValuesReplaceRequest,
    CategoryAttributesReplaceRequest,
    EffectiveCategoryAttributeResponse,
    OfferLifecycleRequest,
    OfferObservationResponse,
    ProductPriceSummaryService,
    RetailerOfferCreateRequest,
    RetailerOfferListResponse,
    RetailerOfferResponse,
    RetailerOfferUpdateRequest,
    classify_freshness,
    compute_verified_discount,
)
from app.schemas.catalogue import validate_retailer_destination_url
from app.services.attributes_offers import _map_attr_offer_outcome, enrich_offer_row
from tests.jwt_fixtures import TEST_PUBLISHABLE_KEY, TEST_SUPABASE_URL, EphemeralEcKeypair
from tests.test_admin_rbac import _InMemoryAdminRbacBackend, _make_token

REPO_ROOT = Path(__file__).resolve().parents[2]
MIGRATION_PATH = REPO_ROOT / "supabase/migrations/20261220000500_furniture_attributes_pricing_availability.sql"
SQL_TEST_PATH = REPO_ROOT / "supabase/tests/furniture_attributes_pricing_verification.sql"


class _InMemoryAttrOfferBackend:
    """Thread-safe test fake mirroring PART 13.7 SQL RPCs, inheritance, RBAC & history."""

    def __init__(self, rbac: _InMemoryAdminRbacBackend) -> None:
        self._lock = threading.Lock()
        self._rbac = rbac
        self.categories: dict[str, dict[str, Any]] = {}
        self.products: dict[str, dict[str, Any]] = {}
        self.variants: dict[str, dict[str, Any]] = {}
        self.retailers: dict[str, dict[str, Any]] = {}
        self.attrs: dict[str, dict[str, Any]] = {}
        self.cat_attrs: dict[str, list[dict[str, Any]]] = {}
        self.prod_vals: dict[str, list[dict[str, Any]]] = {}
        self.var_vals: dict[str, list[dict[str, Any]]] = {}
        self.offers: dict[str, dict[str, Any]] = {}
        self.observations: list[dict[str, Any]] = []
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

    def _effective_cat_attrs(self, category_id: UUID) -> list[EffectiveCategoryAttributeResponse]:
        # Walk child -> parent; child overrides parent on (is_required, sort_order).
        seen: dict[str, dict[str, Any]] = {}
        curr: str | None = str(category_id)
        dist = 0
        while curr and curr in self.categories and dist <= 3:
            for item in self.cat_attrs.get(curr, []):
                aid = item["attribute_id"]
                if aid not in seen:
                    seen[aid] = {**item, "source_category_id": curr, "is_inherited": dist > 0}
            curr = self.categories[curr].get("parent_id")
            dist += 1
        out = [
            EffectiveCategoryAttributeResponse(
                attribute_id=UUID(aid),
                source_category_id=UUID(v["source_category_id"]),
                is_inherited=v["is_inherited"],
                is_required=v["is_required"],
                sort_order=v["sort_order"],
                definition=AttributeDefinitionResponse(**self.attrs[aid]),
            )
            for aid, v in seen.items()
            if aid in self.attrs
        ]
        out.sort(key=lambda x: (x.sort_order, str(x.attribute_id)))
        return out

    async def list_attributes(self, *, page: int, limit: int, search: str | None, data_type: str | None, is_active: bool | None) -> AttributeDefinitionListResponse:
        _ = search, data_type, is_active
        with self._lock:
            items = [AttributeDefinitionResponse(**r) for r in self.attrs.values()]
            return AttributeDefinitionListResponse(items=items, total=len(items), page=page, limit=limit, total_pages=math.ceil(len(items) / limit) if items else 0)

    async def get_attribute(self, attribute_id: UUID) -> AttributeDefinitionResponse:
        with self._lock:
            r = self.attrs.get(str(attribute_id))
            if not r:
                _map_attr_offer_outcome("not_found")
                raise AssertionError("unreachable")
            return AttributeDefinitionResponse(**r)

    async def create_attribute(self, *, actor_user_id: UUID, payload: AttributeDefinitionCreateRequest, request_id: str | None) -> AttributeDefinitionResponse:
        _ = request_id
        with self._lock:
            if not (self._has_perm(actor_user_id, "catalogue.attributes.manage") and self._has_perm(actor_user_id, "catalogue.categories.update")):
                _map_attr_offer_outcome("forbidden")
            if any(a["code"] == payload.code for a in self.attrs.values()):
                _map_attr_offer_outcome("duplicate_code")
            aid = str(uuid4())
            now = datetime.now(UTC)
            row = {**payload.model_dump(), "id": aid, "is_active": True, "created_at": now, "updated_at": now}
            self.attrs[aid] = row
            self.audit_actions.append("catalogue.attribute.create")
            return AttributeDefinitionResponse(**row)

    async def update_attribute(self, *, actor_user_id: UUID, attribute_id: UUID, payload: AttributeDefinitionUpdateRequest, request_id: str | None) -> AttributeDefinitionResponse:
        _ = request_id
        with self._lock:
            if not (self._has_perm(actor_user_id, "catalogue.attributes.manage") and self._has_perm(actor_user_id, "catalogue.categories.update")):
                _map_attr_offer_outcome("forbidden")
            aid = str(attribute_id)
            row = self.attrs.get(aid)
            if not row:
                _map_attr_offer_outcome("not_found")
                raise AssertionError("unreachable")
            fs = payload.model_fields_set
            if "allowed_options" in fs and row["data_type"] in ("enum", "multi_enum"):
                old_opts = set(row.get("allowed_options") or [])
                new_opts = set(payload.allowed_options or [])
                removed = old_opts - new_opts
                for r_opt in removed:
                    if any(str(v.get("attribute_id")) == aid and v.get("value_enum") == r_opt for vs in self.prod_vals.values() for v in vs):
                        _map_attr_offer_outcome("option_in_use")
                row["allowed_options"] = payload.allowed_options
            if "name" in fs:
                row["name"] = payload.name
            if "is_active" in fs:
                row["is_active"] = payload.is_active
            row["updated_at"] = datetime.now(UTC) + timedelta(microseconds=1)
            self.audit_actions.append("catalogue.attribute.update")
            return AttributeDefinitionResponse(**row)

    async def get_category_attributes(self, category_id: UUID) -> list[EffectiveCategoryAttributeResponse]:
        with self._lock:
            return self._effective_cat_attrs(category_id)

    async def replace_category_attributes(self, *, actor_user_id: UUID, category_id: UUID, payload: CategoryAttributesReplaceRequest, request_id: str | None) -> list[EffectiveCategoryAttributeResponse]:
        _ = request_id
        with self._lock:
            if not (self._has_perm(actor_user_id, "catalogue.attributes.manage") and self._has_perm(actor_user_id, "catalogue.categories.update")):
                _map_attr_offer_outcome("forbidden")
            self.cat_attrs[str(category_id)] = [{"attribute_id": str(i.attribute_id), "is_required": i.is_required, "sort_order": i.sort_order} for i in payload.items]
            self.audit_actions.append("catalogue.category.attributes_update")
            return self._effective_cat_attrs(category_id)

    async def get_product_attributes(self, product_id: UUID) -> list[AttributeValueResponse]:
        with self._lock:
            return [AttributeValueResponse(**v) for v in self.prod_vals.get(str(product_id), [])]

    async def replace_product_attributes(self, *, actor_user_id: UUID, product_id: UUID, payload: AttributeValuesReplaceRequest, request_id: str | None) -> list[AttributeValueResponse]:
        _ = request_id
        with self._lock:
            pid = str(product_id)
            p = self.products.get(pid)
            if not p or not self._has_perm(actor_user_id, "catalogue.attributes.manage"):
                _map_attr_offer_outcome("forbidden")
            req_perm = "catalogue.products.update_draft" if p["publication_status"] == "draft" else "catalogue.products.update_published"
            if not self._has_perm(actor_user_id, req_perm):
                _map_attr_offer_outcome("forbidden")
            self.prod_vals[pid] = [v.model_dump() for v in payload.values]
            self.audit_actions.append("catalogue.product.attributes_update")
            return [AttributeValueResponse(**v) for v in self.prod_vals[pid]]

    async def get_variant_attributes(self, product_id: UUID, variant_id: UUID) -> list[AttributeValueResponse]:
        with self._lock:
            v = self.variants.get(str(variant_id))
            if not v or v["product_id"] != str(product_id):
                _map_attr_offer_outcome("invalid_variant")
            return [AttributeValueResponse(**x) for x in self.var_vals.get(str(variant_id), [])]

    async def replace_variant_attributes(self, *, actor_user_id: UUID, product_id: UUID, variant_id: UUID, payload: AttributeValuesReplaceRequest, request_id: str | None) -> list[AttributeValueResponse]:
        _ = request_id
        with self._lock:
            pid = str(product_id)
            v = self.variants.get(str(variant_id))
            if not v or v["product_id"] != pid:
                _map_attr_offer_outcome("invalid_variant")
            req_perm = "catalogue.products.update_draft" if self.products[pid]["publication_status"] == "draft" else "catalogue.products.update_published"
            if not (self._has_perm(actor_user_id, "catalogue.attributes.manage") and self._has_perm(actor_user_id, req_perm)):
                _map_attr_offer_outcome("forbidden")
            self.var_vals[str(variant_id)] = [x.model_dump() for x in payload.values]
            self.audit_actions.append("catalogue.variant.attributes_update")
            return [AttributeValueResponse(**x) for x in self.var_vals[str(variant_id)]]

    async def list_variant_offers(self, product_id: UUID, variant_id: UUID) -> list[RetailerOfferResponse]:
        with self._lock:
            v = self.variants.get(str(variant_id))
            if not v or v["product_id"] != str(product_id):
                _map_attr_offer_outcome("invalid_variant")
            return [enrich_offer_row(o, product_id=product_id) for o in self.offers.values() if o["variant_id"] == str(variant_id)]

    async def list_offers(self, *, page: int, limit: int, search: str | None, retailer_id: UUID | None, currency: str | None, availability_status: str | None, offer_status: str | None, freshness: str | None) -> RetailerOfferListResponse:
        _ = search, retailer_id, currency, availability_status, offer_status, freshness
        with self._lock:
            items = [enrich_offer_row(o) for o in self.offers.values()]
            return RetailerOfferListResponse(items=items, total=len(items), page=page, limit=limit, total_pages=math.ceil(len(items) / limit) if items else 0)

    async def get_offer(self, offer_id: UUID) -> RetailerOfferResponse:
        with self._lock:
            o = self.offers.get(str(offer_id))
            if not o:
                _map_attr_offer_outcome("not_found")
                raise AssertionError("unreachable")
            return enrich_offer_row(o)

    async def get_offer_observations(self, offer_id: UUID) -> list[OfferObservationResponse]:
        with self._lock:
            return [OfferObservationResponse(**obs) for obs in self.observations if obs["offer_id"] == str(offer_id)]

    async def create_offer(self, *, actor_user_id: UUID, product_id: UUID, variant_id: UUID, payload: RetailerOfferCreateRequest, request_id: str | None) -> RetailerOfferResponse:
        _ = request_id
        with self._lock:
            if not self._has_perm(actor_user_id, "catalogue.offers.manage"):
                _map_attr_offer_outcome("forbidden")
            v = self.variants.get(str(variant_id))
            if not v or v["product_id"] != str(product_id):
                _map_attr_offer_outcome("invalid_variant")
            ret = self.retailers.get(str(payload.retailer_id))
            if not ret or not ret["is_active"]:
                _map_attr_offer_outcome("invalid_retailer")
            validate_retailer_destination_url(payload.product_url, ret["approved_hosts"])
            if any(o["retailer_id"] == str(payload.retailer_id) and o["external_product_identifier"] == payload.external_product_identifier for o in self.offers.values()):
                _map_attr_offer_outcome("duplicate_offer")
            oid = str(uuid4())
            now = datetime.now(UTC)
            row = {
                **payload.model_dump(),
                "id": oid,
                "variant_id": str(variant_id),
                "retailer_id": str(payload.retailer_id),
                "offer_status": "inactive",
                "created_at": now,
                "updated_at": now,
            }
            self.offers[oid] = row
            if payload.price_observed_at or payload.availability_observed_at:
                self.observations.append({
                    "id": str(uuid4()),
                    "offer_id": oid,
                    "currency": payload.currency,
                    "observed_price": payload.current_price,
                    "observed_reference_price": payload.reference_price,
                    "observed_availability": payload.availability_status,
                    "observation_source": payload.price_source_reference,
                    "observed_at": payload.price_observed_at or payload.availability_observed_at,
                    "recorded_at": now,
                    "recorded_by": str(actor_user_id),
                })
            self.audit_actions.append("catalogue.offer.create")
            return enrich_offer_row(row, product_id=product_id)

    async def update_offer(self, *, actor_user_id: UUID, offer_id: UUID, payload: RetailerOfferUpdateRequest, request_id: str | None) -> RetailerOfferResponse:
        _ = request_id
        with self._lock:
            if not self._has_perm(actor_user_id, "catalogue.offers.manage"):
                _map_attr_offer_outcome("forbidden")
            o = self.offers.get(str(offer_id))
            if not o:
                _map_attr_offer_outcome("not_found")
                raise AssertionError("unreachable")
            if payload.price_observed_at and o.get("price_observed_at") and payload.price_observed_at < o["price_observed_at"]:
                _map_attr_offer_outcome("stale_observation")
            fs = payload.model_fields_set
            for k in ("current_price", "price_observed_at", "reference_price", "reference_price_type", "availability_status", "availability_observed_at"):
                if k in fs:
                    o[k] = getattr(payload, k)
            o["updated_at"] = datetime.now(UTC) + timedelta(microseconds=1)
            self.audit_actions.append("catalogue.offer.update")
            return enrich_offer_row(o)

    async def transition_offer_status(self, *, actor_user_id: UUID, offer_id: UUID, target_status: str, payload: OfferLifecycleRequest, request_id: str | None) -> RetailerOfferResponse:
        _ = payload, request_id
        with self._lock:
            if not self._has_perm(actor_user_id, "catalogue.offers.manage"):
                _map_attr_offer_outcome("forbidden")
            o = self.offers.get(str(offer_id))
            if not o:
                _map_attr_offer_outcome("not_found")
                raise AssertionError("unreachable")
            o["offer_status"] = target_status
            o["updated_at"] = datetime.now(UTC) + timedelta(microseconds=1)
            self.audit_actions.append("catalogue.offer.activate" if target_status == "active" else "catalogue.offer.deactivate")
            return enrich_offer_row(o)


class PricingAndSqlHygieneTests(unittest.TestCase):
    def test_decimal_discounts_freshness_and_multi_currency_summary(self) -> None:
        # Verified MRP discount computed with exact Decimal rounding.
        amt, pct = compute_verified_discount(
            current_price=Decimal("24999.00"),
            reference_price=Decimal("29999.00"),
            reference_price_type="mrp_verified",
        )
        self.assertEqual(amt, Decimal("5000.00"))
        self.assertEqual(pct, Decimal("16.67"))

        # Unverified or inverted reference price produces NO discount.
        self.assertEqual(compute_verified_discount(current_price=Decimal("100"), reference_price=Decimal("200"), reference_price_type="unverified"), (None, None))
        self.assertEqual(compute_verified_discount(current_price=Decimal("250"), reference_price=Decimal("200"), reference_price_type="mrp_verified"), (None, None))

        # Binary float rejected on monetary input.
        with self.assertRaises(Exception):
            RetailerOfferCreateRequest(
                retailer_id=uuid4(),
                external_product_identifier="X",
                product_url="https://shop.example.com/1",
                current_price=199.99,  # type: ignore[arg-type]
                price_observed_at=datetime.now(UTC),
            )

        now = datetime.now(UTC)
        self.assertEqual(classify_freshness(None, max_age_hours=PRICE_FRESHNESS_HOURS, now=now), "unknown")
        self.assertEqual(classify_freshness(now - timedelta(hours=10), max_age_hours=AVAILABILITY_FRESHNESS_HOURS, now=now), "fresh")
        self.assertEqual(classify_freshness(now - timedelta(hours=13), max_age_hours=AVAILABILITY_FRESHNESS_HOURS, now=now), "stale")

        # Multi-currency summary MUST separate INR and USD (never merge).
        o_inr = enrich_offer_row({
            "id": uuid4(), "variant_id": uuid4(), "retailer_id": uuid4(), "external_product_identifier": "A",
            "product_url": "https://shop.example.com/a", "currency": "INR", "current_price": "10000.00",
            "availability_status": "in_stock", "offer_status": "active",
            "price_observed_at": now, "availability_observed_at": now, "created_at": now, "updated_at": now,
        }, now=now)
        o_usd = enrich_offer_row({
            "id": uuid4(), "variant_id": uuid4(), "retailer_id": uuid4(), "external_product_identifier": "B",
            "product_url": "https://shop.example.com/b", "currency": "USD", "current_price": "150.00",
            "availability_status": "in_stock", "offer_status": "active",
            "price_observed_at": now, "availability_observed_at": now, "created_at": now, "updated_at": now,
        }, now=now)
        summary = ProductPriceSummaryService.summarize([o_inr, o_usd], now=now)
        self.assertEqual([s.currency for s in summary], ["INR", "USD"])

    def test_sql_migration_hygiene(self) -> None:
        sql = MIGRATION_PATH.read_text(encoding="utf-8")
        sql_test = SQL_TEST_PATH.read_text(encoding="utf-8")
        self.assertIn("furniture_offer_observations", sql)
        self.assertIn("prevent_append_only_ledger_mutation", sql)
        self.assertIn("get_effective_category_attributes", sql)
        self.assertIn("stale_observation", sql)
        self.assertIn("ROLLBACK;", sql_test)
        blocks = re.findall(r"CREATE OR REPLACE FUNCTION[\s\S]*?AS \$\$", sql)
        self.assertGreaterEqual(len(blocks), 9)
        for blk in blocks:
            self.assertIn("SET search_path = ''", blk)


class AttributesAndOffersApiTests(unittest.TestCase):
    def setUp(self) -> None:
        self.keypair = EphemeralEcKeypair("attr-offer-kid")
        self.settings = get_settings(
            env_file=None,
            app_env="testing",
            supabase_url=TEST_SUPABASE_URL,
            supabase_publishable_key=TEST_PUBLISHABLE_KEY,
            admin_rbac_enabled=True,
            admin_require_verified_email=True,
        )
        self.rbac = _InMemoryAdminRbacBackend()
        self.backend = _InMemoryAttrOfferBackend(self.rbac)
        self.root_cat = str(uuid4())
        self.child_cat = str(uuid4())
        self.prod_id = str(uuid4())
        self.var_id = str(uuid4())
        self.ret_id = str(uuid4())
        self.backend.categories[self.root_cat] = {"parent_id": None}
        self.backend.categories[self.child_cat] = {"parent_id": self.root_cat}
        self.backend.products[self.prod_id] = {"category_id": self.child_cat, "publication_status": "draft"}
        self.backend.variants[self.var_id] = {"product_id": self.prod_id}
        self.backend.retailers[self.ret_id] = {"approved_hosts": ["shop.example.com"], "is_active": True}

        self.app = FastAPI()
        self.app.state.settings = self.settings
        self.app.state.admin_rbac_backend = self.rbac
        self.app.state.attributes_offers_backend = self.backend
        verifier = SupabaseJwtVerifier(self.settings)
        verifier._keys_by_kid = {self.keypair.kid: self.keypair.to_jwk()}
        verifier._jwks_fetched_at = time.monotonic()
        self.app.state.jwt_verifier = verifier
        register_exception_handlers(self.app, self.settings)
        self.app.include_router(api_v1_router, prefix="/api/v1")
        self.client = TestClient(self.app)

        self.mgr = uuid4()
        self.ed = uuid4()
        self.ro = uuid4()
        self.rbac.seed_assignment(user_id=self.mgr, role_key="CATALOGUE_MANAGER")
        self.rbac.seed_assignment(user_id=self.ed, role_key="PRODUCT_EDITOR")
        self.rbac.seed_assignment(user_id=self.ro, role_key="READ_ONLY_ANALYST")
        self.hdr_mgr = {"Authorization": f"Bearer {_make_token(self.keypair, self.mgr)}"}
        self.hdr_ed = {"Authorization": f"Bearer {_make_token(self.keypair, self.ed)}"}
        self.hdr_ro = {"Authorization": f"Bearer {_make_token(self.keypair, self.ro)}"}

    def test_attribute_inheritance_option_lock_offers_and_rbac(self) -> None:
        # PRODUCT_EDITOR cannot create shared attribute definitions.
        self.assertEqual(
            self.client.post(
                "/api/v1/admin/attributes",
                json={"code": "upholstery", "name": "Upholstery", "data_type": "enum", "allowed_options": ["fabric", "leather"]},
                headers=self.hdr_ed,
            ).status_code,
            403,
        )
        attr = self.client.post(
            "/api/v1/admin/attributes",
            json={"code": "upholstery", "name": "Upholstery", "data_type": "enum", "scope": "product", "allowed_options": ["fabric", "leather"]},
            headers=self.hdr_mgr,
        ).json()

        # Parent binds optional; child overrides required.
        self.client.put(f"/api/v1/admin/categories/{self.root_cat}/attributes", json={"items": [{"attribute_id": attr["id"], "is_required": False, "sort_order": 10}]}, headers=self.hdr_mgr)
        self.client.put(f"/api/v1/admin/categories/{self.child_cat}/attributes", json={"items": [{"attribute_id": attr["id"], "is_required": True, "sort_order": 0}]}, headers=self.hdr_mgr)
        eff = self.client.get(f"/api/v1/admin/categories/{self.child_cat}/attributes", headers=self.hdr_ro).json()
        self.assertTrue(eff[0]["is_required"])
        self.assertFalse(eff[0]["is_inherited"])

        # PRODUCT_EDITOR can set draft product attributes, and removing in-use enum option fails 409.
        self.assertEqual(
            self.client.put(
                f"/api/v1/admin/products/{self.prod_id}/attributes",
                json={"values": [{"attribute_id": attr["id"], "value_enum": "fabric"}]},
                headers=self.hdr_ed,
            ).status_code,
            200,
        )
        self.assertEqual(
            self.client.patch(f"/api/v1/admin/attributes/{attr['id']}", json={"allowed_options": ["leather"]}, headers=self.hdr_mgr).status_code,
            409,
        )

        # Published product denies PRODUCT_EDITOR attribute edits.
        self.backend.products[self.prod_id]["publication_status"] = "published"
        self.assertEqual(
            self.client.put(f"/api/v1/admin/products/{self.prod_id}/attributes", json={"values": []}, headers=self.hdr_ed).status_code,
            403,
        )

        # Offer creation: PRODUCT_EDITOR denied 403; CATALOGUE_MANAGER succeeds 201 (starts inactive).
        now = datetime.now(UTC)
        offer_payload = {
            "retailer_id": self.ret_id,
            "external_product_identifier": "EXT-01",
            "product_url": "https://shop.example.com/item/1",
            "currency": "INR",
            "current_price": "24999.00",
            "reference_price": "29999.00",
            "reference_price_type": "mrp_verified",
            "availability_status": "in_stock",
            "price_observed_at": now.isoformat(),
            "availability_observed_at": now.isoformat(),
        }
        self.assertEqual(
            self.client.post(f"/api/v1/admin/products/{self.prod_id}/variants/{self.var_id}/offers", json=offer_payload, headers=self.hdr_ed).status_code,
            403,
        )
        created = self.client.post(f"/api/v1/admin/products/{self.prod_id}/variants/{self.var_id}/offers", json=offer_payload, headers=self.hdr_mgr)
        self.assertEqual(created.status_code, 201)
        offer = created.json()
        self.assertEqual(offer["offer_status"], "inactive")
        self.assertEqual(offer["discount_percentage"], "16.67")

        # Out-of-order observation rejected 409.
        old_ts = (now - timedelta(hours=3)).isoformat()
        self.assertEqual(
            self.client.patch(
                f"/api/v1/admin/offers/{offer['id']}",
                json={"current_price": "19999.00", "price_observed_at": old_ts},
                headers=self.hdr_mgr,
            ).status_code,
            409,
        )

        # Explicit lifecycle activate -> deactivate.
        act = self.client.post(f"/api/v1/admin/offers/{offer['id']}/reactivate", json={}, headers=self.hdr_mgr)
        self.assertEqual(act.status_code, 200)
        self.assertEqual(act.json()["offer_status"], "active")
        deact = self.client.post(f"/api/v1/admin/offers/{offer['id']}/deactivate", json={}, headers=self.hdr_mgr)
        self.assertEqual(deact.status_code, 200)
        self.assertEqual(deact.json()["offer_status"], "inactive")


if __name__ == "__main__":
    unittest.main()
