"""Offline unit, ranking, privacy & API tests for AI Furniture Recognition & Catalogue Matching (PART 13.12)."""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone
from decimal import Decimal
import unittest
from uuid import UUID, uuid4

from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.ai.furniture_recognition.contracts import (
    DetectedFurnitureObject,
    FurnitureMatchesRefreshRequest,
    FurnitureObjectMatchesResponse,
    FurnitureRecognitionRequest,
    FurnitureRecognitionRunResponse,
    NormalizedBoundingBox,
)
from app.ai.furniture_recognition.services import (
    CatalogueCandidateService,
    FurnitureMatchingService,
    FurnitureMatchRankingService,
    FurnitureObjectNormalizer,
    FurnitureRecognitionOrchestrator,
    FurnitureRecognitionService,
)
from app.ai.furniture_recognition.visual_similarity import (
    DisabledVisualSimilarityService,
    VisualSimilarityNotApprovedError,
)
from app.api.v1.router import api_v1_router
from app.core.config import Settings, get_settings
from app.core.errors import UnsupportedJobTypeError, register_exception_handlers
from app.dependencies.auth import get_current_user
from app.jobs.lifecycle import PermanentTaskError
from app.jobs.registry import TASK_REGISTRY, resolve_registered_task
from app.jobs.tasks.recognize_design_furniture import (
    run_recognize_furniture_task,
    validate_recognize_furniture_payload,
)
from app.schemas.attributes_offers import RetailerOfferResponse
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
    variant_id: UUID,
    variant_name: str,
    currency: str,
    price: Decimal | None,
    freshness: str = "fresh",
    availability: str = "in_stock",
    now: datetime | None = None,
) -> _EligibleOfferRecord:
    ts = now or datetime.now(timezone.utc)
    retailer = PublicRetailerSummary(
        id=uuid4(),
        slug="studio-alpha",
        name="Studio Alpha",
        country_code="IN",
    )
    pub_offer = PublicRetailerOfferSummary(
        id=uuid4(),
        variant_id=variant_id,
        variant_name=variant_name,
        retailer=retailer,
        product_url="https://studioalpha.example/item",
        currency=currency,  # type: ignore[arg-type]
        current_price=price,
        availability_status=availability,  # type: ignore[arg-type]
        price_observed_at=ts,
        availability_observed_at=ts,
        price_freshness=freshness,  # type: ignore[arg-type]
        availability_freshness=freshness,  # type: ignore[arg-type]
    )
    price_eval = RetailerOfferResponse(
        id=pub_offer.id,
        product_id=uuid4(),
        variant_id=variant_id,
        retailer_id=retailer.id,
        external_product_identifier=f"ext-{variant_id}",
        product_url=pub_offer.product_url,
        currency=currency,  # type: ignore[arg-type]
        current_price=price,
        availability_status=availability,  # type: ignore[arg-type]
        offer_status="active",
        price_freshness=freshness,  # type: ignore[arg-type]
        availability_freshness=freshness,  # type: ignore[arg-type]
        created_at=ts,
        updated_at=ts,
    )
    return _EligibleOfferRecord(public_offer=pub_offer, price_eval=price_eval)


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


