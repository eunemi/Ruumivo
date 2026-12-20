"""Offline security, search relevance, cross-variant/offer correctness & PDP tests (PART 13.10)."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
import json
import unittest
from uuid import uuid4

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.v1.endpoints import public_search as public_search_ep
from app.api.v1.router import api_v1_router
from app.core.config import get_settings
from app.core.errors import register_exception_handlers
from app.services.ai_cost_controls import AIRateLimitService
from app.services.public_catalogue import SupabasePublicCatalogueRepository
from app.services.public_search import SupabasePublicSearchRepository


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
        "cat_root": str(uuid4()),
        "cat_sofas": str(uuid4()),
        "cat_tables": str(uuid4()),
        "brand_kora": str(uuid4()),
        "style_min": str(uuid4()),
        "style_jap": str(uuid4()),
        "ret_a": str(uuid4()),
        "ret_b": str(uuid4()),
        "attr_material": str(uuid4()),
        "attr_seating": str(uuid4()),
        "attr_internal": str(uuid4()),
        "prod_cross_var": str(uuid4()),
        "prod_exact_match": str(uuid4()),
        "prod_cross_offer": str(uuid4()),
        "prod_table": str(uuid4()),
        "prod_draft": str(uuid4()),
        "var_olive_wide": str(uuid4()),
        "var_beige_narrow": str(uuid4()),
        "var_exact_def": str(uuid4()),
        "var_cross_offer": str(uuid4()),
        "var_table_def": str(uuid4()),
    }

    tables: dict[str, list[dict[str, object]]] = {
        "furniture_categories": [
            {"id": ids["cat_root"], "slug": "seating", "name": "Seating", "parent_id": None, "sort_order": 1, "is_active": True},
            {"id": ids["cat_sofas"], "slug": "sofas", "name": "Sofas", "parent_id": ids["cat_root"], "sort_order": 1, "is_active": True},
            {"id": ids["cat_tables"], "slug": "tables", "name": "Tables", "parent_id": None, "sort_order": 2, "is_active": True},
        ],
        "furniture_brands": [
            {"id": ids["brand_kora"], "slug": "kora-atelier", "name": "Kora Atelier", "country_code": "IN", "is_active": True},
        ],
        "interior_styles": [
            {"id": ids["style_min"], "slug": "minimalist", "name": "Minimalist", "description": "Clean.", "category": "global", "sort_order": 1, "is_active": True},
            {"id": ids["style_jap"], "slug": "japandi", "name": "Japandi", "description": "Warm calm.", "category": "global", "sort_order": 2, "is_active": True},
        ],
        "furniture_retailers": [
            {"id": ids["ret_a"], "slug": "store-alpha", "name": "Store Alpha", "country_code": "IN", "is_active": True},
            {"id": ids["ret_b"], "slug": "store-beta", "name": "Store Beta", "country_code": "IN", "is_active": True},
        ],
        "furniture_retailer_domains": [
            {"retailer_id": ids["ret_a"], "hostname": "alpha.example.com", "allow_subdomains": False, "verification_status": "verified", "is_active": True},
            {"retailer_id": ids["ret_b"], "hostname": "beta.example.com", "allow_subdomains": False, "verification_status": "verified", "is_active": True},
        ],
        "furniture_attribute_definitions": [
            {"id": ids["attr_material"], "code": "frame_material", "name": "Frame Material", "data_type": "enum", "scope": "product", "is_filterable": True, "sort_order": 1, "is_active": True},
            {"id": ids["attr_seating"], "code": "seating_capacity", "name": "Seating Capacity", "data_type": "integer", "unit": "seats", "scope": "variant", "is_filterable": True, "sort_order": 2, "is_active": True},
            {"id": ids["attr_internal"], "code": "internal_margin", "name": "Internal Margin", "data_type": "decimal", "scope": "product", "is_filterable": False, "sort_order": 99, "is_active": True},
        ],
        "furniture_category_attributes": [
            # Inherited from root `seating` down to `sofas`!
            {"category_id": ids["cat_root"], "attribute_id": ids["attr_material"], "is_required": False, "sort_order": 1},
            {"category_id": ids["cat_sofas"], "attribute_id": ids["attr_seating"], "is_required": False, "sort_order": 2},
        ],
        "furniture_products": [
            {
                # Cross-variant trap: Olive variant is 2200mm & ₹35,000; Beige variant is 1600mm & ₹22,000.
                # Filtering color=olive + max_width_mm=1800 + max_price=25000 MUST NOT match!
                "id": ids["prod_cross_var"], "category_id": ids["cat_sofas"], "brand_id": ids["brand_kora"],
                "name": "Sheesham Lounger Sofa", "slug": "sheesham-lounger-sofa",
                "short_description": "Crafted solid sheesham sofa.",
                "description": "Traditional Indian woodworking silhouette.",
                "manufacturer_model_number": "SH-101", "publication_status": "published",
                "internal_notes": "SECRET_ADMIN_ONLY",
                "published_at": (now - timedelta(hours=3)).isoformat(),
                "created_at": (now - timedelta(days=3)).isoformat(),
                "updated_at": now.isoformat(),
            },
            {
                # Exact match product for relevance ordering (`Teak Sofa`).
                "id": ids["prod_exact_match"], "category_id": ids["cat_sofas"], "brand_id": ids["brand_kora"],
                "name": "Teak Sofa", "slug": "teak-sofa",
                "short_description": "Compact teak wood sofa.",
                "description": "Teak sofa for modern living rooms.",
                "publication_status": "published",
                "published_at": (now - timedelta(hours=1)).isoformat(),
                "created_at": (now - timedelta(days=1)).isoformat(),
                "updated_at": now.isoformat(),
            },
            {
                # Cross-offer trap on SAME variant:
                # Store Alpha has in_stock at ₹40,000; Store Beta has out_of_stock at ₹20,000.
                # Filtering retailer=store-alpha + max_price=25000 OR in_stock + max_price=25000 MUST NOT match!
                "id": ids["prod_cross_offer"], "category_id": ids["cat_sofas"], "brand_id": ids["brand_kora"],
                "name": "Linen Teak Sofa Extended", "slug": "linen-teak-sofa-extended",
                "short_description": "Multi-retailer linen sofa.",
                "description": "Mentioning teak sofa in description too.",
                "publication_status": "published",
                "published_at": (now - timedelta(hours=2)).isoformat(),
                "created_at": (now - timedelta(days=2)).isoformat(),
                "updated_at": now.isoformat(),
            },
            {
                "id": ids["prod_table"], "category_id": ids["cat_tables"], "brand_id": ids["brand_kora"],
                "name": "Charpai Side Table", "slug": "charpai-side-table",
                "short_description": "Compact woven bedside table with Indian term charpai.",
                "publication_status": "published",
                "published_at": (now - timedelta(hours=4)).isoformat(),
                "created_at": (now - timedelta(days=4)).isoformat(),
                "updated_at": now.isoformat(),
            },
            {
                "id": ids["prod_draft"], "category_id": ids["cat_sofas"], "brand_id": ids["brand_kora"],
                "name": "Teak Sofa Draft", "slug": "teak-sofa-draft",
                "publication_status": "draft",
                "updated_at": now.isoformat(),
            },
        ],
        "furniture_product_variants": [
            {
                "id": ids["var_olive_wide"], "product_id": ids["prod_cross_var"], "sku": "SH-OLV-220",
                "variant_name": "Olive Wide", "is_default": True, "is_active": True,
                "color_name": "Olive", "color_hex": "#465442",
                "width_mm": 2200, "depth_mm": 900, "height_mm": 820,
            },
            {
                "id": ids["var_beige_narrow"], "product_id": ids["prod_cross_var"], "sku": "SH-BEI-160",
                "variant_name": "Beige Compact", "is_default": False, "is_active": True,
                "color_name": "Beige", "color_hex": "#EFE9DF",
                "width_mm": 1600, "depth_mm": 850, "height_mm": 800,
            },
            {
                "id": ids["var_exact_def"], "product_id": ids["prod_exact_match"], "sku": "TK-100",
                "variant_name": "Natural Teak", "is_default": True, "is_active": True,
                "color_name": "Natural", "width_mm": 1700, "depth_mm": 820, "height_mm": 780,
            },
            {
                "id": ids["var_cross_offer"], "product_id": ids["prod_cross_offer"], "sku": "LN-200",
                "variant_name": "Ivory Linen", "is_default": True, "is_active": True,
                "color_name": "Ivory", "width_mm": 1900, "depth_mm": 880, "height_mm": 800,
            },
            {
                "id": ids["var_table_def"], "product_id": ids["prod_table"], "sku": "CH-01",
                "variant_name": "Default", "is_default": True, "is_active": True,
                # Unknown dimensions omitted deliberately (MUST NOT match numeric width filter!).
            },
        ],
        "furniture_product_images": [
            {
                "id": str(uuid4()), "product_id": ids["prod_cross_var"], "variant_id": None,
                "storage_path": "products/cross/canonical.webp", "alt_text": "Canonical sofa photo",
                "image_role": "primary", "sort_order": 0, "width": 1200, "height": 900,
                "is_public_eligible": True, "media_status": "ready", "rights_status": "owned",
            },
            {
                "id": str(uuid4()), "product_id": ids["prod_cross_var"], "variant_id": ids["var_olive_wide"],
                "storage_path": "variants/cross/olive.webp", "alt_text": "Olive wide sofa photo",
                "image_role": "primary", "sort_order": 0, "width": 1200, "height": 900,
                "is_public_eligible": True, "media_status": "ready", "rights_status": "licensed",
            },
        ],
        "furniture_retailer_offers": [
            {"id": str(uuid4()), "variant_id": ids["var_olive_wide"], "retailer_id": ids["ret_a"], "product_url": "https://alpha.example.com/sh-olive", "currency": "INR", "current_price": "35000.00", "availability_status": "in_stock", "offer_status": "active", "price_observed_at": now.isoformat(), "availability_observed_at": now.isoformat()},
            {"id": str(uuid4()), "variant_id": ids["var_beige_narrow"], "retailer_id": ids["ret_a"], "product_url": "https://alpha.example.com/sh-beige", "currency": "INR", "current_price": "22000.00", "availability_status": "in_stock", "offer_status": "active", "price_observed_at": now.isoformat(), "availability_observed_at": now.isoformat()},
            # Same variant, 2 fresh INR offers for lowest-observed scope comparison!
            {"id": str(uuid4()), "variant_id": ids["var_exact_def"], "retailer_id": ids["ret_a"], "product_url": "https://alpha.example.com/teak", "currency": "INR", "current_price": "24000.00", "availability_status": "in_stock", "offer_status": "active", "price_observed_at": now.isoformat(), "availability_observed_at": now.isoformat()},
            {"id": str(uuid4()), "variant_id": ids["var_exact_def"], "retailer_id": ids["ret_b"], "product_url": "https://beta.example.com/teak", "currency": "INR", "current_price": "26500.00", "availability_status": "in_stock", "offer_status": "active", "price_observed_at": now.isoformat(), "availability_observed_at": now.isoformat()},
            # Cross-offer trap on SAME variant:
            {"id": str(uuid4()), "variant_id": ids["var_cross_offer"], "retailer_id": ids["ret_a"], "product_url": "https://alpha.example.com/linen", "currency": "INR", "current_price": "40000.00", "availability_status": "in_stock", "offer_status": "active", "price_observed_at": now.isoformat(), "availability_observed_at": now.isoformat()},
            {"id": str(uuid4()), "variant_id": ids["var_cross_offer"], "retailer_id": ids["ret_b"], "product_url": "https://beta.example.com/linen", "currency": "INR", "current_price": "20000.00", "availability_status": "out_of_stock", "offer_status": "active", "price_observed_at": now.isoformat(), "availability_observed_at": now.isoformat()},
        ],
        "furniture_product_styles": [
            {"product_id": ids["prod_cross_var"], "style_id": ids["style_min"]},
            {"product_id": ids["prod_exact_match"], "style_id": ids["style_min"]},
            {"product_id": ids["prod_exact_match"], "style_id": ids["style_jap"]},
            {"product_id": ids["prod_cross_offer"], "style_id": ids["style_min"]},
        ],
        "furniture_product_room_types": [
            {"product_id": ids["prod_cross_var"], "room_type": "living_room"},
            {"product_id": ids["prod_exact_match"], "room_type": "living_room"},
            {"product_id": ids["prod_table"], "room_type": "bedroom"},
        ],
        "furniture_product_attribute_values": [
            {"product_id": ids["prod_cross_var"], "attribute_id": ids["attr_material"], "value_enum": "sheesham"},
            {"product_id": ids["prod_exact_match"], "attribute_id": ids["attr_material"], "value_enum": "teak"},
        ],
        "furniture_variant_attribute_values": [
            {"variant_id": ids["var_olive_wide"], "attribute_id": ids["attr_seating"], "value_integer": 3},
            {"variant_id": ids["var_beige_narrow"], "attribute_id": ids["attr_seating"], "value_integer": 2},
        ],
    }
    return _FakeSupabase(tables), ids


class PublicSearchAndPdpTests(unittest.TestCase):
    def setUp(self) -> None:
        public_search_ep._search_rate_limiter = AIRateLimitService()
        self.fake_db, self.ids = _build_fixture()
        cat_repo = SupabasePublicCatalogueRepository(self.fake_db)  # type: ignore[arg-type]
        self.search_repo = SupabasePublicSearchRepository(cat_repo)
        app = FastAPI()
        app.state.public_catalogue_backend = cat_repo
        app.state.public_search_backend = self.search_repo
        register_exception_handlers(app, get_settings())
        app.include_router(api_v1_router, prefix="/api/v1")
        self.client = TestClient(app)

    def test_cross_variant_and_cross_offer_false_match_prevention(self) -> None:
        # Cross-variant trap: olive is 2200mm / ₹35k, beige is 1600mm / ₹22k.
        r1 = self.client.get("/api/v1/catalogue/search?color=olive&max_width_mm=1800&max_price=25000")
        self.assertEqual(r1.status_code, 200)
        self.assertEqual(r1.json()["pagination"]["total"], 0)

        # Valid same-variant match: beige + <=1800mm + <=₹25k + seating_capacity==2.
        r2 = self.client.get("/api/v1/catalogue/search?color=beige&max_width_mm=1800&max_price=25000&min_attr=seating_capacity:2&max_attr=seating_capacity:2")
        self.assertEqual(r2.status_code, 200)
        self.assertEqual(r2.json()["pagination"]["total"], 1)
        self.assertEqual(r2.json()["items"][0]["product"]["slug"], "sheesham-lounger-sofa")
        self.assertEqual(r2.json()["items"][0]["matched_variant_name"], "Beige Compact")

        # Unknown dimensions MUST NOT match numeric width filter (`charpai-side-table` excluded).
        r3 = self.client.get("/api/v1/catalogue/search?max_width_mm=1000")
        self.assertEqual(r3.json()["pagination"]["total"], 0)

        # Cross-offer trap on SAME variant: Alpha is ₹40k in_stock, Beta is ₹20k out_of_stock.
        r4 = self.client.get("/api/v1/catalogue/search?retailer=store-alpha&max_price=25000")
        slugs_r4 = {i["product"]["slug"] for i in r4.json()["items"]}
        self.assertNotIn("linen-teak-sofa-extended", slugs_r4)
        self.assertEqual(slugs_r4, {"teak-sofa", "sheesham-lounger-sofa"})
        r5 = self.client.get("/api/v1/catalogue/search?availability=in_stock&max_price=25000")
        slugs_r5 = {i["product"]["slug"] for i in r5.json()["items"]}
        self.assertNotIn("linen-teak-sofa-extended", slugs_r5)
        self.assertIn("teak-sofa", slugs_r5)
        self.assertIn("sheesham-lounger-sofa", slugs_r5)

    def test_search_relevance_unicode_suggestions_security_and_rate_limit(self) -> None:
        # Exact name ranks first ahead of description/partial matches; draft excluded!
        r = self.client.get("/api/v1/catalogue/search?q=Teak%20Sofa")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.headers.get("cache-control"), "private, no-store")
        slugs = [i["product"]["slug"] for i in r.json()["items"]]
        self.assertEqual(slugs, ["teak-sofa", "linen-teak-sofa-extended"])

        # Indian terminology preserved with NFKC normalization.
        ind = self.client.get("/api/v1/catalogue/search?q=Ｃｈａｒｐａｉ")  # fullwidth Unicode
        self.assertEqual([i["product"]["slug"] for i in ind.json()["items"]], ["charpai-side-table"])

        # Non-filterable internal attribute MUST be rejected.
        bad_attr = self.client.get("/api/v1/catalogue/search?attr=internal_margin:10")
        self.assertEqual(bad_attr.status_code, 400)

        # SQL injection / inverted range / over-long query rejected safely.
        sqli = self.client.get("/api/v1/catalogue/search?q=' OR 1=1;--")
        self.assertEqual(sqli.status_code, 200)
        self.assertEqual(sqli.json()["pagination"]["total"], 0)
        inv = self.client.get("/api/v1/catalogue/search?min_price=5000&max_price=1000")
        self.assertEqual(inv.status_code, 400)
        long_q = self.client.get(f"/api/v1/catalogue/search?q={'a' * 125}")
        self.assertIn(long_q.status_code, (400, 422))

        # Suggestions exclude drafts and include zero secrets.
        sug = self.client.get("/api/v1/catalogue/search/suggestions?q=Teak")
        self.assertEqual(sug.status_code, 200)
        labels = [i["label"] for i in sug.json()["items"]]
        self.assertIn("Teak Sofa", labels)
        self.assertNotIn("Teak Sofa Draft", labels)

        # Inherited dynamic category facets: selecting `sofas` inherits `frame_material` from `seating`.
        fac = self.client.get("/api/v1/catalogue/search/facets?category=sofas")
        self.assertEqual(fac.status_code, 200)
        attr_codes = {a["code"]: a for a in fac.json()["attributes"]}
        self.assertIn("frame_material", attr_codes)
        self.assertTrue(attr_codes["frame_material"]["is_inherited"])
        self.assertIn("seating_capacity", attr_codes)
        self.assertFalse(attr_codes["seating_capacity"]["is_inherited"])

        # Rate limiter returns 429 after burst limit.
        public_search_ep._search_rate_limiter = AIRateLimitService()
        last_status = 200
        for _ in range(95):
            resp = self.client.get("/api/v1/catalogue/search/suggestions?q=so")
            last_status = resp.status_code
            if last_status == 429:
                self.assertIn("retry-after", {k.lower() for k in resp.headers.keys()})
                break
        self.assertEqual(last_status, 429)

    def test_pdp_variants_fallback_notice_offers_and_related(self) -> None:
        # Draft stays 404.
        self.assertEqual(self.client.get("/api/v1/catalogue/products/teak-sofa-draft").status_code, 404)

        pdp = self.client.get("/api/v1/catalogue/products/sheesham-lounger-sofa")
        self.assertEqual(pdp.status_code, 200)
        raw = json.dumps(pdp.json())
        self.assertNotIn("SECRET_ADMIN_ONLY", raw)
        self.assertNotIn("storage_path", raw)
        body = pdp.json()
        variants = {v["variant_name"]: v for v in body["variants"]}
        # Olive variant uses its dedicated photo (no fallback notice).
        self.assertIsNone(variants["Olive Wide"]["image_fallback_notice"])
        # Beige variant falls back to canonical photo WITH explicit notice!
        self.assertIsNotNone(variants["Beige Compact"]["image_fallback_notice"])

        # Offer comparison strictly scoped to (variant, currency).
        offers_res = self.client.get("/api/v1/catalogue/products/teak-sofa/offers?currency=INR")
        self.assertEqual(offers_res.status_code, 200)
        offers = offers_res.json()["items"]
        self.assertEqual(len(offers), 2)
        self.assertTrue(offers[0]["is_lowest_observed_for_variant_currency"])
        self.assertFalse(offers[1]["is_lowest_observed_for_variant_currency"])
        self.assertIn("2 eligible offers", offers[0]["comparison_scope_note"])

        # Related products exclude self and draft, no AI claims.
        rel = self.client.get("/api/v1/catalogue/products/teak-sofa/related")
        self.assertEqual(rel.status_code, 200)
        rel_slugs = [i["slug"] for i in rel.json()["items"]]
        self.assertNotIn("teak-sofa", rel_slugs)
        self.assertNotIn("teak-sofa-draft", rel_slugs)
        self.assertIn("sheesham-lounger-sofa", rel_slugs)
        self.assertIn("Not personalized AI", rel.json()["selection_basis"])


if __name__ == "__main__":
    unittest.main()
