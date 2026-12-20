"""Offline security, eligibility, pricing & API contract tests for Public Furniture Catalogue (PART 13.9)."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from decimal import Decimal
import json
from types import SimpleNamespace
import unittest
from uuid import uuid4

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.v1.router import api_v1_router
from app.core.config import get_settings
from app.core.errors import register_exception_handlers
from app.services.public_catalogue import SupabasePublicCatalogueRepository


class _FakeQuery:
    def __init__(self, rows: list[dict[str, object]]) -> None:
        self._rows = [dict(r) for r in rows]

    def select(self, _cols: str) -> _FakeQuery:
        return self

    def eq(self, col: str, val: object) -> _FakeQuery:
        self._rows = [r for r in self._rows if r.get(col) == val]
        return self

    def order(self, col: str) -> _FakeQuery:
        self._rows.sort(key=lambda r: str(r.get(col) or ""))
        return self

    async def execute(self) -> SimpleNamespace:
        return SimpleNamespace(data=self._rows)


class _FakeBucket:
    def __init__(self) -> None:
        self.signed_paths: list[str] = []

    async def create_signed_url(self, path: str, ttl: int) -> dict[str, object]:
        self.signed_paths.append(path)
        return {"signedURL": f"https://storage.example.test/signed/{path}?ttl={ttl}"}


class _FakeSupabase:
    def __init__(self, tables: dict[str, list[dict[str, object]]]) -> None:
        self._tables = tables
        self.bucket = _FakeBucket()
        self.storage = SimpleNamespace(from_=lambda _name: self.bucket)

    def table(self, name: str) -> _FakeQuery:
        return _FakeQuery(self._tables.get(name, []))


def _build_fixture() -> tuple[_FakeSupabase, dict[str, str]]:
    now = datetime.now(timezone.utc)
    ids = {
        "cat_root_active": str(uuid4()),
        "cat_child_active": str(uuid4()),
        "cat_root_inactive": str(uuid4()),
        "cat_child_under_inactive": str(uuid4()),
        "brand_active": str(uuid4()),
        "brand_inactive": str(uuid4()),
        "style_min": str(uuid4()),
        "style_inactive": str(uuid4()),
        "ret_active": str(uuid4()),
        "ret_inactive": str(uuid4()),
        "ret_unverified_dom": str(uuid4()),
        "prod_sofa_inr": str(uuid4()),
        "prod_lamp_budget": str(uuid4()),
        "prod_table_usd": str(uuid4()),
        "prod_unknown_price": str(uuid4()),
        "prod_draft": str(uuid4()),
        "prod_archived": str(uuid4()),
        "prod_hidden_ancestor": str(uuid4()),
        "var_sofa_ok": str(uuid4()),
        "var_sofa_inactive": str(uuid4()),
        "var_lamp_ok": str(uuid4()),
        "var_table_ok": str(uuid4()),
        "var_unknown_ok": str(uuid4()),
        "attr_mat": str(uuid4()),
    }
    tables: dict[str, list[dict[str, object]]] = {
        "furniture_categories": [
            {
                "id": ids["cat_root_active"], "slug": "seating", "name": "Seating",
                "parent_id": None, "sort_order": 1, "is_active": True,
                "image_path": "categories/seating/1/1.webp",
                "image_thumbnail_path": "categories/seating/1/1_thumb.webp",
                "image_card_path": "categories/seating/1/1_card.webp",
                "image_alt_text": "Seating category", "image_width": 800, "image_height": 600,
                "image_is_public_eligible": True, "image_media_status": "ready",
                "image_rights_status": "owned",
            },
            {
                "id": ids["cat_child_active"], "slug": "sofas", "name": "Sofas",
                "parent_id": ids["cat_root_active"], "sort_order": 1, "is_active": True,
                "image_path": "categories/sofas/pending.webp",
                "image_is_public_eligible": False, "image_media_status": "ready",
                "image_rights_status": "pending_verification",
            },
            {
                "id": ids["cat_root_inactive"], "slug": "hidden-root", "name": "Hidden Root",
                "parent_id": None, "sort_order": 2, "is_active": False,
            },
            {
                # Child flag is True, ancestor is False => MUST be excluded everywhere.
                "id": ids["cat_child_under_inactive"], "slug": "hidden-child", "name": "Hidden Child",
                "parent_id": ids["cat_root_inactive"], "sort_order": 1, "is_active": True,
            },
        ],
        "furniture_brands": [
            {
                "id": ids["brand_active"], "slug": "kora-atelier", "name": "Kora Atelier",
                "description": "Synthetic test brand", "country_code": "IN", "is_active": True,
                "logo_path": "brands/kora/1/1.webp", "logo_alt_text": "Kora logo",
                "logo_width": 200, "logo_height": 100, "logo_rights_status": "licensed",
                "verification_status": "verified", "source_reference": "INTERNAL-SECRET-REF",
            },
            {
                "id": ids["brand_inactive"], "slug": "old-brand", "name": "Old Brand",
                "country_code": "IN", "is_active": False,
                "logo_path": "brands/old/1/1.webp", "logo_rights_status": "licensed",
            },
        ],
        "interior_styles": [
            {
                "id": ids["style_min"], "slug": "minimalist", "name": "Minimalist",
                "description": "Clean forms.", "category": "global", "sort_order": 1, "is_active": True,
            },
            {
                "id": ids["style_inactive"], "slug": "retired-style", "name": "Retired",
                "description": "Hidden.", "category": "global", "sort_order": 9, "is_active": False,
            },
        ],
        "furniture_retailers": [
            {
                "id": ids["ret_active"], "slug": "home-store", "name": "Home Store",
                "country_code": "IN", "is_active": True,
                "logo_path": "retailers/hs/1/1.webp", "logo_alt_text": "Home Store",
                "logo_rights_status": "owned",
                "approved_hosts": ["INTERNAL-HOSTS-FIELD"],
            },
            {
                "id": ids["ret_inactive"], "slug": "closed-store", "name": "Closed Store",
                "country_code": "IN", "is_active": False,
            },
            {
                "id": ids["ret_unverified_dom"], "slug": "pending-store", "name": "Pending Store",
                "country_code": "IN", "is_active": True,
            },
        ],
        "furniture_retailer_domains": [
            {
                "retailer_id": ids["ret_active"], "hostname": "shop.example.com",
                "allow_subdomains": False, "verification_status": "verified", "is_active": True,
            },
            {
                "retailer_id": ids["ret_active"], "hostname": "revoked.example.com",
                "allow_subdomains": False, "verification_status": "revoked", "is_active": False,
            },
            {
                "retailer_id": ids["ret_unverified_dom"], "hostname": "pending.example.com",
                "allow_subdomains": False, "verification_status": "pending_review", "is_active": False,
            },
        ],
        "furniture_products": [
            {
                "id": ids["prod_sofa_inr"], "category_id": ids["cat_child_active"],
                "brand_id": ids["brand_active"], "name": "Oak Three-Seater Sofa",
                "slug": "oak-three-seater-sofa", "short_description": "Compact oak frame sofa.",
                "description": "Full synthetic description.", "publication_status": "published",
                "internal_notes": "TOP_SECRET_INTERNAL_NOTE",
                "published_at": (now - timedelta(hours=2)).isoformat(),
                "created_at": (now - timedelta(days=5)).isoformat(),
                "updated_at": now.isoformat(),
            },
            {
                "id": ids["prod_lamp_budget"], "category_id": ids["cat_root_active"],
                "brand_id": ids["brand_inactive"], "name": "Linen Table Lamp",
                "slug": "linen-table-lamp", "short_description": "Compact bedside lamp.",
                "publication_status": "published",
                "published_at": (now - timedelta(hours=1)).isoformat(),
                "created_at": (now - timedelta(days=2)).isoformat(),
                "updated_at": now.isoformat(),
            },
            {
                "id": ids["prod_table_usd"], "category_id": ids["cat_root_active"],
                "brand_id": ids["brand_active"], "name": "Walnut Console",
                "slug": "walnut-console", "short_description": "USD-priced console.",
                "publication_status": "published",
                "published_at": (now - timedelta(hours=3)).isoformat(),
                "created_at": (now - timedelta(days=3)).isoformat(),
                "updated_at": now.isoformat(),
            },
            {
                "id": ids["prod_unknown_price"], "category_id": ids["cat_root_active"],
                "brand_id": None, "name": "Unpriced Bench",
                "slug": "unpriced-bench", "short_description": "No known offer.",
                "publication_status": "published",
                "published_at": (now - timedelta(hours=4)).isoformat(),
                "created_at": (now - timedelta(days=4)).isoformat(),
                "updated_at": now.isoformat(),
            },
            {
                "id": ids["prod_draft"], "category_id": ids["cat_root_active"],
                "brand_id": ids["brand_active"], "name": "Draft Chair",
                "slug": "draft-chair", "publication_status": "draft",
                "updated_at": now.isoformat(),
            },
            {
                "id": ids["prod_archived"], "category_id": ids["cat_root_active"],
                "brand_id": ids["brand_active"], "name": "Archived Stool",
                "slug": "archived-stool", "publication_status": "archived",
                "updated_at": now.isoformat(),
            },
            {
                "id": ids["prod_hidden_ancestor"], "category_id": ids["cat_child_under_inactive"],
                "brand_id": ids["brand_active"], "name": "Hidden Ancestor Sofa",
                "slug": "hidden-ancestor-sofa", "publication_status": "published",
                "updated_at": now.isoformat(),
            },
        ],
        "furniture_product_variants": [
            {
                "id": ids["var_sofa_ok"], "product_id": ids["prod_sofa_inr"],
                "variant_name": "Natural Oak", "is_default": True, "is_active": True,
                "color_name": "Oak", "color_hex": "#C8A988",
                "width_mm": 1500, "depth_mm": 850, "height_mm": 800, "weight_grams": 42000,
            },
            {
                "id": ids["var_sofa_inactive"], "product_id": ids["prod_sofa_inr"],
                "variant_name": "Discontinued Finish", "is_default": False, "is_active": False,
            },
            {
                "id": ids["var_lamp_ok"], "product_id": ids["prod_lamp_budget"],
                "variant_name": "Warm Linen", "is_default": True, "is_active": True,
                "width_mm": 300, "depth_mm": 300, "height_mm": 450,
            },
            {
                "id": ids["var_table_ok"], "product_id": ids["prod_table_usd"],
                "variant_name": "Walnut", "is_default": True, "is_active": True,
            },
            {
                "id": ids["var_unknown_ok"], "product_id": ids["prod_unknown_price"],
                "variant_name": "Default", "is_default": True, "is_active": True,
            },
        ],
        "furniture_product_images": [
            {
                "id": str(uuid4()), "product_id": ids["prod_sofa_inr"], "variant_id": None,
                "storage_path": "products/sofa/ok/full.webp",
                "thumbnail_path": "products/sofa/ok/thumb.webp",
                "card_path": "products/sofa/ok/card.webp",
                "detail_path": "products/sofa/ok/detail.webp",
                "alt_text": "Oak sofa front view", "image_role": "primary", "sort_order": 0,
                "width": 1200, "height": 900,
                "is_public_eligible": True, "media_status": "ready",
                "rights_status": "manufacturer_authorized", "source_reference": "PRIVATE-SRC",
            },
            {
                # Unauthorized rights => MUST be excluded.
                "id": str(uuid4()), "product_id": ids["prod_sofa_inr"], "variant_id": None,
                "storage_path": "products/sofa/rejected/full.webp",
                "alt_text": "Rejected image", "image_role": "gallery", "sort_order": 1,
                "is_public_eligible": True, "media_status": "ready", "rights_status": "rejected",
            },
            {
                # Unavailable media status => MUST be excluded.
                "id": str(uuid4()), "product_id": ids["prod_sofa_inr"], "variant_id": None,
                "storage_path": "products/sofa/unready/full.webp",
                "alt_text": "Unavailable image", "image_role": "gallery", "sort_order": 2,
                "is_public_eligible": True, "media_status": "unavailable", "rights_status": "owned",
            },
            {
                # Attached to inactive variant => MUST be excluded.
                "id": str(uuid4()), "product_id": ids["prod_sofa_inr"],
                "variant_id": ids["var_sofa_inactive"],
                "storage_path": "products/sofa/inactive_var/full.webp",
                "alt_text": "Inactive variant image", "image_role": "gallery", "sort_order": 3,
                "is_public_eligible": True, "media_status": "ready", "rights_status": "owned",
            },
        ],
        "furniture_retailer_offers": [
            # Eligible verified-domain fresh INR offer with verified MRP discount.
            {
                "id": str(uuid4()), "variant_id": ids["var_sofa_ok"], "retailer_id": ids["ret_active"],
                "product_url": "https://shop.example.com/oak-sofa",
                "currency": "INR", "current_price": "24999.00", "reference_price": "29999.00",
                "reference_price_type": "mrp_verified", "availability_status": "in_stock",
                "offer_status": "active",
                "price_observed_at": (now - timedelta(hours=2)).isoformat(),
                "availability_observed_at": (now - timedelta(hours=1)).isoformat(),
                "external_product_identifier": "SECRET-EXT-ID-1",
                "price_source_reference": "SECRET-PRICE-SRC",
            },
            # Revoked domain => MUST be excluded.
            {
                "id": str(uuid4()), "variant_id": ids["var_sofa_ok"], "retailer_id": ids["ret_active"],
                "product_url": "https://revoked.example.com/oak-sofa",
                "currency": "INR", "current_price": "19999.00",
                "availability_status": "in_stock", "offer_status": "active",
                "price_observed_at": now.isoformat(), "availability_observed_at": now.isoformat(),
            },
            # Lookalike subdomain when allow_subdomains=False => MUST be excluded.
            {
                "id": str(uuid4()), "variant_id": ids["var_sofa_ok"], "retailer_id": ids["ret_active"],
                "product_url": "https://evil.shop.example.com/oak-sofa",
                "currency": "INR", "current_price": "100.00",
                "availability_status": "in_stock", "offer_status": "active",
                "price_observed_at": now.isoformat(), "availability_observed_at": now.isoformat(),
            },
            # Inactive retailer => MUST be excluded.
            {
                "id": str(uuid4()), "variant_id": ids["var_sofa_ok"], "retailer_id": ids["ret_inactive"],
                "product_url": "https://shop.example.com/closed-sofa",
                "currency": "INR", "current_price": "500.00",
                "availability_status": "in_stock", "offer_status": "active",
                "price_observed_at": now.isoformat(), "availability_observed_at": now.isoformat(),
            },
            # Pending_review domain => MUST be excluded.
            {
                "id": str(uuid4()), "variant_id": ids["var_sofa_ok"], "retailer_id": ids["ret_unverified_dom"],
                "product_url": "https://pending.example.com/sofa",
                "currency": "INR", "current_price": "600.00",
                "availability_status": "in_stock", "offer_status": "active",
                "price_observed_at": now.isoformat(), "availability_observed_at": now.isoformat(),
            },
            # Expired offer => MUST be excluded.
            {
                "id": str(uuid4()), "variant_id": ids["var_sofa_ok"], "retailer_id": ids["ret_active"],
                "product_url": "https://shop.example.com/expired",
                "currency": "INR", "current_price": "1000.00",
                "availability_status": "in_stock", "offer_status": "expired",
                "price_observed_at": now.isoformat(), "availability_observed_at": now.isoformat(),
            },
            # Stale INR budget offer (₹5,000 exact boundary test).
            {
                "id": str(uuid4()), "variant_id": ids["var_lamp_ok"], "retailer_id": ids["ret_active"],
                "product_url": "https://shop.example.com/linen-lamp",
                "currency": "INR", "current_price": "5000.00",
                "availability_status": "in_stock", "offer_status": "active",
                "price_observed_at": (now - timedelta(hours=72)).isoformat(),
                "availability_observed_at": (now - timedelta(hours=72)).isoformat(),
            },
            # USD-only offer (never mixed into INR summary or INR budget filter!).
            {
                "id": str(uuid4()), "variant_id": ids["var_table_ok"], "retailer_id": ids["ret_active"],
                "product_url": "https://shop.example.com/console",
                "currency": "USD", "current_price": "450.00",
                "availability_status": "preorder", "offer_status": "active",
                "price_observed_at": now.isoformat(), "availability_observed_at": now.isoformat(),
            },
        ],
        "furniture_product_styles": [
            {"product_id": ids["prod_sofa_inr"], "style_id": ids["style_min"]},
            {"product_id": ids["prod_sofa_inr"], "style_id": ids["style_inactive"]},
        ],
        "furniture_product_room_types": [
            {"product_id": ids["prod_sofa_inr"], "room_type": "living_room"},
            {"product_id": ids["prod_lamp_budget"], "room_type": "bedroom"},
        ],
        "furniture_attribute_definitions": [
            {
                "id": ids["attr_mat"], "code": "frame_material", "name": "Frame Material",
                "data_type": "enum", "unit": None, "sort_order": 1, "is_active": True,
            },
        ],
        "furniture_product_attribute_values": [
            {
                "product_id": ids["prod_sofa_inr"], "attribute_id": ids["attr_mat"],
                "value_enum": "solid_oak",
            },
        ],
    }
    return _FakeSupabase(tables), ids


class PublicCatalogueApiTests(unittest.TestCase):
    def setUp(self) -> None:
        self.fake_db, self.ids = _build_fixture()
        self.repo = SupabasePublicCatalogueRepository(self.fake_db)  # type: ignore[arg-type]
        app = FastAPI()
        settings = get_settings()
        app.state.public_catalogue_backend = self.repo
        register_exception_handlers(app, settings)
        app.include_router(api_v1_router, prefix="/api/v1")
        self.client = TestClient(app)

    def test_categories_exclude_inactive_ancestors_and_unapproved_images(self) -> None:
        res = self.client.get("/api/v1/catalogue/categories")
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.headers.get("cache-control"), "private, no-store")
        body = res.json()
        slugs = [c["slug"] for c in body["items"]]
        self.assertEqual(slugs, ["seating"])
        seating = body["items"][0]
        self.assertEqual(seating["eligible_product_count"], 4)
        self.assertIsNotNone(seating["image"])
        self.assertEqual(seating["children"][0]["slug"], "sofas")
        self.assertIsNone(seating["children"][0]["image"])

        hidden = self.client.get("/api/v1/catalogue/categories/hidden-child")
        self.assertEqual(hidden.status_code, 404)

    def test_products_eligibility_currency_budget_boundaries_and_zero_leaks(self) -> None:
        res = self.client.get("/api/v1/catalogue/products")
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.headers.get("cache-control"), "private, no-store")
        raw = json.dumps(res.json())
        for secret in (
            "TOP_SECRET_INTERNAL_NOTE",
            "PRIVATE-SRC",
            "SECRET-EXT-ID-1",
            "SECRET-PRICE-SRC",
            "INTERNAL-SECRET-REF",
            "INTERNAL-HOSTS-FIELD",
            "storage_path",
            "rights_status",
            "approved_hosts",
        ):
            self.assertNotIn(secret, raw)

        items = {i["slug"]: i for i in res.json()["items"]}
        self.assertEqual(
            set(items.keys()),
            {"oak-three-seater-sofa", "linen-table-lamp", "walnut-console", "unpriced-bench"},
        )
        # Sofa keeps only the verified-domain fresh INR offer (`24999.00`).
        sofa = items["oak-three-seater-sofa"]
        self.assertEqual(sofa["price_summary"]["minimum_eligible_price"], "24999.00")
        self.assertEqual(sofa["price_summary"]["eligible_offer_count"], 1)
        self.assertEqual(sofa["primary_offer"]["discount_amount"], "5000.00")
        self.assertEqual(sofa["primary_offer"]["product_url"], "https://shop.example.com/oak-sofa")
        self.assertEqual(sofa["eligible_variant_count"], 1)
        self.assertEqual([s["slug"] for s in sofa["styles"]], ["minimalist"])

        # Inactive brand is omitted (null) on published products.
        lamp = items["linen-table-lamp"]
        self.assertIsNone(lamp["brand"])
        self.assertEqual(lamp["price_summary"]["price_freshness"], "stale")
        self.assertEqual(lamp["availability_summary"]["freshness"], "stale")

        # USD-only item has null INR summary; never mixed!
        self.assertIsNone(items["walnut-console"]["price_summary"])
        self.assertIsNone(items["unpriced-bench"]["price_summary"])

        # Exact half-open INR budget boundary: ₹5,000 belongs to `5000-15000`, NOT `under-5000`.
        under = self.client.get("/api/v1/catalogue/products?budget_range=under-5000").json()
        self.assertEqual(under["total"], 0)
        mid_low = self.client.get("/api/v1/catalogue/products?budget_range=5000-15000").json()
        self.assertEqual([i["slug"] for i in mid_low["items"]], ["linen-table-lamp"])
        mid = self.client.get("/api/v1/catalogue/products?budget_range=15000-30000").json()
        self.assertEqual([i["slug"] for i in mid["items"]], ["oak-three-seater-sofa"])
        mismatch = self.client.get("/api/v1/catalogue/products?currency=USD&budget_range=under-5000")
        self.assertEqual(mismatch.status_code, 400)

        # Descendant category propagation, brand, style & room filters.
        by_parent = self.client.get("/api/v1/catalogue/products?category=seating").json()
        self.assertEqual(by_parent["total"], 4)
        by_child = self.client.get("/api/v1/catalogue/products?category=sofas").json()
        self.assertEqual([i["slug"] for i in by_child["items"]], ["oak-three-seater-sofa"])
        by_room = self.client.get("/api/v1/catalogue/products?room_type=bedroom").json()
        self.assertEqual([i["slug"] for i in by_room["items"]], ["linen-table-lamp"])
        by_style = self.client.get("/api/v1/catalogue/products?style=minimalist").json()
        self.assertEqual([i["slug"] for i in by_style["items"]], ["oak-three-seater-sofa"])
        by_usd = self.client.get("/api/v1/catalogue/products?currency=USD&min_price=100").json()
        self.assertEqual([i["slug"] for i in by_usd["items"]], ["walnut-console"])

    def test_product_summary_styles_brands_and_collections(self) -> None:
        # Draft & hidden-ancestor products stay 404.
        self.assertEqual(self.client.get("/api/v1/catalogue/products/draft-chair/summary").status_code, 404)
        self.assertEqual(self.client.get("/api/v1/catalogue/products/hidden-ancestor-sofa/summary").status_code, 404)

        summary = self.client.get("/api/v1/catalogue/products/oak-three-seater-sofa/summary")
        self.assertEqual(summary.status_code, 200)
        sbody = summary.json()
        self.assertEqual(len(sbody["gallery"]), 1)
        self.assertEqual(len(sbody["offers"]), 1)
        self.assertEqual(sbody["specifications"][0]["display_value"], "solid oak")
        self.assertIn("external retailer", sbody["external_checkout_disclosure"])

        styles_res = self.client.get("/api/v1/catalogue/styles")
        self.assertEqual(styles_res.status_code, 200)
        self.assertEqual(styles_res.headers.get("cache-control"), "public, max-age=60, s-maxage=120")
        self.assertEqual([s["slug"] for s in styles_res.json()["items"]], ["minimalist"])

        brands_res = self.client.get("/api/v1/catalogue/brands")
        self.assertEqual(brands_res.status_code, 200)
        self.assertEqual([b["slug"] for b in brands_res.json()["items"]], ["kora-atelier"])
        self.assertEqual(brands_res.json()["items"][0]["eligible_product_count"], 2)

        cols_res = self.client.get("/api/v1/catalogue/collections?currency=INR")
        self.assertEqual(cols_res.status_code, 200)
        col_slugs = [c["slug"] for c in cols_res.json()["items"]]
        self.assertIn("recently-added", col_slugs)
        self.assertIn("living-room-essentials", col_slugs)
        self.assertIn("small-space-furniture", col_slugs)
        self.assertIn("minimalist-furniture", col_slugs)
        self.assertIn("bedroom-essentials", col_slugs)
        self.assertIn("budget-friendly-furniture", col_slugs)


if __name__ == "__main__":
    unittest.main()
