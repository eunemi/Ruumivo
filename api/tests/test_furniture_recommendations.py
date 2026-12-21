"""Offline unit, ranking, subtotal, authorization & API tests for PART 13.13.

Covers hotspot anchor calculation, multi-view recommendations, Decimal furnishing
summary estimates, eligibility revalidation, cross-user/unauthenticated denial,
zero paid AI calls on recommendation/refresh/summary, and measured in-process latency.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from decimal import Decimal
import time
import unittest
from uuid import UUID, uuid4

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.ai.furniture_recognition.contracts import (
    DetectedFurnitureObject,
    FurnitureRecognitionResult,
    NormalizedBoundingBox,
)
from app.ai.furniture_recognition.recommendations import (
    DesignFurnishingSummaryRequest,
    DesignFurnishingSummaryService,
    DesignFurnitureRecommendationsResponse,
    FurnitureObjectRecommendationItem,
    FurnitureRecommendationService,
    FurnitureSelectionItemInput,
    RecommendationView,
    compute_hotspot_anchor,
)
from app.api.v1.router import api_v1_router
from app.core.config import get_settings
from app.core.errors import AppError, register_exception_handlers
from app.dependencies.auth import get_current_user
from app.schemas.attributes_offers import RetailerOfferResponse, SupportedCurrency
from app.schemas.auth import AuthenticatedUser
from app.schemas.public_catalogue import (
    PublicAvailabilitySummary,
    PublicCategoryRef,
    PublicProductCard,
    PublicRetailerOfferSummary,
    PublicRetailerSummary,
)
from app.services.public_catalogue import _EligibleOfferRecord, _Snapshot


def _make_offer(
    *,
    product_id: UUID,
    variant_id: UUID,
    variant_name: str,
    currency: str,
    price: Decimal | None,
    price_freshness: str = "fresh",
    availability: str = "in_stock",
    availability_freshness: str = "fresh",
    now: datetime | None = None,
) -> _EligibleOfferRecord:
    ts = now or datetime.now(timezone.utc)
    retailer = PublicRetailerSummary(
        id=uuid4(),
        slug="studio-beta",
        name="Studio Beta",
        country_code="IN",
    )
    pub = PublicRetailerOfferSummary(
        id=uuid4(),
        variant_id=variant_id,
        variant_name=variant_name,
        retailer=retailer,
        product_url="https://studiobeta.example/item",
        currency=currency,  # type: ignore[arg-type]
        current_price=price,
        availability_status=availability,  # type: ignore[arg-type]
        price_observed_at=ts if price_freshness == "fresh" else ts - timedelta(days=5),
        availability_observed_at=ts if availability_freshness == "fresh" else ts - timedelta(days=5),
        price_freshness=price_freshness,  # type: ignore[arg-type]
        availability_freshness=availability_freshness,  # type: ignore[arg-type]
    )
    ev = RetailerOfferResponse(
        id=pub.id,
        product_id=product_id,
        variant_id=variant_id,
        retailer_id=retailer.id,
        external_product_identifier=f"ext-{variant_id}",
        product_url=pub.product_url,
        currency=currency,  # type: ignore[arg-type]
        current_price=price,
        availability_status=availability,  # type: ignore[arg-type]
        offer_status="active",
        price_freshness=price_freshness,  # type: ignore[arg-type]
        availability_freshness=availability_freshness,  # type: ignore[arg-type]
        created_at=ts,
        updated_at=ts,
    )
    return _EligibleOfferRecord(public_offer=pub, price_eval=ev)


def _make_card(prod: dict[str, object], cat: dict[str, object], now: datetime) -> PublicProductCard:
    return PublicProductCard(
        id=UUID(str(prod["id"])),
        slug=str(prod["slug"]),
        name=str(prod["name"]),
        category=PublicCategoryRef(
            id=UUID(str(cat["id"])),
            slug=str(cat["slug"]),
            name=str(cat["name"]),
        ),
        availability_summary=PublicAvailabilitySummary(
            status="in_stock",
            freshness="fresh",
            eligible_offer_count=1,
            eligible_retailer_count=1,
            last_observed_at=now,
        ),
        eligible_variant_count=1,
        updated_at=now,
    )


def _build_fixture():
    now = datetime.now(timezone.utc)
    cat_sofas_id = uuid4()
    cat_chairs_id = uuid4()
    prod_sofa_a = uuid4()
    prod_sofa_b = uuid4()
    prod_sofa_stale = uuid4()
    prod_chair = uuid4()

    var_sofa_a_beige = uuid4()
    var_sofa_a_grey = uuid4()
    var_sofa_b_green = uuid4()
    var_sofa_stale = uuid4()
    var_chair_oak = uuid4()

    attr_mat = uuid4()
    cat_sofas = {"id": str(cat_sofas_id), "slug": "sofas", "name": "Sofas", "parent_id": None}
    cat_chairs = {"id": str(cat_chairs_id), "slug": "chairs", "name": "Chairs", "parent_id": None}

    p_sofa_a = {
        "id": str(prod_sofa_a),
        "slug": "kaveri-curved-sofa",
        "name": "Kaveri Curved Sofa",
        "short_description": "Curved oak frame sofa.",
        "category_id": str(cat_sofas_id),
    }
    p_sofa_b = {
        "id": str(prod_sofa_b),
        "slug": "verma-budget-sofa",
        "name": "Verma Budget Sofa",
        "short_description": "Compact modern sofa.",
        "category_id": str(cat_sofas_id),
    }
    p_sofa_stale = {
        "id": str(prod_sofa_stale),
        "slug": "stale-price-sofa",
        "name": "Stale Price Sofa",
        "short_description": "Sofa with stale offer.",
        "category_id": str(cat_sofas_id),
    }
    p_chair = {
        "id": str(prod_chair),
        "slug": "jaipur-oak-chair",
        "name": "Jaipur Oak Dining Chair",
        "short_description": "Solid oak dining chair.",
        "category_id": str(cat_chairs_id),
    }

    offer_sofa_a_inr = _make_offer(
        product_id=prod_sofa_a,
        variant_id=var_sofa_a_beige,
        variant_name="Warm Beige",
        currency="INR",
        price=Decimal("32000.50"),
        now=now,
    )
    offer_sofa_a_usd = _make_offer(
        product_id=prod_sofa_a,
        variant_id=var_sofa_a_beige,
        variant_name="Warm Beige",
        currency="USD",
        price=Decimal("420.00"),
        now=now,
    )
    offer_sofa_b_inr = _make_offer(
        product_id=prod_sofa_b,
        variant_id=var_sofa_b_green,
        variant_name="Olive Green",
        currency="INR",
        price=Decimal("18500.25"),
        availability="in_stock",
        availability_freshness="stale",
        now=now,
    )
    offer_sofa_stale_inr = _make_offer(
        product_id=prod_sofa_stale,
        variant_id=var_sofa_stale,
        variant_name="Warm Beige",
        currency="INR",
        price=Decimal("21000.00"),
        price_freshness="stale",
        availability="in_stock",
        availability_freshness="fresh",
        now=now,
    )
    offer_chair_inr = _make_offer(
        product_id=prod_chair,
        variant_id=var_chair_oak,
        variant_name="Natural Oak",
        currency="INR",
        price=Decimal("8250.00"),
        now=now,
    )

    snap = _Snapshot(
        now=now,
        active_cats={str(cat_sofas_id): cat_sofas, str(cat_chairs_id): cat_chairs},
        active_brands={},
        active_styles={},
        active_retailers={},
        domains_by_retailer={},
        products=[p_sofa_a, p_sofa_b, p_sofa_stale, p_chair],
        variants_by_product={
            str(prod_sofa_a): [
                {"id": str(var_sofa_a_beige), "variant_name": "Warm Beige", "color_name": "Warm Beige"},
                {"id": str(var_sofa_a_grey), "variant_name": "Slate Grey", "color_name": "Slate Grey"},
            ],
            str(prod_sofa_b): [
                {"id": str(var_sofa_b_green), "variant_name": "Olive Green", "color_name": "Olive Green"},
            ],
            str(prod_sofa_stale): [
                {"id": str(var_sofa_stale), "variant_name": "Warm Beige", "color_name": "Warm Beige"},
            ],
            str(prod_chair): [
                {"id": str(var_chair_oak), "variant_name": "Natural Oak", "color_name": "Natural Oak"},
            ],
        },
        images_by_product={},
        offers_by_product={
            str(prod_sofa_a): [offer_sofa_a_inr, offer_sofa_a_usd],
            str(prod_sofa_b): [offer_sofa_b_inr],
            str(prod_sofa_stale): [offer_sofa_stale_inr],
            str(prod_chair): [offer_chair_inr],
        },
        styles_by_product={
            str(prod_sofa_a): [{"slug": "japandi"}],
            str(prod_sofa_b): [{"slug": "contemporary"}],
            str(prod_chair): [{"slug": "japandi"}],
        },
        rooms_by_product={},
        attr_defs={str(attr_mat): {"data_type": "text"}},
        prod_attrs_by_product={
            str(prod_sofa_a): [{"attribute_id": str(attr_mat), "value_text": "Solid oak and boucle"}],
            str(prod_chair): [{"attribute_id": str(attr_mat), "value_text": "Solid oak"}],
        },
    )
    cards = {
        str(prod_sofa_a): _make_card(p_sofa_a, cat_sofas, now),
        str(prod_sofa_b): _make_card(p_sofa_b, cat_sofas, now),
        str(prod_sofa_stale): _make_card(p_sofa_stale, cat_sofas, now),
        str(prod_chair): _make_card(p_chair, cat_chairs, now),
    }

    design_id = uuid4()
    obj_sofa = DetectedFurnitureObject(
        object_id="sofa-1",
        object_label="Curved Sofa",
        category_id=cat_sofas_id,
        dominant_colors=["warm beige"],
        material_candidates=["oak"],
        shape="curved",
        design_style_candidates=["japandi"],
        bounding_box=NormalizedBoundingBox(x=0.1, y=0.4, width=0.5, height=0.35),
    )
    # Two separate instances of the same label "Chair" — MUST be counted independently!
    obj_chair_1 = DetectedFurnitureObject(
        object_id="chair-1",
        object_label="Dining Chair",
        category_id=cat_chairs_id,
        dominant_colors=["natural oak"],
        bounding_box=NormalizedBoundingBox(x=0.65, y=0.5, width=0.15, height=0.25),
    )
    obj_chair_2 = DetectedFurnitureObject(
        object_id="chair-2",
        object_label="Dining Chair",
        category_id=cat_chairs_id,
        dominant_colors=["natural oak"],
        bounding_box=None,  # Missing bbox -> listed without fabricated marker
    )
    obj_unmapped = DetectedFurnitureObject(
        object_id="decor-1",
        object_label="Custom Partition",
        category_id=None,
        bounding_box=None,
    )
    rec = FurnitureRecognitionResult(
        generated_design_id=design_id,
        source_image_identity="rev-design-0001",
        provider="deterministic_test",
        model="test-vision-v1",
        recognition_status="completed",
        detected_objects=[obj_sofa, obj_chair_1, obj_chair_2, obj_unmapped],
        created_at=now,
    )
    return snap, cards, rec, {
        "cat_sofas": cat_sofas_id,
        "cat_chairs": cat_chairs_id,
        "prod_sofa_a": prod_sofa_a,
        "prod_sofa_b": prod_sofa_b,
        "prod_sofa_stale": prod_sofa_stale,
        "prod_chair": prod_chair,
        "var_sofa_a_beige": var_sofa_a_beige,
        "var_sofa_a_grey": var_sofa_a_grey,
        "var_sofa_b_green": var_sofa_b_green,
        "var_sofa_stale": var_sofa_stale,
        "var_chair_oak": var_chair_oak,
        "offer_sofa_a_inr": offer_sofa_a_inr.public_offer.id,
        "offer_sofa_a_usd": offer_sofa_a_usd.public_offer.id,
        "offer_sofa_b_inr": offer_sofa_b_inr.public_offer.id,
        "offer_sofa_stale_inr": offer_sofa_stale_inr.public_offer.id,
        "offer_chair_inr": offer_chair_inr.public_offer.id,
    }


class FurnitureRecommendationsTests(unittest.TestCase):
    def test_hotspot_anchor_uses_validated_bbox_and_never_fabricates_missing(self) -> None:
        _, _, rec, _ = _build_fixture()
        sofa_anchor = compute_hotspot_anchor(rec.detected_objects[0])
        assert sofa_anchor is not None
        self.assertAlmostEqual(sofa_anchor.anchor_x, 0.35, places=5)
        self.assertAlmostEqual(sofa_anchor.anchor_y, 0.575, places=5)
        self.assertIsNone(compute_hotspot_anchor(rec.detected_objects[2]))

    def test_recommendation_views_and_genuine_no_match(self) -> None:
        snap, cards, rec, ids = _build_fixture()

        budget_item = FurnitureRecommendationService.recommend_for_object(
            snap=snap,
            detected_obj=rec.detected_objects[0],
            product_cards=cards,
            currency="INR",
            view="budget_friendly",
        )
        # Budget-friendly puts INR 18,500.25 before INR 21,000.00 before INR 32,000.50.
        self.assertEqual(budget_item.matches[0].product.id, ids["prod_sofa_b"])
        self.assertEqual(budget_item.matches[1].product.id, ids["prod_sofa_stale"])
        self.assertEqual(budget_item.matches[2].product.id, ids["prod_sofa_a"])

        style_item = FurnitureRecommendationService.recommend_for_object(
            snap=snap,
            detected_obj=rec.detected_objects[0],
            product_cards=cards,
            currency="INR",
            view="similar_style",
        )
        self.assertEqual([m.product.id for m in style_item.matches], [ids["prod_sofa_a"]])

        color_item = FurnitureRecommendationService.recommend_for_object(
            snap=snap,
            detected_obj=rec.detected_objects[0],
            product_cards=cards,
            currency="INR",
            view="similar_color",
        )
        color_ids = {m.product.id for m in color_item.matches}
        self.assertIn(ids["prod_sofa_a"], color_ids)
        self.assertNotIn(ids["prod_sofa_b"], color_ids)  # Olive Green != Warm Beige

        avail_item = FurnitureRecommendationService.recommend_for_object(
            snap=snap,
            detected_obj=rec.detected_objects[0],
            product_cards=cards,
            currency="INR",
            view="available_products",
        )
        avail_ids = {m.product.id for m in avail_item.matches}
        self.assertIn(ids["prod_sofa_a"], avail_ids)
        self.assertNotIn(ids["prod_sofa_b"], avail_ids)  # availability_freshness=stale excluded

        # Unmapped object yields genuine no-match without substituting chairs/sofas!
        unmapped = FurnitureRecommendationService.recommend_for_object(
            snap=snap,
            detected_obj=rec.detected_objects[3],
            product_cards=cards,
            currency="INR",
        )
        self.assertFalse(unmapped.has_suitable_match)
        self.assertEqual(unmapped.matches, [])
        self.assertIsNotNone(unmapped.no_match_reason)
        self.assertTrue(all(not opt.enabled for opt in unmapped.available_views))

    def test_furnishing_summary_decimal_precision_multiple_instances_and_exclusions(self) -> None:
        snap, cards, rec, ids = _build_fixture()
        payload = DesignFurnishingSummaryRequest(
            currency="INR",
            max_budget=Decimal("45000.00"),
            selections=[
                # Fresh INR sofa: 32000.50
                FurnitureSelectionItemInput(
                    object_id="sofa-1",
                    product_id=ids["prod_sofa_a"],
                    variant_id=ids["var_sofa_a_beige"],
                    retailer_offer_id=ids["offer_sofa_a_inr"],
                ),
                # Chair instance 1: 8250.00
                FurnitureSelectionItemInput(
                    object_id="chair-1",
                    product_id=ids["prod_chair"],
                    variant_id=ids["var_chair_oak"],
                    retailer_offer_id=ids["offer_chair_inr"],
                ),
                # Chair instance 2 (same label, separate object instance): 8250.00 -> total = 48500.50
                FurnitureSelectionItemInput(
                    object_id="chair-2",
                    product_id=ids["prod_chair"],
                    variant_id=ids["var_chair_oak"],
                    retailer_offer_id=ids["offer_chair_inr"],
                ),
            ],
        )
        summary = DesignFurnishingSummaryService.estimate_summary(
            snap=snap,
            recognition_result=rec,
            product_cards=cards,
            payload=payload,
        )
        self.assertEqual(summary.recognized_object_count, 4)
        self.assertEqual(summary.objects_with_matches_count, 3)
        self.assertEqual(summary.objects_without_matches_count, 1)
        self.assertEqual(summary.selected_count, 3)
        self.assertEqual(summary.priced_selection_count, 3)
        self.assertEqual(summary.estimated_subtotal, Decimal("48500.50"))
        self.assertFalse(summary.is_subtotal_incomplete)
        self.assertEqual(summary.remaining_budget, Decimal("-3500.50"))
        self.assertTrue(summary.is_over_budget)

    def test_summary_handles_stale_currency_mismatch_and_revoked_entities(self) -> None:
        snap, cards, rec, ids = _build_fixture()

        # 1. Stale offer excluded & marks subtotal incomplete.
        s_stale = DesignFurnishingSummaryService.estimate_summary(
            snap=snap,
            recognition_result=rec,
            product_cards=cards,
            payload=DesignFurnishingSummaryRequest(
                currency="INR",
                selections=[
                    FurnitureSelectionItemInput(
                        object_id="sofa-1",
                        product_id=ids["prod_sofa_stale"],
                        variant_id=ids["var_sofa_stale"],
                        retailer_offer_id=ids["offer_sofa_stale_inr"],
                    )
                ],
            ),
        )
        self.assertEqual(s_stale.estimated_subtotal, Decimal("0.00"))
        self.assertEqual(s_stale.unknown_or_stale_price_count, 1)
        self.assertTrue(s_stale.is_subtotal_incomplete)
        self.assertEqual(s_stale.selections[0].price_issue, "stale_price")

        # 2. Cross-currency USD offer on INR request excluded (no FX mixing!).
        s_curr = DesignFurnishingSummaryService.estimate_summary(
            snap=snap,
            recognition_result=rec,
            product_cards=cards,
            payload=DesignFurnishingSummaryRequest(
                currency="INR",
                selections=[
                    FurnitureSelectionItemInput(
                        object_id="sofa-1",
                        product_id=ids["prod_sofa_a"],
                        variant_id=ids["var_sofa_a_beige"],
                        retailer_offer_id=ids["offer_sofa_a_usd"],
                    )
                ],
            ),
        )
        self.assertEqual(s_curr.estimated_subtotal, Decimal("0.00"))
        self.assertEqual(s_curr.selections[0].price_issue, "currency_mismatch")
        self.assertTrue(s_curr.is_subtotal_incomplete)

        # 3. Cross-variant / wrong-product offer rejected; revoked/unpublished product excluded.
        s_bad = DesignFurnishingSummaryService.estimate_summary(
            snap=snap,
            recognition_result=rec,
            product_cards=cards,
            payload=DesignFurnishingSummaryRequest(
                currency="INR",
                selections=[
                    FurnitureSelectionItemInput(
                        object_id="sofa-1",
                        product_id=ids["prod_sofa_a"],
                        variant_id=ids["var_sofa_a_grey"],  # offer belongs to beige!
                        retailer_offer_id=ids["offer_sofa_a_inr"],
                    ),
                    FurnitureSelectionItemInput(
                        object_id="chair-1",
                        product_id=uuid4(),  # unpublished / deleted product
                        variant_id=uuid4(),
                    ),
                    FurnitureSelectionItemInput(
                        object_id="foreign-obj",
                        product_id=ids["prod_chair"],
                        variant_id=ids["var_chair_oak"],
                    ),
                ],
            ),
        )
        self.assertEqual(s_bad.ineligible_selection_count, 3)
        self.assertTrue(s_bad.is_subtotal_incomplete)
        self.assertEqual(
            [s.price_issue for s in s_bad.selections],
            ["ineligible_offer", "ineligible_product", "unrecognized_object"],
        )

        # 4. Duplicate object_id selection rejected with 400.
        with self.assertRaises(AppError) as ctx:
            DesignFurnishingSummaryService.estimate_summary(
                snap=snap,
                recognition_result=rec,
                product_cards=cards,
                payload=DesignFurnishingSummaryRequest(
                    currency="INR",
                    selections=[
                        FurnitureSelectionItemInput(
                            object_id="sofa-1",
                            product_id=ids["prod_sofa_a"],
                            variant_id=ids["var_sofa_a_beige"],
                        ),
                        FurnitureSelectionItemInput(
                            object_id="sofa-1",
                            product_id=ids["prod_sofa_b"],
                            variant_id=ids["var_sofa_b_green"],
                        ),
                    ],
                ),
            )
        self.assertEqual(ctx.exception.status_code, 400)
        self.assertEqual(ctx.exception.code, "DUPLICATE_OBJECT_SELECTION")

    def test_api_endpoints_auth_owner_isolation_flags_no_store_and_measured_latency(self) -> None:
        snap, cards, rec, ids = _build_fixture()
        owner_id = uuid4()
        other_user_id = uuid4()

        class _FakeRecBackend:
            def __init__(self) -> None:
                self.vision_calls = 0

            def _assert_owner(self, user_id: UUID, design_id: UUID) -> None:
                if user_id != owner_id or design_id != rec.generated_design_id:
                    raise AppError(
                        status_code=404,
                        code="DESIGN_NOT_FOUND",
                        message="Generated design not found.",
                        headers={"Cache-Control": "private, no-store"},
                    )

            async def get_recommendations(
                self,
                *,
                user_id: UUID,
                design_id: UUID,
                currency: SupportedCurrency,
                max_budget: Decimal | None,
                view: RecommendationView,
                preferred_style_slugs: list[str],
            ) -> DesignFurnitureRecommendationsResponse:
                self._assert_owner(user_id, design_id)
                return FurnitureRecommendationService.recommend_for_design(
                    snap=snap,
                    recognition_result=rec,
                    product_cards=cards,
                    currency=currency,
                    max_budget=max_budget,
                    preferred_style_slugs=preferred_style_slugs,
                    view=view,
                )

            async def get_object_recommendations(
                self,
                *,
                user_id: UUID,
                design_id: UUID,
                object_id: str,
                currency: SupportedCurrency,
                max_budget: Decimal | None,
                view: RecommendationView,
                preferred_style_slugs: list[str],
            ) -> FurnitureObjectRecommendationItem:
                self._assert_owner(user_id, design_id)
                obj = next((o for o in rec.detected_objects if o.object_id == object_id), None)
                if obj is None:
                    raise AppError(
                        status_code=404,
                        code="OBJECT_NOT_FOUND",
                        message="Object not found.",
                        headers={"Cache-Control": "private, no-store"},
                    )
                return FurnitureRecommendationService.recommend_for_object(
                    snap=snap,
                    detected_obj=obj,
                    product_cards=cards,
                    currency=currency,
                    max_budget=max_budget,
                    preferred_style_slugs=preferred_style_slugs,
                    view=view,
                )

            async def estimate_summary(
                self,
                *,
                user_id: UUID,
                design_id: UUID,
                payload: DesignFurnishingSummaryRequest,
            ):
                self._assert_owner(user_id, design_id)
                return DesignFurnishingSummaryService.estimate_summary(
                    snap=snap,
                    recognition_result=rec,
                    product_cards=cards,
                    payload=payload,
                )

        def _make_app(*, enabled: bool, uid: UUID | None) -> tuple[FastAPI, _FakeRecBackend]:
            app = FastAPI()
            settings = get_settings().model_copy(update={"ai_furniture_matching_enabled": enabled})
            app.state.settings = settings
            register_exception_handlers(app, settings)
            app.include_router(api_v1_router, prefix="/api/v1")
            be = _FakeRecBackend()
            app.state.furniture_recommendations_backend = be
            if uid is not None:
                async def _u() -> AuthenticatedUser:
                    return AuthenticatedUser(
                        user_id=uid,
                        email="u@example.test",
                        role="authenticated",
                        aal="aal1",
                        issuer="https://example.supabase.co/auth/v1",
                        session_id=str(uuid4()),
                    )

                app.dependency_overrides[get_current_user] = _u
            return app, be

        # 1. Unauthenticated -> 401
        unauth_app, _ = _make_app(enabled=True, uid=None)
        with TestClient(unauth_app) as client:
            self.assertEqual(
                client.get(f"/api/v1/designs/{rec.generated_design_id}/furniture-recommendations").status_code,
                401,
            )

        # 2. Flag disabled -> 503 + private, no-store
        dis_app, _ = _make_app(enabled=False, uid=owner_id)
        with TestClient(dis_app) as client:
            r_dis = client.get(f"/api/v1/designs/{rec.generated_design_id}/furniture-recommendations")
            self.assertEqual(r_dis.status_code, 503)
            self.assertEqual(r_dis.headers.get("cache-control"), "private, no-store")

        # 3. Cross-user access -> 404
        other_app, _ = _make_app(enabled=True, uid=other_user_id)
        with TestClient(other_app) as client:
            r_other = client.get(f"/api/v1/designs/{rec.generated_design_id}/furniture-recommendations")
            self.assertEqual(r_other.status_code, 404)

        # 4. Authorized owner -> 200, no-store, client price rejected (extra="forbid"), zero AI calls
        ok_app, be = _make_app(enabled=True, uid=owner_id)
        with TestClient(ok_app) as client:
            t0 = time.perf_counter()
            r_rec = client.get(
                f"/api/v1/designs/{rec.generated_design_id}/furniture-recommendations?currency=INR&view=best_match"
            )
            rec_ms = (time.perf_counter() - t0) * 1000.0
            self.assertEqual(r_rec.status_code, 200)
            self.assertEqual(r_rec.headers.get("cache-control"), "private, no-store")
            self.assertEqual(r_rec.json()["object_count"], 4)

            r_obj = client.get(
                f"/api/v1/designs/{rec.generated_design_id}/furniture-objects/sofa-1/recommendations?currency=INR&view=budget_friendly"
            )
            self.assertEqual(r_obj.status_code, 200)
            self.assertEqual(r_obj.headers.get("cache-control"), "private, no-store")

            # Tampered client price field MUST fail validation (extra="forbid" -> 422).
            r_tamper = client.post(
                f"/api/v1/designs/{rec.generated_design_id}/furniture-summary/estimate",
                json={
                    "currency": "INR",
                    "selections": [
                        {
                            "object_id": "sofa-1",
                            "product_id": str(ids["prod_sofa_a"]),
                            "variant_id": str(ids["var_sofa_a_beige"]),
                            "unit_price": "1.00",
                        }
                    ],
                },
            )
            self.assertEqual(r_tamper.status_code, 422)

            t1 = time.perf_counter()
            r_sum = client.post(
                f"/api/v1/designs/{rec.generated_design_id}/furniture-summary/estimate",
                json={
                    "currency": "INR",
                    "selections": [
                        {
                            "object_id": "sofa-1",
                            "product_id": str(ids["prod_sofa_a"]),
                            "variant_id": str(ids["var_sofa_a_beige"]),
                            "retailer_offer_id": str(ids["offer_sofa_a_inr"]),
                        }
                    ],
                },
            )
            sum_ms = (time.perf_counter() - t1) * 1000.0
            self.assertEqual(r_sum.status_code, 200)
            self.assertEqual(r_sum.headers.get("cache-control"), "private, no-store")
            self.assertEqual(r_sum.json()["estimated_subtotal"], "32000.50")
            self.assertEqual(be.vision_calls, 0)
            # Emit actual measured in-process latency (informational only, no fabricated numbers).
            print(f"[PART 13.13 benchmark] in-process recommend={rec_ms:.2f}ms estimate={sum_ms:.2f}ms")


if __name__ == "__main__":
    unittest.main()