def _build_snapshot_fixture() -> tuple[_Snapshot, dict[str, UUID], dict[str, PublicProductCard]]:
    now = datetime.now(timezone.utc)
    cat_sofas_id = uuid4()
    cat_sectionals_id = uuid4()
    cat_tables_id = uuid4()
    prod_match_id = uuid4()
    prod_sparse_id = uuid4()
    prod_expensive_id = uuid4()
    prod_table_id = uuid4()
    var_match_walnut_id = uuid4()
    var_match_grey_id = uuid4()
    var_sparse_id = uuid4()
    var_expensive_id = uuid4()
    var_table_id = uuid4()
    attr_mat_id = uuid4()
    attr_fin_id = uuid4()

    cat_sofas = {"id": str(cat_sofas_id), "slug": "sofas", "name": "Sofas", "parent_id": None}
    cat_sectionals = {
        "id": str(cat_sectionals_id),
        "slug": "sectional-sofas",
        "name": "Sectional Sofas",
        "parent_id": str(cat_sofas_id),
    }
    cat_tables = {"id": str(cat_tables_id), "slug": "tables", "name": "Tables", "parent_id": None}

    prod_match = {
        "id": str(prod_match_id),
        "slug": "kaveri-curved-sofa",
        "name": "Kaveri Curved Oak Sofa",
        "short_description": "Three-seater curved silhouette sofa.",
        "category_id": str(cat_sectionals_id),
    }
    prod_sparse = {
        "id": str(prod_sparse_id),
        "slug": "minimal-bench-sofa",
        "name": "Minimal Bench Sofa",
        "short_description": "",
        "category_id": str(cat_sofas_id),
    }
    prod_expensive = {
        "id": str(prod_expensive_id),
        "slug": "grand-curved-walnut-sofa",
        "name": "Grand Curved Walnut Sofa",
        "short_description": "Large curved sofa.",
        "category_id": str(cat_sofas_id),
    }
    prod_table = {
        "id": str(prod_table_id),
        "slug": "round-teak-table",
        "name": "Round Teak Coffee Table",
        "short_description": "Low round table.",
        "category_id": str(cat_tables_id),
    }

    snap = _Snapshot(
        now=now,
        active_cats={
            str(cat_sofas_id): cat_sofas,
            str(cat_sectionals_id): cat_sectionals,
            str(cat_tables_id): cat_tables,
        },
        active_brands={},
        active_styles={},
        active_retailers={},
        domains_by_retailer={},
        products=[prod_match, prod_sparse, prod_expensive, prod_table],
        variants_by_product={
            str(prod_match_id): [
                {"id": str(var_match_grey_id), "color_name": "Charcoal Grey"},
                {"id": str(var_match_walnut_id), "color_name": "Warm Beige"},
            ],
            str(prod_sparse_id): [{"id": str(var_sparse_id), "color_name": None}],
            str(prod_expensive_id): [{"id": str(var_expensive_id), "color_name": "Warm Beige"}],
            str(prod_table_id): [{"id": str(var_table_id), "color_name": "Natural Teak"}],
        },
        images_by_product={},
        offers_by_product={
            str(prod_match_id): [
                # Grey variant is cheaper, USD offer on beige should be ignored for INR matching.
                _make_offer(variant_id=var_match_grey_id, variant_name="Charcoal Grey", currency="INR", price=Decimal("28000"), now=now),
                _make_offer(variant_id=var_match_walnut_id, variant_name="Warm Beige", currency="USD", price=Decimal("100"), now=now),
                _make_offer(variant_id=var_match_walnut_id, variant_name="Warm Beige", currency="INR", price=Decimal("32000"), now=now),
            ],
            str(prod_sparse_id): [],
            str(prod_expensive_id): [
                _make_offer(variant_id=var_expensive_id, variant_name="Warm Beige", currency="INR", price=Decimal("85000"), now=now),
            ],
            str(prod_table_id): [
                _make_offer(variant_id=var_table_id, variant_name="Natural Teak", currency="INR", price=Decimal("12000"), now=now),
            ],
        },
        styles_by_product={
            str(prod_match_id): [{"slug": "japandi"}],
            str(prod_expensive_id): [{"slug": "japandi"}],
        },
        rooms_by_product={},
        attr_defs={
            str(attr_mat_id): {"data_type": "text"},
            str(attr_fin_id): {"data_type": "text"},
        },
        prod_attrs_by_product={
            str(prod_match_id): [
                {"attribute_id": str(attr_mat_id), "value_text": "Solid oak and boucle"},
                {"attribute_id": str(attr_fin_id), "value_text": "Matte natural"},
            ],
            str(prod_expensive_id): [
                {"attribute_id": str(attr_mat_id), "value_text": "Walnut and boucle"},
            ],
        },
    )

    cards = {
        str(prod_match_id): _make_card(prod_match, cat_sectionals, now),
        str(prod_sparse_id): _make_card(prod_sparse, cat_sofas, now),
        str(prod_expensive_id): _make_card(prod_expensive, cat_sofas, now),
        str(prod_table_id): _make_card(prod_table, cat_tables, now),
    }
    ids = {
        "cat_sofas": cat_sofas_id,
        "cat_sectionals": cat_sectionals_id,
        "cat_tables": cat_tables_id,
        "prod_match": prod_match_id,
        "prod_sparse": prod_sparse_id,
        "prod_expensive": prod_expensive_id,
        "prod_table": prod_table_id,
        "var_match_walnut": var_match_walnut_id,
        "var_match_grey": var_match_grey_id,
        "var_sparse": var_sparse_id,
        "var_expensive": var_expensive_id,
    }
    return snap, ids, cards


