"""Offline unit & static SQL hygiene tests for PART 13.1 Furniture Catalogue."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
import re
import unittest
from uuid import uuid4

from pydantic import ValidationError

from app.schemas.catalogue import (
    FurnitureAttributeDefinitionRecord,
    FurnitureAttributeValuePayload,
    FurnitureBrandAdminCreate,
    FurnitureCategoryAdminCreate,
    FurnitureProductAdminCreate,
    FurnitureProductImageRecord,
    FurnitureProductRecord,
    FurnitureProductVariantAdminCreate,
    FurnitureRetailerAdminCreate,
    FurnitureRetailerOfferAdminCreate,
    OfferFreshnessPolicy,
    ProductRoomTypeAssociation,
    PublicFurnitureBrandResponse,
    PublicFurnitureImageResponse,
    PublicFurnitureOfferResponse,
    PublicFurnitureProductResponse,
    PublicFurnitureRetailerResponse,
    PublicFurnitureVariantResponse,
    evaluate_offer_freshness,
    validate_retailer_destination_url,
    validate_safe_https_url,
    validate_typed_attribute_value,
)
from app.schemas.rooms import ROOM_TYPES

REPO_ROOT = Path(__file__).resolve().parents[2]
MIGRATION_PATH = REPO_ROOT / "supabase/migrations/20261219000400_furniture_catalogue_schema.sql"
SEED_PATH = REPO_ROOT / "supabase/seeds/furniture_taxonomy_seed.sql"
SQL_TEST_PATH = REPO_ROOT / "supabase/tests/furniture_catalogue_verification.sql"


class CatalogueSqlHygieneTests(unittest.TestCase):
    def setUp(self) -> None:
        self.migration = MIGRATION_PATH.read_text(encoding="utf-8")
        self.seed = SEED_PATH.read_text(encoding="utf-8")
        self.sql_test = SQL_TEST_PATH.read_text(encoding="utf-8")

    def test_all_13_tables_have_rls_enabled_and_revoked_privileges(self) -> None:
        tables = (
            "furniture_categories",
            "furniture_brands",
            "furniture_retailers",
            "furniture_products",
            "furniture_product_variants",
            "furniture_product_images",
            "furniture_attribute_definitions",
            "furniture_category_attributes",
            "furniture_product_attribute_values",
            "furniture_variant_attribute_values",
            "furniture_product_styles",
            "furniture_product_room_types",
            "furniture_retailer_offers",
        )
        for tbl in tables:
            self.assertIn(f"CREATE TABLE public.{tbl}", self.migration)
            self.assertIn(f"ALTER TABLE public.{tbl} ENABLE ROW LEVEL SECURITY;", self.migration)
        self.assertNotIn("GRANT INSERT", self.migration)
        self.assertNotIn("GRANT UPDATE", self.migration)
        self.assertNotIn("GRANT DELETE", self.migration)
        self.assertNotIn("GRANT ALL", self.migration)

    def test_no_unapproved_extensions_buckets_or_fictional_products(self) -> None:
        sql_no_comments = "\n".join(
            line for line in self.migration.splitlines() if not line.lstrip().startswith("--")
        ).lower()
        seed_no_comments = "\n".join(
            line for line in self.seed.splitlines() if not line.lstrip().startswith("--")
        ).lower()
        for forbidden in ("create extension", "pgvector", "pg_trgm", "storage.buckets", "public = true"):
            self.assertNotIn(forbidden, sql_no_comments)
        for fictional in ("luna-fabric-sofa", "terra-oak-coffee-table", "aura-floor-lamp"):
            self.assertNotIn(fictional, sql_no_comments)
            self.assertNotIn(fictional, seed_no_comments)
        for retailer in ("ikea", "amazon", "pepperfry", "urban ladder"):
            self.assertNotIn(retailer, seed_no_comments)

    def test_all_11_proposed_top_level_categories_seeded_separately(self) -> None:
        expected_slugs = (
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
        )
        for slug in expected_slugs:
            self.assertIn(f"'{slug}'", self.seed)

    def test_room_type_taxonomy_matches_canonical_backend_rooms(self) -> None:
        for room_type in ROOM_TYPES:
            self.assertIn(f"'{room_type}'", self.migration)

    def test_security_invoker_views_and_cycle_lock_and_composite_fk(self) -> None:
        self.assertIn("pg_catalog.pg_advisory_xact_lock", self.migration)
        self.assertIn("FOREIGN KEY (variant_id, product_id)", self.migration)
        self.assertEqual(self.migration.count("WITH (security_invoker = true) AS"), 6)
        # Ensure public_catalogue_images does not filter on ungranted is_public_eligible under security_invoker.
        match = re.search(
            r"CREATE VIEW public\.public_catalogue_images[\s\S]*?;",
            self.migration,
        )
        self.assertIsNotNone(match)
        assert match is not None
        self.assertNotIn("is_public_eligible", match.group(0))
        self.assertIn("ROLLBACK;", self.sql_test)

    def test_all_sql_functions_lock_search_path(self) -> None:
        func_blocks = re.findall(r"CREATE OR REPLACE FUNCTION[\s\S]*?AS \$\$", self.migration)
        self.assertGreaterEqual(len(func_blocks), 7)
        for block in func_blocks:
            self.assertIn("SET search_path = ''", block)


class CataloguePydanticContractTests(unittest.TestCase):
    def test_public_response_models_exclude_internal_fields_and_forbid_extras(self) -> None:
        forbidden_by_model = {
            PublicFurnitureBrandResponse: {"verification_status", "source_reference", "last_verified_at"},
            PublicFurnitureRetailerResponse: {"approved_hosts"},
            PublicFurnitureProductResponse: {
                "spec_source_reference",
                "spec_verification_status",
                "last_verified_at",
                "internal_notes",
                "publication_status",
            },
            PublicFurnitureVariantResponse: {"is_active"},
            PublicFurnitureImageResponse: {"rights_status", "source_reference", "is_public_eligible"},
            PublicFurnitureOfferResponse: {
                "external_product_identifier",
                "price_source_reference",
                "availability_source_reference",
                "last_verified_at",
                "offer_status",
            },
        }
        for model_cls, forbidden in forbidden_by_model.items():
            overlap = forbidden.intersection(model_cls.model_fields.keys())
            self.assertEqual(overlap, set(), f"{model_cls.__name__} leaked internal fields: {overlap}")
            self.assertEqual(model_cls.model_config.get("extra"), "forbid")

    def test_slug_category_brand_retailer_and_extra_forbid(self) -> None:
        cat = FurnitureCategoryAdminCreate(name="  Sofas  ", slug="sofas-and-seating")
        self.assertEqual(cat.name, "Sofas")
        with self.assertRaises(ValidationError):
            FurnitureCategoryAdminCreate(name="Bad", slug="Bad Slug")
        with self.assertRaises(ValidationError):
            FurnitureCategoryAdminCreate(name="Bad", slug="valid-slug", unexpected="x")  # type: ignore[call-arg]

        brand = FurnitureBrandAdminCreate(name="Synth Co", slug="synth-co", country_code="in")
        self.assertEqual(brand.country_code, "IN")
        with self.assertRaises(ValidationError):
            FurnitureBrandAdminCreate(name="Synth Co", slug="synth-co", country_code="IND")

        retailer = FurnitureRetailerAdminCreate(
            name="Synth Merchant",
            slug="synth-merchant",
            approved_hosts=["shop.example.test"],
        )
        self.assertEqual(retailer.approved_hosts, ["shop.example.test"])
        with self.assertRaises(ValidationError):
            FurnitureRetailerAdminCreate(
                name="Bad",
                slug="bad-merchant",
                approved_hosts=["localhost"],
            )

    def test_product_publication_lifecycle_and_variant_dimensions(self) -> None:
        now = datetime.now(timezone.utc)
        with self.assertRaises(ValidationError):
            FurnitureProductRecord(
                id=uuid4(),
                category_id=uuid4(),
                name="Draft",
                slug="draft-prod",
                publication_status="published",
                spec_verification_status="unverified",
                created_at=now,
                updated_at=now,
                published_at=None,
            )
        with self.assertRaises(ValidationError):
            FurnitureProductRecord(
                id=uuid4(),
                category_id=uuid4(),
                name="Draft",
                slug="draft-prod",
                publication_status="draft",
                spec_verification_status="unverified",
                created_at=now,
                updated_at=now,
                archived_at=now,
            )
        # Unknown dimensions stay None; zero is strictly rejected.
        ok_var = FurnitureProductVariantAdminCreate(
            product_id=uuid4(),
            sku="SYNTH-001",
            variant_name="Default",
            is_default=True,
            width_mm=None,
            depth_mm=None,
            height_mm=None,
            weight_grams=None,
            color_hex="#465442",
        )
        self.assertIsNone(ok_var.width_mm)
        for bad_kwarg in ({"width_mm": 0}, {"depth_mm": -10}, {"height_mm": 60000}, {"weight_grams": 0}):
            with self.assertRaises(ValidationError):
                FurnitureProductVariantAdminCreate(
                    product_id=uuid4(),
                    sku="SYNTH-002",
                    variant_name="Bad",
                    **bad_kwarg,
                )
        with self.assertRaises(ValidationError):
            FurnitureProductVariantAdminCreate(
                product_id=uuid4(),
                sku="SYNTH-003",
                variant_name="Bad Hex",
                color_hex="olive",
            )
        with self.assertRaises(ValidationError):
            FurnitureProductAdminCreate(
                category_id=uuid4(),
                name="OK",
                slug="ok-prod",
                publication_status="draft",
                is_admin=True,  # type: ignore[call-arg]
            )

    def test_image_rights_gate_and_relative_storage_path(self) -> None:
        now = datetime.now(timezone.utc)
        with self.assertRaises(ValidationError):
            FurnitureProductImageRecord(
                id=uuid4(),
                product_id=uuid4(),
                storage_path="catalogue/synth.jpg",
                alt_text="Synthetic image",
                image_role="primary",
                sort_order=0,
                rights_status="pending_verification",
                is_public_eligible=True,
                created_at=now,
                updated_at=now,
            )
        for bad_path in ("../escape.jpg", "/abs.jpg", "https://example.test/a.jpg", "a\\b.jpg"):
            with self.assertRaises(ValidationError):
                FurnitureProductImageRecord(
                    id=uuid4(),
                    product_id=uuid4(),
                    storage_path=bad_path,
                    alt_text="Bad path",
                    image_role="gallery",
                    sort_order=0,
                    rights_status="owned",
                    is_public_eligible=False,
                    created_at=now,
                    updated_at=now,
                )

    def test_https_destination_url_validation_and_host_allowlist(self) -> None:
        self.assertEqual(
            validate_retailer_destination_url("https://shop.example.test/item/1", ["example.test"]),
            "https://shop.example.test/item/1",
        )
        for bad_url in (
            "http://shop.example.test/item/1",
            "javascript:alert(1)",
            "https://user:pass@shop.example.test/item/1",
            "https://shop.example.test:8443/item/1",
            "https://127.0.0.1/item/1",
            "https://[::1]/item/1",
            "https://localhost/item/1",
            "https://app.internal/item/1",
            "https://shop.example.test/bad path",
        ):
            with self.assertRaises(ValueError, msg=bad_url):
                validate_safe_https_url(bad_url)
        with self.assertRaises(ValueError):
            validate_retailer_destination_url("https://evil.example.org/item/1", ["example.test"])
        with self.assertRaises(ValueError):
            validate_retailer_destination_url("https://notexample.test/item/1", ["example.test"])

    def test_offer_monetary_currency_and_freshness_validation(self) -> None:
        now = datetime.now(timezone.utc)
        offer = FurnitureRetailerOfferAdminCreate(
            variant_id=uuid4(),
            retailer_id=uuid4(),
            external_product_identifier="SYNTH-LISTING-1",
            product_url="https://shop.example.test/p/1",
            currency="inr",
            current_price=Decimal("12999.50"),
            price_observed_at=now,
        )
        self.assertEqual(offer.currency, "INR")
        self.assertEqual(offer.current_price, Decimal("12999.50"))

        # Rejects float, bool, negative, >2 decimals, missing observed_at, unlinked reference_price_type.
        for bad_price in (1299.5, True, Decimal("-1.00"), Decimal("10.123")):
            with self.assertRaises(ValidationError):
                FurnitureRetailerOfferAdminCreate(
                    variant_id=uuid4(),
                    retailer_id=uuid4(),
                    external_product_identifier="SYNTH-BAD",
                    product_url="https://shop.example.test/p/2",
                    current_price=bad_price,  # type: ignore[arg-type]
                    price_observed_at=now,
                )
        with self.assertRaises(ValidationError):
            FurnitureRetailerOfferAdminCreate(
                variant_id=uuid4(),
                retailer_id=uuid4(),
                external_product_identifier="SYNTH-NO-TS",
                product_url="https://shop.example.test/p/3",
                current_price=Decimal("100.00"),
                price_observed_at=None,
            )
        with self.assertRaises(ValidationError):
            FurnitureRetailerOfferAdminCreate(
                variant_id=uuid4(),
                retailer_id=uuid4(),
                external_product_identifier="SYNTH-REF-TYPE",
                product_url="https://shop.example.test/p/4",
                reference_price=None,
                reference_price_type="mrp_verified",
            )

        policy = OfferFreshnessPolicy(price_max_age_hours=24, availability_max_age_hours=12)
        stale = evaluate_offer_freshness(
            price_observed_at=now - timedelta(hours=30),
            availability_observed_at=None,
            policy=policy,
            now=now,
        )
        self.assertTrue(stale.is_price_stale)
        self.assertTrue(stale.is_availability_stale)
        fresh = evaluate_offer_freshness(
            price_observed_at=now - timedelta(hours=2),
            availability_observed_at=now - timedelta(hours=1),
            policy=policy,
            now=now,
        )
        self.assertFalse(fresh.is_price_stale)
        self.assertFalse(fresh.is_availability_stale)

    def test_typed_attribute_definition_and_value_validation(self) -> None:
        now = datetime.now(timezone.utc)
        attr_multi = FurnitureAttributeDefinitionRecord(
            id=uuid4(),
            code="color_family",
            name="Color Family",
            data_type="multi_enum",
            scope="variant",
            allowed_options=["neutral", "green", "brown"],
            created_at=now,
            updated_at=now,
        )
        attr_int = FurnitureAttributeDefinitionRecord(
            id=uuid4(),
            code="seating_capacity",
            name="Seating Capacity",
            data_type="integer",
            scope="both",
            validation_rules={"min": 1, "max": 12},
            created_at=now,
            updated_at=now,
        )
        # Valid values
        validate_typed_attribute_value(
            attr_multi,
            FurnitureAttributeValuePayload(attribute_id=attr_multi.id, value_multi_enum=["neutral", "green"]),
            target_scope="variant",
        )
        validate_typed_attribute_value(
            attr_int,
            FurnitureAttributeValuePayload(attribute_id=attr_int.id, value_integer=3),
            target_scope="product",
        )
        # Reject wrong scope, duplicates, unknown option, out-of-range, 0 or 2 columns set
        with self.assertRaises(ValueError):
            validate_typed_attribute_value(
                attr_multi,
                FurnitureAttributeValuePayload(attribute_id=attr_multi.id, value_multi_enum=["neutral"]),
                target_scope="product",
            )
        with self.assertRaises(ValueError):
            validate_typed_attribute_value(
                attr_multi,
                FurnitureAttributeValuePayload(attribute_id=attr_multi.id, value_multi_enum=["neutral", "neutral"]),
                target_scope="variant",
            )
        with self.assertRaises(ValueError):
            validate_typed_attribute_value(
                attr_int,
                FurnitureAttributeValuePayload(attribute_id=attr_int.id, value_integer=15),
                target_scope="product",
            )
        with self.assertRaises(ValidationError):
            FurnitureAttributeValuePayload(attribute_id=uuid4())
        with self.assertRaises(ValidationError):
            FurnitureAttributeValuePayload(attribute_id=uuid4(), value_text="a", value_integer=1)

    def test_room_type_association_reuses_canonical_taxonomy(self) -> None:
        assoc = ProductRoomTypeAssociation(product_id=uuid4(), room_type="living_room")
        self.assertEqual(assoc.room_type, "living_room")
        with self.assertRaises(ValidationError):
            ProductRoomTypeAssociation(product_id=uuid4(), room_type="attic")  # type: ignore[arg-type]


if __name__ == "__main__":
    unittest.main()