class _FakeCountingDetector:
    def __init__(self, raw_objects: list[dict[str, object]]) -> None:
        self.calls = 0
        self._raw_objects = raw_objects

    def detect_furniture(
        self,
        *,
        design_id: UUID,
        image_bytes: bytes,
        content_type: str,
        source_image_identity: str,
    ) -> dict[str, object]:
        _ = design_id, image_bytes, content_type, source_image_identity
        self.calls += 1
        return {"detected_objects": self._raw_objects}


class _FakeRecognitionBackend:
    def __init__(self) -> None:
        self.trigger_calls = 0
        self.refresh_calls = 0

    async def request_recognition(
        self, *, user_id: UUID, design_id: UUID, payload: FurnitureRecognitionRequest
    ) -> FurnitureRecognitionRunResponse:
        _ = user_id, payload
        self.trigger_calls += 1
        return FurnitureRecognitionRunResponse(
            run_id=uuid4(),
            design_id=design_id,
            status="queued",
            provider="deterministic_test",
            model="test-vision-v1",
            object_count=0,
            analysis_limitations=["Simulated offline test run."],
            reused_cached_run=False,
            created_at=datetime.now(timezone.utc),
        )

    async def get_recognition(self, *, user_id: UUID, design_id: UUID) -> FurnitureRecognitionRunResponse:
        _ = user_id
        return FurnitureRecognitionRunResponse(design_id=design_id, status="not_started")

    async def list_objects(self, *, user_id: UUID, design_id: UUID) -> list[DetectedFurnitureObject]:
        _ = user_id, design_id
        return []

    async def get_object_matches(
        self, *, user_id: UUID, design_id: UUID, object_id: str
    ) -> FurnitureObjectMatchesResponse:
        _ = user_id
        return FurnitureObjectMatchesResponse(
            design_id=design_id,
            object=DetectedFurnitureObject(object_id=object_id, object_label="Sofa"),
            matches=[],
        )

    async def refresh_matches(
        self, *, user_id: UUID, design_id: UUID, payload: FurnitureMatchesRefreshRequest
    ) -> list[FurnitureObjectMatchesResponse]:
        _ = user_id, design_id, payload
        self.refresh_calls += 1
        return []


def _create_app(
    *,
    recognition_enabled: bool = False,
    matching_enabled: bool = False,
    backend: _FakeRecognitionBackend | None = None,
    authed_user: AuthenticatedUser | None = None,
) -> FastAPI:
    app = FastAPI()
    base = get_settings()
    settings = base.model_copy(
        update={
            "ai_furniture_recognition_enabled": recognition_enabled,
            "ai_furniture_matching_enabled": matching_enabled,
        }
    )
    app.state.settings = settings
    register_exception_handlers(app, settings)
    app.include_router(api_v1_router, prefix="/api/v1")
    if backend is not None:
        app.state.furniture_recognition_backend = backend
    if authed_user is not None:
        async def _override_user() -> AuthenticatedUser:
            return authed_user

        app.dependency_overrides[get_current_user] = _override_user
    return app


def _dummy_user() -> AuthenticatedUser:
    return AuthenticatedUser(
        user_id=uuid4(),
        email="designer@example.test",
        role="authenticated",
        aal="aal1",
        issuer="https://example.supabase.co/auth/v1",
        session_id=str(uuid4()),
    )


class FurnitureRecognitionTests(unittest.TestCase):
    def test_bounding_box_bounds_validation(self) -> None:
        box = NormalizedBoundingBox(x=0.1, y=0.2, width=0.5, height=0.6)
        self.assertAlmostEqual(box.x + box.width, 0.6)

        with self.assertRaises(ValidationError):
            NormalizedBoundingBox(x=0.8, y=0.1, width=0.3, height=0.2)
        with self.assertRaises(ValidationError):
            NormalizedBoundingBox(x=0.0, y=0.0, width=0.0, height=0.2)
        with self.assertRaises(ValidationError):
            NormalizedBoundingBox(x=-0.1, y=0.0, width=0.3, height=0.2)

    def test_normalizer_handles_unknown_categories_invalid_bbox_and_truncation(self) -> None:
        cat_sofas_id = str(uuid4())
        active_cats = {"sofas": {"id": cat_sofas_id, "slug": "sofas"}}
        raw = [
            {
                "object_id": "obj-1",
                "object_label": "Sofa",
                "sku": "FAKE-SKU-123",
                "width_mm": 2200,
                "bounding_box": {"x": 0.9, "y": 0.2, "width": 0.5, "height": 0.4},
                "dominant_colors": ["Warm Beige"],
                "material_candidates": ["Boucle"],
            },
            {
                "object_id": "obj-2",
                "object_label": "Sculptural Partition",
                "category_slug": "unmapped-partition",
            },
            {
                "object_id": "obj-3",
                "object_label": "Chair",
                "bounding_box": None,
            },
        ]
        objs, limitations = FurnitureObjectNormalizer.normalize_objects(
            raw, active_categories_by_slug=active_cats, max_objects=2
        )
        self.assertEqual(len(objs), 2)
        self.assertEqual(objs[0].category_id, UUID(cat_sofas_id))
        self.assertIsNone(objs[0].bounding_box)
        self.assertTrue(any("boundary validation" in n for n in objs[0].uncertainty_notes))
        self.assertFalse(hasattr(objs[0], "sku"))
        self.assertFalse(hasattr(objs[0], "width_mm"))
        self.assertIsNone(objs[1].category_id)
        self.assertTrue(any("No approved catalogue category" in n for n in objs[1].uncertainty_notes))
        self.assertTrue(any("truncated" in lim for lim in limitations))
        self.assertTrue(any("Physical furniture dimensions" in lim for lim in limitations))

    def test_candidate_retrieval_excludes_unknown_and_unrelated_categories(self) -> None:
        snap, ids, _ = _build_snapshot_fixture()
        unknown_obj = DetectedFurnitureObject(
            object_id="u1", object_label="Mystery Object", category_id=None
        )
        self.assertEqual(CatalogueCandidateService.retrieve_candidates(snap, unknown_obj), [])

        inactive_cat_obj = DetectedFurnitureObject(
            object_id="u2", object_label="Sofa", category_id=uuid4()
        )
        self.assertEqual(CatalogueCandidateService.retrieve_candidates(snap, inactive_cat_obj), [])

        sofa_obj = DetectedFurnitureObject(
            object_id="s1", object_label="Sofa", category_id=ids["cat_sofas"]
        )
        cands = CatalogueCandidateService.retrieve_candidates(snap, sofa_obj, max_candidates=2)
        self.assertEqual(len(cands), 2)
        all_cands = CatalogueCandidateService.retrieve_candidates(snap, sofa_obj, max_candidates=50)
        prod_ids = {p["id"] for p, _ in all_cands}
        self.assertNotIn(str(ids["prod_table"]), prod_ids)
        self.assertIn(str(ids["prod_match"]), prod_ids)  # descendant sectional category included

    def test_matching_and_ranking_determinism_currency_budget_and_evidence_rules(self) -> None:
        snap, ids, cards = _build_snapshot_fixture()
        obj = DetectedFurnitureObject(
            object_id="sofa-1",
            object_label="Curved Sofa",
            category_id=ids["cat_sofas"],
            dominant_colors=["warm beige"],
            material_candidates=["oak", "boucle"],
            finish_candidates=["matte"],
            shape="curved",
            design_style_candidates=["japandi"],
        )

        # Sparse product with missing color/material/style/offer MUST yield insufficient_evidence.
        sparse_prod = next(p for p in snap.products if p["id"] == str(ids["prod_sparse"]))
        sparse_var = snap.variants_by_product[str(ids["prod_sparse"])][0]
        score, coverage, cls, _expl, offer_id = FurnitureMatchingService.score_candidate(
            snap,
            obj,
            sparse_prod,
            sparse_var,
            currency="INR",
            max_budget=Decimal("40000"),
        )
        self.assertEqual(cls, "insufficient_evidence")
        self.assertNotEqual(cls, "strong_candidate")
        self.assertLess(coverage, Decimal("0.3500"))
        self.assertIsNone(offer_id)
        self.assertLessEqual(score, Decimal("0.2000"))

        ranked_a = FurnitureMatchRankingService.rank_for_object(
            snap=snap,
            detected_obj=obj,
            product_cards=cards,
            currency="INR",
            max_budget=Decimal("40000"),
            max_matches=5,
        )
        ranked_b = FurnitureMatchRankingService.rank_for_object(
            snap=snap,
            detected_obj=obj,
            product_cards=cards,
            currency="INR",
            max_budget=Decimal("40000"),
            max_matches=5,
        )
        self.assertEqual([r.product.id for r in ranked_a], [r.product.id for r in ranked_b])
        # Expensive sofa (INR 85,000) excluded by budget cap; table excluded by category.
        returned_ids = [r.product.id for r in ranked_a]
        self.assertNotIn(ids["prod_expensive"], returned_ids)
        self.assertNotIn(ids["prod_table"], returned_ids)
        # Canonical product deduplicated (only 1 entry for prod_match even with 2 variants).
        self.assertEqual(returned_ids.count(ids["prod_match"]), 1)
        top = ranked_a[0]
        self.assertEqual(top.product.id, ids["prod_match"])
        # Picks Warm Beige variant (not cheaper Charcoal Grey) and INR offer (not USD 100!).
        self.assertEqual(top.variant_id, ids["var_match_walnut"])
        self.assertIsNotNone(top.retailer_offer_id)
        self.assertEqual(top.match_classification, "strong_candidate")
        self.assertGreaterEqual(top.evidence_coverage, Decimal("0.6000"))
        self.assertEqual(top.rank, 1)
        # Second item is sparse sofa classified honestly as insufficient_evidence.
        self.assertEqual(ranked_a[1].product.id, ids["prod_sparse"])
        self.assertEqual(ranked_a[1].match_classification, "insufficient_evidence")

    def test_orchestrator_reuses_recognition_and_separates_catalogue_refresh(self) -> None:
        snap, ids, cards = _build_snapshot_fixture()
        detector = _FakeCountingDetector(
            [
                {
                    "object_id": "sofa-1",
                    "object_label": "Sofa",
                    "dominant_colors": ["warm beige"],
                    "material_candidates": ["oak"],
                    "shape": "curved",
                }
            ]
        )
        rec_svc = FurnitureRecognitionService(
            detector=detector,
            provider="deterministic_test",
            model="test-vision-v1",
        )
        orch = FurnitureRecognitionOrchestrator(rec_svc)
        design_id = uuid4()
        active_cats = {"sofas": {"id": str(ids["cat_sofas"]), "slug": "sofas"}}

        res1, reused1 = orch.run_or_reuse(
            design_id=design_id,
            source_image_identity="rev-abc12345",
            image_bytes=b"fake-bytes",
            content_type="image/webp",
            active_categories_by_slug=active_cats,
        )
        res2, reused2 = orch.run_or_reuse(
            design_id=design_id,
            source_image_identity="rev-abc12345",
            image_bytes=b"fake-bytes",
            content_type="image/webp",
            active_categories_by_slug=active_cats,
        )
        self.assertFalse(reused1)
        self.assertTrue(reused2)
        self.assertEqual(res1.generated_design_id, res2.generated_design_id)
        self.assertEqual(detector.calls, 1)

        refreshed = orch.refresh_matches_only(
            snap=snap,
            recognition_result=res1,
            product_cards=cards,
            currency="INR",
            max_budget=Decimal("40000"),
        )
        self.assertEqual(detector.calls, 1)
        self.assertIn("sofa-1", refreshed)
        self.assertEqual(refreshed["sofa-1"][0].product.id, ids["prod_match"])

    def test_disabled_visual_similarity_and_worker_registry_fail_closed(self) -> None:
        svc = DisabledVisualSimilarityService()
        with self.assertRaises(VisualSimilarityNotApprovedError):
            asyncio.run(svc.rank_by_visual_similarity(crop_bytes=b"img", candidate_product_ids=[uuid4()]))

        spec = TASK_REGISTRY["recognize_design_furniture"]
        self.assertFalse(spec.allow_in_production)
        self.assertFalse(spec.auto_retry_allowed)

        disabled_settings = get_settings().model_copy(update={"ai_furniture_recognition_enabled": False})
        with self.assertRaises(UnsupportedJobTypeError):
            resolve_registered_task("recognize_design_furniture", settings=disabled_settings)

        valid_payload = {
            "design_id": str(uuid4()),
            "user_id": str(uuid4()),
            "recognition_run_id": str(uuid4()),
            "source_image_identity": "rev-12345678",
        }
        self.assertEqual(validate_recognize_furniture_payload(valid_payload)["source_image_identity"], "rev-12345678")
        with self.assertRaises(ValueError):
            validate_recognize_furniture_payload({**valid_payload, "extra_key": "nope"})

        class _FakeCtx:
            def __init__(self, cancelled: bool) -> None:
                self._cancelled = cancelled
                self.job_id = uuid4()
                self.user_id = UUID(valid_payload["user_id"])
                self.project_id = None
                self.room_id = None

            def is_cancellation_requested(self) -> bool:
                return self._cancelled

        with self.assertRaises(PermanentTaskError) as exc_info:
            run_recognize_furniture_task(valid_payload, _FakeCtx(False))  # type: ignore[arg-type]
        self.assertEqual(exc_info.exception.code, "furniture_recognition_disabled")

        self.assertEqual(
            run_recognize_furniture_task(valid_payload, _FakeCtx(True))["status"],  # type: ignore[arg-type]
            "cancelled",
        )

    def test_api_endpoints_auth_flags_consent_and_no_store_headers(self) -> None:
        design_id = uuid4()

        # 1. Unauthenticated -> 401
        unauth_app = _create_app(backend=_FakeRecognitionBackend())
        with TestClient(unauth_app) as client:
            r_unauth = client.get(f"/api/v1/designs/{design_id}/furniture-recognition")
            self.assertEqual(r_unauth.status_code, 401)

        # 2. Authenticated, flags disabled -> 503 for POST trigger & POST refresh
        backend = _FakeRecognitionBackend()
        disabled_app = _create_app(
            recognition_enabled=False,
            matching_enabled=False,
            backend=backend,
            authed_user=_dummy_user(),
        )
        with TestClient(disabled_app) as client:
            r_trig = client.post(
                f"/api/v1/designs/{design_id}/furniture-recognition",
                json={"consent_accepted": True},
            )
            self.assertEqual(r_trig.status_code, 503)
            self.assertEqual(r_trig.headers.get("cache-control"), "private, no-store")
            self.assertEqual(backend.trigger_calls, 0)

            r_ref = client.post(
                f"/api/v1/designs/{design_id}/furniture-matches/refresh",
                json={"currency": "INR"},
            )
            self.assertEqual(r_ref.status_code, 503)
            self.assertEqual(r_ref.headers.get("cache-control"), "private, no-store")
            self.assertEqual(backend.refresh_calls, 0)

        # 3. Authenticated, enabled, consent missing -> 400 CONSENT_REQUIRED
        enabled_app = _create_app(
            recognition_enabled=True,
            matching_enabled=True,
            backend=backend,
            authed_user=_dummy_user(),
        )
        with TestClient(enabled_app) as client:
            r_no_consent = client.post(
                f"/api/v1/designs/{design_id}/furniture-recognition",
                json={"consent_accepted": False},
            )
            self.assertEqual(r_no_consent.status_code, 400)
            self.assertIn("CONSENT_REQUIRED", r_no_consent.text)
            self.assertEqual(backend.trigger_calls, 0)

            # 4. Authenticated, enabled, consent accepted -> 202 + private, no-store
            r_ok = client.post(
                f"/api/v1/designs/{design_id}/furniture-recognition",
                json={"consent_accepted": True, "idempotency_key": "idem-key-1234"},
            )
            self.assertEqual(r_ok.status_code, 202)
            self.assertEqual(r_ok.headers.get("cache-control"), "private, no-store")
            self.assertEqual(r_ok.json()["status"], "queued")
            self.assertEqual(backend.trigger_calls, 1)

            # 5. Catalogue-only refresh works without triggering vision call
            r_refresh = client.post(
                f"/api/v1/designs/{design_id}/furniture-matches/refresh",
                json={"currency": "INR", "max_budget": "40000"},
            )
            self.assertEqual(r_refresh.status_code, 200)
            self.assertEqual(r_refresh.headers.get("cache-control"), "private, no-store")
            self.assertEqual(backend.refresh_calls, 1)
            self.assertEqual(backend.trigger_calls, 1)

            # 6. GET endpoints return private, no-store
            r_get = client.get(f"/api/v1/designs/{design_id}/furniture-recognition")
            self.assertEqual(r_get.status_code, 200)
            self.assertEqual(r_get.headers.get("cache-control"), "private, no-store")
            self.assertEqual(r_get.json()["status"], "not_started")

            r_objs = client.get(f"/api/v1/designs/{design_id}/furniture-objects")
            self.assertEqual(r_objs.status_code, 200)
            self.assertEqual(r_objs.headers.get("cache-control"), "private, no-store")

            r_matches = client.get(f"/api/v1/designs/{design_id}/furniture-objects/obj-1/matches")
            self.assertEqual(r_matches.status_code, 200)
            self.assertEqual(r_matches.headers.get("cache-control"), "private, no-store")
            self.assertIn("not exact product identification", r_matches.json()["classification_note"])


if __name__ == "__main__":
    unittest.main()
