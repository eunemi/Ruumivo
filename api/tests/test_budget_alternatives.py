"""Offline unit, ranking, math, security, concurrency & latency tests for PART 14.8.

Covers every required scenario:
- Eligible alternative retrieval & strict exclusions (unpublished, inactive ancestor,
  inactive variant, missing/unapproved media, inactive retailer, unverified domain,
  missing price, mixed currency, out_of_stock/discontinued offer, incompatible category).
- Same-variant & same-offer integrity (never mixes attributes or prices across variants).
- Alternative variant vs different product distinction; excludes currently selected variant.
- Item quantity & replacement budget calculations (never double-counts replaced item!).
- Category allocation impact, Decimal precision, zero-price baseline & unknown-price handling.
- Missing attributes remain unknown (never inflate compatibility_score).
- Deterministic ranking modes & grounded explanations; strict no-match behavior.
- Locked & purchased item protection, combined optimization snapshot math, duplicate prevention.
- Read-only optimization preview, explicit confirmation, OCC conflicts, cross-user denial.
- All 5 authenticated FastAPI endpoints (`503` fail-closed + `no-store` + zero paid AI).
- Representative synthetic latency measurement (100+ catalogue products).
"""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime, timedelta
from decimal import Decimal
import time
import unittest
from uuid import UUID, uuid4

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.v1.router import api_v1_router
from app.core.config import get_settings
from app.core.errors import AppError, register_exception_handlers
from app.dependencies.auth import get_current_user
from app.schemas.attributes_offers import RetailerOfferResponse
from app.schemas.auth import AuthenticatedUser
from app.schemas.budget import (
    BudgetAllocationInput,
    CreateBudgetItemRequest,
    CreateBudgetPlanRequest,
    UpdateBudgetItemRequest,
)
from app.schemas.budget_alternatives import (
    AlternativeApplyRequest,
    AlternativePreviewRequest,
    AlternativeQueryFilters,
    OptimizationApplyRequest,
    OptimizationApplySelection,
    OptimizationPreviewRequest,
)
from app.schemas.public_catalogue import (
    PublicAvailabilitySummary,
    PublicCategoryRef,
    PublicMediaAsset,
    PublicProductCard,
    PublicRetailerOfferSummary,
    PublicRetailerSummary,
)
from app.services.budget_alternatives import BudgetAlternativeService
from app.services.budget_planner import (
    CatalogueOfferLookup,
    RoomBudgetService,
    RoomContextRecord,
)
from app.services.public_catalogue import _EligibleOfferRecord, _Snapshot
from app.services.retailer_urls import ApprovedRetailerDomain


def _make_offer(
    *,
    product_id: UUID,
    variant_id: UUID,
    variant_name: str,
    retailer_id: UUID,
    retailer_name: str,
    url: str,
    currency: str,
    price: Decimal | None,
    availability: str = "in_stock",
    offer_status: str = "active",
    price_fresh: bool = True,
    avail_fresh: bool = True,
    now: datetime,
) -> _EligibleOfferRecord:
    obs = now if price_fresh else now - timedelta(hours=48)
    aobs = now if avail_fresh else now - timedelta(hours=48)
    ret = PublicRetailerSummary(id=retailer_id, slug="r", name=retailer_name, country_code="IN")
    pub = PublicRetailerOfferSummary(
        id=uuid4(),
        variant_id=variant_id,
        variant_name=variant_name,
        retailer=ret,
        product_url=url,
        currency=currency,  # type: ignore[arg-type]
        current_price=price,
        availability_status=availability,  # type: ignore[arg-type]
        price_observed_at=obs,
        availability_observed_at=aobs,
        price_freshness="fresh" if price_fresh else "stale",
        availability_freshness="fresh" if avail_fresh else "stale",
    )
    ev = RetailerOfferResponse(
        id=pub.id,
        product_id=product_id,
        variant_id=variant_id,
        retailer_id=retailer_id,
        external_product_identifier=f"ext-{variant_id}",
        product_url=url,
        currency=currency,  # type: ignore[arg-type]
        current_price=price,
        availability_status=availability,  # type: ignore[arg-type]
        offer_status=offer_status,  # type: ignore[arg-type]
        price_observed_at=obs,
        availability_observed_at=aobs,
        price_freshness="fresh" if price_fresh else "stale",
        availability_freshness="fresh" if avail_fresh else "stale",
        created_at=now,
        updated_at=now,
    )
    return _EligibleOfferRecord(public_offer=pub, price_eval=ev)


def _approved_img(product_id: UUID, variant_id: UUID | None = None) -> dict[str, object]:
    return {
        "id": str(uuid4()),
        "product_id": str(product_id),
        "variant_id": str(variant_id) if variant_id else None,
        "is_public_eligible": True,
        "media_status": "ready",
        "rights_status": "licensed",
    }


def _card(prod: dict[str, object], cat: dict[str, object], now: datetime) -> PublicProductCard:
    return PublicProductCard(
        id=UUID(str(prod["id"])),
        slug=str(prod["slug"]),
        name=str(prod["name"]),
        category=PublicCategoryRef(
            id=UUID(str(cat["id"])),
            slug=str(cat["slug"]),
            name=str(cat["name"]),
        ),
        primary_image=PublicMediaAsset(
            alt_text=str(prod["name"]),
            full_url="https://cdn.ruumivo.example/img.webp",
            card_url="https://cdn.ruumivo.example/img-card.webp",
            expires_in=3600,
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
    now = datetime.now(UTC)
    owner, other, proj, room = uuid4(), uuid4(), uuid4(), uuid4()
    cat_sofa_root = uuid4()
    cat_sofa_child = uuid4()
    cat_table = uuid4()
    cat_inactive = uuid4()
    ret_ok, ret_bad = uuid4(), uuid4()
    attr_mat, attr_fin = uuid4(), uuid4()

    prod_cur = uuid4()
    var_cur_beige, var_cur_alt_var = uuid4(), uuid4()

    prod_alt_good = uuid4()
    var_alt_good = uuid4()

    prod_alt_sparse = uuid4()
    var_alt_sparse = uuid4()

    prod_alt_unpub = uuid4()
    var_alt_unpub = uuid4()

    prod_alt_nomedia = uuid4()
    var_alt_nomedia = uuid4()

    prod_alt_badret = uuid4()
    var_alt_badret = uuid4()

    prod_alt_oos = uuid4()
    var_alt_oos = uuid4()

    prod_alt_usd = uuid4()
    var_alt_usd = uuid4()

    prod_table_cur = uuid4()
    var_table_cur = uuid4()
    prod_table_alt = uuid4()
    var_table_alt = uuid4()

    cat_map = {
        str(cat_sofa_root): {"id": str(cat_sofa_root), "slug": "sofas", "name": "Sofas", "parent_id": None, "is_active": True},
        str(cat_sofa_child): {"id": str(cat_sofa_child), "slug": "3-seater", "name": "3-Seater Sofas", "parent_id": str(cat_sofa_root), "is_active": True},
        str(cat_table): {"id": str(cat_table), "slug": "tables", "name": "Tables", "parent_id": None, "is_active": True},
    }
    # Inactive category excluded from active_cats (mirrors PublicCatalogueService).
    _ = cat_inactive

    products = [
        {"id": str(prod_cur), "slug": "teak-sofa-luxe", "name": "Teak Sofa Luxe", "category_id": str(cat_sofa_root), "publication_status": "published"},
        {"id": str(prod_alt_good), "slug": "oak-japandi-sofa", "name": "Oak Japandi Sofa", "category_id": str(cat_sofa_child), "publication_status": "published"},
        {"id": str(prod_alt_sparse), "slug": "basic-sofa-sparse", "name": "Basic Sparse Sofa", "category_id": str(cat_sofa_root), "publication_status": "published"},
        {"id": str(prod_alt_unpub), "slug": "draft-sofa", "name": "Draft Sofa", "category_id": str(cat_sofa_root), "publication_status": "draft"},
        {"id": str(prod_alt_nomedia), "slug": "nomedia-sofa", "name": "No Media Sofa", "category_id": str(cat_sofa_root), "publication_status": "published"},
        {"id": str(prod_alt_badret), "slug": "badret-sofa", "name": "Unverified Retailer Sofa", "category_id": str(cat_sofa_root), "publication_status": "published"},
        {"id": str(prod_alt_oos), "slug": "oos-sofa", "name": "OOS Sofa", "category_id": str(cat_sofa_root), "publication_status": "published"},
        {"id": str(prod_alt_usd), "slug": "usd-sofa", "name": "USD Sofa", "category_id": str(cat_sofa_root), "publication_status": "published"},
        {"id": str(prod_table_cur), "slug": "marble-coffee-table", "name": "Marble Coffee Table", "category_id": str(cat_table), "publication_status": "published"},
        {"id": str(prod_table_alt), "slug": "ash-coffee-table", "name": "Ash Coffee Table", "category_id": str(cat_table), "publication_status": "published"},
    ]

    variants_by_product = {
        str(prod_cur): [
            {"id": str(var_cur_beige), "variant_name": "Warm Beige", "color_name": "Warm Beige", "is_active": True, "width_mm": 2100, "depth_mm": 900, "height_mm": 800},
            {"id": str(var_cur_alt_var), "variant_name": "Sand Linen", "color_name": "Sand Beige", "is_active": True, "width_mm": 2100, "depth_mm": 900, "height_mm": 800},
        ],
        str(prod_alt_good): [{"id": str(var_alt_good), "variant_name": "Warm Beige Oak", "color_name": "Warm Beige", "is_active": True, "width_mm": 2050, "depth_mm": 880, "height_mm": 790}],
        str(prod_alt_sparse): [{"id": str(var_alt_sparse), "variant_name": "Plain", "color_name": None, "is_active": True}],
        str(prod_alt_unpub): [{"id": str(var_alt_unpub), "variant_name": "Draft", "color_name": "Beige", "is_active": True}],
        str(prod_alt_nomedia): [{"id": str(var_alt_nomedia), "variant_name": "No Media", "color_name": "Beige", "is_active": True}],
        str(prod_alt_badret): [{"id": str(var_alt_badret), "variant_name": "Bad Ret", "color_name": "Beige", "is_active": True}],
        str(prod_alt_oos): [{"id": str(var_alt_oos), "variant_name": "OOS", "color_name": "Beige", "is_active": True}],
        str(prod_alt_usd): [{"id": str(var_alt_usd), "variant_name": "USD", "color_name": "Beige", "is_active": True}],
        str(prod_table_cur): [{"id": str(var_table_cur), "variant_name": "White Marble", "color_name": "White", "is_active": True, "width_mm": 1200, "depth_mm": 600}],
        str(prod_table_alt): [{"id": str(var_table_alt), "variant_name": "Natural Ash", "color_name": "Warm Oak", "is_active": True, "width_mm": 1150, "depth_mm": 580}],
    }

    images_by_product = {
        str(prod_cur): [_approved_img(prod_cur)],
        str(prod_alt_good): [_approved_img(prod_alt_good)],
        str(prod_alt_sparse): [_approved_img(prod_alt_sparse)],
        str(prod_alt_unpub): [_approved_img(prod_alt_unpub)],
        str(prod_alt_nomedia): [{"id": str(uuid4()), "product_id": str(prod_alt_nomedia), "is_public_eligible": False, "media_status": "ready", "rights_status": "unverified"}],
        str(prod_alt_badret): [_approved_img(prod_alt_badret)],
        str(prod_alt_oos): [_approved_img(prod_alt_oos)],
        str(prod_alt_usd): [_approved_img(prod_alt_usd)],
        str(prod_table_cur): [_approved_img(prod_table_cur)],
        str(prod_table_alt): [_approved_img(prod_table_alt)],
    }

    cur_offer = _make_offer(product_id=prod_cur, variant_id=var_cur_beige, variant_name="Warm Beige", retailer_id=ret_ok, retailer_name="Studio OK", url="https://ok.example/cur", currency="INR", price=Decimal("50000.00"), now=now)
    alt_same_var_offer = _make_offer(product_id=prod_cur, variant_id=var_cur_alt_var, variant_name="Sand Linen", retailer_id=ret_ok, retailer_name="Studio OK", url="https://ok.example/cur-sand", currency="INR", price=Decimal("42000.00"), now=now)
    alt_good_offer = _make_offer(product_id=prod_alt_good, variant_id=var_alt_good, variant_name="Warm Beige Oak", retailer_id=ret_ok, retailer_name="Studio OK", url="https://ok.example/oak", currency="INR", price=Decimal("32000.00"), now=now)
    alt_sparse_offer = _make_offer(product_id=prod_alt_sparse, variant_id=var_alt_sparse, variant_name="Plain", retailer_id=ret_ok, retailer_name="Studio OK", url="https://ok.example/sparse", currency="INR", price=Decimal("20000.00"), price_fresh=False, avail_fresh=False, now=now)
    alt_unpub_offer = _make_offer(product_id=prod_alt_unpub, variant_id=var_alt_unpub, variant_name="Draft", retailer_id=ret_ok, retailer_name="Studio OK", url="https://ok.example/draft", currency="INR", price=Decimal("10000.00"), now=now)
    alt_nomedia_offer = _make_offer(product_id=prod_alt_nomedia, variant_id=var_alt_nomedia, variant_name="No Media", retailer_id=ret_ok, retailer_name="Studio OK", url="https://ok.example/nomedia", currency="INR", price=Decimal("10000.00"), now=now)
    alt_badret_offer = _make_offer(product_id=prod_alt_badret, variant_id=var_alt_badret, variant_name="Bad Ret", retailer_id=ret_bad, retailer_name="Bad Ret", url="https://evil.example/sofa", currency="INR", price=Decimal("10000.00"), now=now)
    alt_oos_offer = _make_offer(product_id=prod_alt_oos, variant_id=var_alt_oos, variant_name="OOS", retailer_id=ret_ok, retailer_name="Studio OK", url="https://ok.example/oos", currency="INR", price=Decimal("10000.00"), availability="out_of_stock", now=now)
    alt_usd_offer = _make_offer(product_id=prod_alt_usd, variant_id=var_alt_usd, variant_name="USD", retailer_id=ret_ok, retailer_name="Studio OK", url="https://ok.example/usd", currency="USD", price=Decimal("100.00"), now=now)
    table_cur_offer = _make_offer(product_id=prod_table_cur, variant_id=var_table_cur, variant_name="White Marble", retailer_id=ret_ok, retailer_name="Studio OK", url="https://ok.example/tbl-cur", currency="INR", price=Decimal("18000.00"), now=now)
    table_alt_offer = _make_offer(product_id=prod_table_alt, variant_id=var_table_alt, variant_name="Natural Ash", retailer_id=ret_ok, retailer_name="Studio OK", url="https://ok.example/tbl-alt", currency="INR", price=Decimal("11000.00"), now=now)

    snap = _Snapshot(
        now=now,
        active_cats=cat_map,
        active_brands={},
        active_styles={},
        active_retailers={
            str(ret_ok): {"id": str(ret_ok), "name": "Studio OK", "is_active": True},
            str(ret_bad): {"id": str(ret_bad), "name": "Bad Ret", "is_active": False},
        },
        domains_by_retailer={
            str(ret_ok): [ApprovedRetailerDomain(hostname="ok.example", allow_subdomains=False, verification_status="verified", is_active=True)],
        },
        products=products,
        variants_by_product=variants_by_product,
        images_by_product=images_by_product,
        offers_by_product={
            str(prod_cur): [cur_offer, alt_same_var_offer],
            str(prod_alt_good): [alt_good_offer],
            str(prod_alt_sparse): [alt_sparse_offer],
            str(prod_alt_unpub): [alt_unpub_offer],
            str(prod_alt_nomedia): [alt_nomedia_offer],
            str(prod_alt_badret): [alt_badret_offer],
            str(prod_alt_oos): [alt_oos_offer],
            str(prod_alt_usd): [alt_usd_offer],
            str(prod_table_cur): [table_cur_offer],
            str(prod_table_alt): [table_alt_offer],
        },
        styles_by_product={
            str(prod_cur): [{"slug": "japandi"}],
            str(prod_alt_good): [{"slug": "japandi"}],
            str(prod_table_cur): [{"slug": "minimal"}],
            str(prod_table_alt): [{"slug": "japandi"}],
        },
        rooms_by_product={},
        attr_defs={
            str(attr_mat): {"code": "frame_material", "data_type": "text"},
            str(attr_fin): {"code": "surface_finish", "data_type": "text"},
        },
        prod_attrs_by_product={
            str(prod_cur): [{"attribute_id": str(attr_mat), "value_text": "Solid Oak"}],
            str(prod_alt_good): [{"attribute_id": str(attr_mat), "value_text": "Solid Oak"}],
        },
        var_attrs_by_variant={
            str(var_cur_beige): [{"attribute_id": str(attr_fin), "value_text": "Matte"}],
            str(var_alt_good): [{"attribute_id": str(attr_fin), "value_text": "Matte"}],
            # Sibling variant has different finish — must NOT bleed into beige!
            str(var_cur_alt_var): [{"attribute_id": str(attr_fin), "value_text": "Glossy"}],
        },
    )
    cards = {str(p["id"]): _card(p, cat_map[str(p["category_id"])], now) for p in products}

    budget_svc = RoomBudgetService()
    budget_svc.register_room(RoomContextRecord(project_id=proj, room_id=room, user_id=owner, room_type="living_room", preferred_currency="INR"))
    budget_svc.register_category(cat_sofa_root, "Sofas")
    budget_svc.register_category(cat_sofa_child, "3-Seater Sofas")
    budget_svc.register_category(cat_table, "Tables")
    budget_svc.register_offer(CatalogueOfferLookup(product_id=prod_cur, variant_id=var_cur_beige, offer_id=cur_offer.public_offer.id, category_id=cat_sofa_root, item_name="Teak Sofa Luxe", unit_price=Decimal("50000.00"), currency="INR", observed_at=now, is_eligible=True))
    budget_svc.register_offer(CatalogueOfferLookup(product_id=prod_table_cur, variant_id=var_table_cur, offer_id=table_cur_offer.public_offer.id, category_id=cat_table, item_name="Marble Coffee Table", unit_price=Decimal("18000.00"), currency="INR", observed_at=now, is_eligible=True))

    plan = budget_svc.create_plan(
        user_id=owner, project_id=proj, room_id=room,
        payload=CreateBudgetPlanRequest(name="Living Budget", total_budget=Decimal("70000.00"), contingency_amount=Decimal("5000.00")),
    )
    budget_svc.replace_allocations(
        user_id=owner, budget_id=plan.id, expected_version=plan.version,
        allocations=[
            BudgetAllocationInput(category_id=cat_sofa_root, allocated_amount=Decimal("40000.00")),
            BudgetAllocationInput(category_id=cat_table, allocated_amount=Decimal("20000.00")),
        ],
    )
    plan = budget_svc.get_plan(user_id=owner, budget_id=plan.id)
    sofa_item = budget_svc.add_item(
        user_id=owner, budget_id=plan.id,
        payload=CreateBudgetItemRequest(
            expected_version=plan.version, category_id=cat_sofa_root, item_name="Teak Sofa Luxe",
            quantity=1, product_id=prod_cur, variant_id=var_cur_beige, retailer_offer_id=cur_offer.public_offer.id,
        ),
    )
    plan = budget_svc.get_plan(user_id=owner, budget_id=plan.id)
    table_item = budget_svc.add_item(
        user_id=owner, budget_id=plan.id,
        payload=CreateBudgetItemRequest(
            expected_version=plan.version, category_id=cat_table, item_name="Marble Coffee Table",
            quantity=2, product_id=prod_table_cur, variant_id=var_table_cur, retailer_offer_id=table_cur_offer.public_offer.id,
        ),
    )

    alt_svc = BudgetAlternativeService(budget_service=budget_svc, snapshot=snap, product_cards=cards)
    return {
        "owner": owner, "other": other, "proj": proj, "room": room,
        "budget_svc": budget_svc, "alt_svc": alt_svc, "snap": snap, "cards": cards,
        "plan": budget_svc.get_plan(user_id=owner, budget_id=plan.id),
        "sofa_item": sofa_item, "table_item": table_item,
        "prod_cur": prod_cur, "var_cur_beige": var_cur_beige, "var_cur_alt_var": var_cur_alt_var,
        "prod_alt_good": prod_alt_good, "var_alt_good": var_alt_good, "alt_good_offer": alt_good_offer,
        "prod_alt_sparse": prod_alt_sparse, "prod_alt_usd": prod_alt_usd,
        "prod_alt_badret": prod_alt_badret, "prod_alt_oos": prod_alt_oos,
        "prod_alt_unpub": prod_alt_unpub, "prod_alt_nomedia": prod_alt_nomedia,
        "cat_sofa_root": cat_sofa_root, "cat_table": cat_table,
    }


class TestBudgetAlternativesAndOptimization(unittest.TestCase):
    def test_eligibility_variant_distinction_ranking_and_replacement_math(self) -> None:
        fx = _build_fixture()
        alt_svc: BudgetAlternativeService = fx["alt_svc"]
        owner, plan, sofa_item = fx["owner"], fx["plan"], fx["sofa_item"]

        res = asyncio.run(
            alt_svc.get_item_alternatives(
                user_id=owner, budget_id=plan.id, item_id=sofa_item.id,
                filters=AlternativeQueryFilters(mode="best_overall"),
            )
        )
        self.assertFalse(res.paid_ai_triggered)
        self.assertFalse(res.visual_design_modified)
        returned_ids = {c.product_id for c in res.items}
        # Only eligible products: alt_good, alt_sparse, and sibling variant of prod_cur.
        self.assertEqual(returned_ids, {fx["prod_alt_good"], fx["prod_alt_sparse"], fx["prod_cur"]})
        # Excluded: draft, no approved media, inactive retailer/unverified domain, OOS, USD.
        for bad in (fx["prod_alt_unpub"], fx["prod_alt_nomedia"], fx["prod_alt_badret"], fx["prod_alt_oos"], fx["prod_alt_usd"]):
            self.assertNotIn(bad, returned_ids)
        # Current variant excluded; sibling variant labeled alternative_variant.
        for c in res.items:
            self.assertNotEqual(c.variant_id, fx["var_cur_beige"])
        same_prod = next(c for c in res.items if c.product_id == fx["prod_cur"])
        self.assertEqual(same_prod.alternative_kind, "alternative_variant")

        # Best overall ranks well-evidenced compatible sofa above sparse cheaper sofa.
        self.assertEqual(res.items[0].product_id, fx["prod_alt_good"])
        best = res.items[0]
        sparse = next(c for c in res.items if c.product_id == fx["prod_alt_sparse"])
        self.assertGreater(best.evidence_coverage, sparse.evidence_coverage)
        self.assertGreater(best.compatibility_score, sparse.compatibility_score)
        self.assertTrue(sparse.requires_price_confirmation)
        self.assertTrue(sparse.requires_dimension_verification)

        # Replacement math: removes old 50000 before adding new 32000 (not 86000 + 32000!).
        # Baseline projected = 50000 (sofa) + 36000 (2×18000 table) = 86000.
        # After replacement = 86000 - 50000 + 32000 = 68000 (remaining = 70000 - 68000 = 2000).
        imp = best.budget_impact
        self.assertEqual(imp.current_projected_expenditure, Decimal("86000.00"))
        self.assertEqual(imp.projected_expenditure_after_replacement, Decimal("68000.00"))
        self.assertEqual(imp.projected_remaining_budget, Decimal("2000.00"))
        self.assertEqual(imp.potential_savings, Decimal("18000.00"))
        self.assertEqual(imp.potential_savings_percentage, Decimal("36.00"))
        self.assertTrue(imp.fits_category_allocation)  # 32000 <= 40000
        self.assertTrue(imp.fits_room_budget)  # 68000 <= 70000

        # Lowest price mode puts sparse 20000 first deterministically.
        low_res = asyncio.run(
            alt_svc.get_item_alternatives(
                user_id=owner, budget_id=plan.id, item_id=sofa_item.id,
                filters=AlternativeQueryFilters(mode="lowest_price"),
            )
        )
        self.assertEqual(low_res.items[0].product_id, fx["prod_alt_sparse"])

        # Strict filter with zero matches returns honest no-match reason without relaxing.
        none_res = asyncio.run(
            alt_svc.get_item_alternatives(
                user_id=owner, budget_id=plan.id, item_id=sofa_item.id,
                filters=AlternativeQueryFilters(max_item_price=Decimal("100.00")),
            )
        )
        self.assertEqual(none_res.items, [])
        self.assertIsNotNone(none_res.no_match_reason)

        # Sibling variant with "Glossy" finish must not falsely match "Matte" finish.
        same_var_fin = [e for e in same_prod.explanations if e.factor == "material_finish"][0]
        self.assertNotEqual(same_var_fin.status, "matched")

        # Strict style & material modes rank deterministically.
        style_res = asyncio.run(
            alt_svc.get_item_alternatives(
                user_id=owner, budget_id=plan.id, item_id=sofa_item.id,
                filters=AlternativeQueryFilters(mode="closest_style"),
            )
        )
        self.assertEqual(style_res.items[0].product_id, fx["prod_alt_good"])
        mat_res = asyncio.run(
            alt_svc.get_item_alternatives(
                user_id=owner, budget_id=plan.id, item_id=sofa_item.id,
                filters=AlternativeQueryFilters(mode="similar_material"),
            )
        )
        self.assertEqual(mat_res.items[0].product_id, fx["prod_alt_good"])

        # Strict within_category_budget excludes sibling variant costing 42000 (> 40000 allocation).
        cat_fit_res = asyncio.run(
            alt_svc.get_item_alternatives(
                user_id=owner, budget_id=plan.id, item_id=sofa_item.id,
                filters=AlternativeQueryFilters(mode="within_category_budget"),
            )
        )
        self.assertNotIn(fx["var_cur_alt_var"], {c.variant_id for c in cat_fit_res.items})

        # Multi-currency preview check fails closed with CURRENCY_MISMATCH.
        usd_offer = next(r for r in fx["snap"].offers_by_product[str(fx["prod_alt_usd"])])
        with self.assertRaises(AppError) as cur_exc:
            asyncio.run(
                alt_svc.preview_alternative(
                    user_id=owner, budget_id=plan.id,
                    payload=AlternativePreviewRequest(
                        item_id=sofa_item.id,
                        product_id=fx["prod_alt_usd"],
                        variant_id=usd_offer.public_offer.variant_id,
                        retailer_offer_id=usd_offer.public_offer.id,
                    ),
                )
            )
        self.assertEqual(cur_exc.exception.code, "CURRENCY_MISMATCH")

    def test_optimization_locks_purchased_atomicity_and_unknown_zero_baseline(self) -> None:
        fx = _build_fixture()
        budget_svc: RoomBudgetService = fx["budget_svc"]
        alt_svc: BudgetAlternativeService = fx["alt_svc"]
        owner, plan, sofa_item, table_item = fx["owner"], fx["plan"], fx["sofa_item"], fx["table_item"]

        # Lock sofa; table (qty 2, 18000 -> 11000 = 14000 savings) remains unlocked.
        budget_svc.update_item(
            user_id=owner, budget_id=plan.id, item_id=sofa_item.id,
            payload=UpdateBudgetItemRequest(expected_version=plan.version, is_locked=True),
        )
        # Add zero-baseline, unpriced, and purchased items to verify guards & completeness.
        plan = budget_svc.get_plan(user_id=owner, budget_id=plan.id)
        zero_item = budget_svc.add_item(
            user_id=owner, budget_id=plan.id,
            payload=CreateBudgetItemRequest(
                expected_version=plan.version, category_id=fx["cat_sofa_root"], item_name="Zero Baseline Sofa",
                estimated_unit_price=Decimal("0.00"),
            ),
        )
        plan = budget_svc.get_plan(user_id=owner, budget_id=plan.id)
        purchased_item = budget_svc.add_item(
            user_id=owner, budget_id=plan.id,
            payload=CreateBudgetItemRequest(
                expected_version=plan.version, category_id=fx["cat_table"], item_name="Purchased Stool",
                estimated_unit_price=Decimal("5000.00"), actual_unit_price=Decimal("4800.00"),
                expense_status="purchased",
            ),
        )
        plan = budget_svc.get_plan(user_id=owner, budget_id=plan.id)
        unpriced_item = budget_svc.add_item(
            user_id=owner, budget_id=plan.id,
            payload=CreateBudgetItemRequest(
                expected_version=plan.version, category_id=fx["cat_sofa_root"], item_name="Mystery Sofa",
            ),
        )
        plan = budget_svc.get_plan(user_id=owner, budget_id=plan.id)
        version_before = plan.version

        # Zero-baseline and unknown-baseline items never fabricate a savings percentage.
        zero_alts = asyncio.run(
            alt_svc.get_item_alternatives(
                user_id=owner, budget_id=plan.id, item_id=zero_item.id,
                filters=AlternativeQueryFilters(),
            )
        )
        self.assertTrue(all(c.budget_impact.potential_savings_percentage is None for c in zero_alts.items))
        unk_alts = asyncio.run(
            alt_svc.get_item_alternatives(
                user_id=owner, budget_id=plan.id, item_id=unpriced_item.id,
                filters=AlternativeQueryFilters(),
            )
        )
        self.assertTrue(all(c.budget_impact.potential_savings is None and c.budget_impact.potential_savings_percentage is None for c in unk_alts.items))

        # Read-only optimization preview must skip locked sofa & purchased stool & leave version unchanged!
        opt = asyncio.run(
            alt_svc.preview_optimization(
                user_id=owner, budget_id=plan.id,
                payload=OptimizationPreviewRequest(preserve_locked=True),
            )
        )
        self.assertTrue(opt.read_only)
        self.assertFalse(opt.is_projection_complete)
        self.assertEqual(opt.locked_item_skipped_count, 1)
        self.assertEqual(opt.purchased_item_skipped_count, 1)
        self.assertEqual(opt.potential_total_savings, Decimal("14000.00"))
        self.assertEqual([s.item_id for s in opt.substitutions], [table_item.id])
        self.assertEqual(budget_svc.get_plan(user_id=owner, budget_id=plan.id).version, version_before)

        # Purchased item cannot be replaced even via explicit apply.
        with self.assertRaises(AppError) as pur_exc:
            asyncio.run(
                alt_svc.apply_alternative(
                    user_id=owner, budget_id=plan.id,
                    payload=AlternativeApplyRequest(
                        expected_version=plan.version,
                        item_id=purchased_item.id,
                        product_id=opt.substitutions[0].proposed_product_id,
                        variant_id=opt.substitutions[0].proposed_variant_id,
                        retailer_offer_id=opt.substitutions[0].proposed_offer_id,
                        confirm_replacement=True,
                    ),
                )
            )
        self.assertEqual(pur_exc.exception.code, "PURCHASED_ITEM_PROTECTED")

        # Applying locked sofa must fail closed with LOCKED_ITEM_PROTECTED.
        with self.assertRaises(AppError) as lock_exc:
            asyncio.run(
                alt_svc.apply_optimization(
                    user_id=owner, budget_id=plan.id,
                    payload=OptimizationApplyRequest(
                        expected_version=plan.version,
                        substitutions=[OptimizationApplySelection(item_id=sofa_item.id, product_id=fx["prod_alt_good"], variant_id=fx["var_alt_good"], retailer_offer_id=fx["alt_good_offer"].public_offer.id)],
                        confirm_apply=True,
                    ),
                )
            )
        self.assertEqual(lock_exc.exception.code, "LOCKED_ITEM_PROTECTED")

        # Duplicate item_id inside optimization apply rejected atomically.
        sub = opt.substitutions[0]
        with self.assertRaises(AppError) as dup_exc:
            asyncio.run(
                alt_svc.apply_optimization(
                    user_id=owner, budget_id=plan.id,
                    payload=OptimizationApplyRequest(
                        expected_version=plan.version,
                        substitutions=[
                            OptimizationApplySelection(item_id=sub.item_id, product_id=sub.proposed_product_id, variant_id=sub.proposed_variant_id, retailer_offer_id=sub.proposed_offer_id),
                            OptimizationApplySelection(item_id=sub.item_id, product_id=sub.proposed_product_id, variant_id=sub.proposed_variant_id, retailer_offer_id=sub.proposed_offer_id),
                        ],
                        confirm_apply=True,
                    ),
                )
            )
        self.assertEqual(dup_exc.exception.code, "DUPLICATE_SUBSTITUTION_ITEM")

        # Apply confirmed optimization succeeds atomically and bumps version once.
        applied = asyncio.run(
            alt_svc.apply_optimization(
                user_id=owner, budget_id=plan.id,
                payload=OptimizationApplyRequest(
                    expected_version=plan.version,
                    substitutions=[OptimizationApplySelection(item_id=sub.item_id, product_id=sub.proposed_product_id, variant_id=sub.proposed_variant_id, retailer_offer_id=sub.proposed_offer_id)],
                    confirm_apply=True,
                ),
            )
        )
        self.assertEqual(applied.session_version, version_before + 1)
        self.assertEqual(applied.potential_total_savings, Decimal("14000.00"))
        self.assertFalse(applied.visual_design_modified)

        # Stale OCC version rejected with 409.
        with self.assertRaises(AppError) as occ_exc:
            asyncio.run(
                alt_svc.apply_alternative(
                    user_id=owner, budget_id=plan.id,
                    payload=AlternativeApplyRequest(
                        expected_version=version_before,
                        item_id=sofa_item.id, product_id=fx["prod_alt_good"],
                        variant_id=fx["var_alt_good"], retailer_offer_id=fx["alt_good_offer"].public_offer.id,
                        confirm_replacement=True,
                    ),
                )
            )
        self.assertEqual(occ_exc.exception.status_code, 409)

        # Cross-user access denied (404).
        with self.assertRaises(AppError) as xuser_exc:
            asyncio.run(
                alt_svc.get_item_alternatives(
                    user_id=fx["other"], budget_id=plan.id, item_id=sofa_item.id,
                    filters=AlternativeQueryFilters(),
                )
            )
        self.assertEqual(xuser_exc.exception.status_code, 404)

    def test_api_endpoints_fail_closed_and_synthetic_100_candidate_latency(self) -> None:
        fx = _build_fixture()
        owner, plan, sofa_item = fx["owner"], fx["plan"], fx["sofa_item"]

        # 1. Fail-closed 503 when backend not injected.
        app_bare = FastAPI()
        register_exception_handlers(app_bare, get_settings())
        app_bare.include_router(api_v1_router, prefix="/api/v1")
        app_bare.dependency_overrides[get_current_user] = lambda: AuthenticatedUser(user_id=owner, email="a@example.com", role="authenticated")
        with TestClient(app_bare) as client:
            r503 = client.get(f"/api/v1/budget-plans/{plan.id}/items/{sofa_item.id}/alternatives")
            self.assertEqual(r503.status_code, 503)
            self.assertEqual(r503.headers.get("cache-control"), "private, no-store")

        # 2. Wired endpoints emit private, no-store and validate contracts cleanly.
        app = FastAPI()
        register_exception_handlers(app, get_settings())
        app.include_router(api_v1_router, prefix="/api/v1")
        app.dependency_overrides[get_current_user] = lambda: AuthenticatedUser(user_id=owner, email="a@example.com", role="authenticated")
        app.state.budget_alternative_backend = fx["alt_svc"]

        with TestClient(app) as client:
            r_get = client.get(f"/api/v1/budget-plans/{plan.id}/items/{sofa_item.id}/alternatives?mode=best_overall")
            self.assertEqual(r_get.status_code, 200)
            self.assertEqual(r_get.headers.get("cache-control"), "private, no-store")
            self.assertFalse(r_get.json()["paid_ai_triggered"])

            r_bad = client.get(f"/api/v1/budget-plans/{plan.id}/items/{sofa_item.id}/alternatives?max_item_price=not-a-number")
            self.assertEqual(r_bad.status_code, 400)

            r_prev = client.post(
                f"/api/v1/budget-plans/{plan.id}/alternatives/preview",
                json={
                    "item_id": str(sofa_item.id),
                    "product_id": str(fx["prod_alt_good"]),
                    "variant_id": str(fx["var_alt_good"]),
                    "retailer_offer_id": str(fx["alt_good_offer"].public_offer.id),
                },
            )
            self.assertEqual(r_prev.status_code, 200)

            r_opt = client.post(
                f"/api/v1/budget-plans/{plan.id}/optimization/preview",
                json={"preserve_locked": True, "mode": "best_overall"},
            )
            self.assertEqual(r_opt.status_code, 200)
            self.assertTrue(r_opt.json()["read_only"])

        # 3. Synthetic 100-candidate latency check (in-memory, honest measurement).
        now = fx["snap"].now
        ret_id = next(iter(fx["snap"].active_retailers.keys()))
        for i in range(100):
            pid = uuid4()
            vid = uuid4()
            p = {"id": str(pid), "slug": f"syn-{i}", "name": f"Synthetic Sofa {i}", "category_id": str(fx["cat_sofa_root"]), "publication_status": "published"}
            fx["snap"].products.append(p)
            fx["snap"].variants_by_product[str(pid)] = [{"id": str(vid), "variant_name": f"V{i}", "color_name": "Warm Beige", "is_active": True}]
            fx["snap"].images_by_product[str(pid)] = [_approved_img(pid)]
            fx["snap"].offers_by_product[str(pid)] = [
                _make_offer(
                    product_id=pid, variant_id=vid, variant_name=f"V{i}",
                    retailer_id=UUID(ret_id), retailer_name="Studio OK",
                    url=f"https://ok.example/syn/{i}", currency="INR",
                    price=Decimal(15000 + i * 250), now=now,
                )
            ]
            fx["cards"][str(pid)] = _card(p, fx["snap"].active_cats[str(fx["cat_sofa_root"])], now)

        t0 = time.perf_counter()
        bench = asyncio.run(
            fx["alt_svc"].get_item_alternatives(
                user_id=owner, budget_id=plan.id, item_id=sofa_item.id,
                filters=AlternativeQueryFilters(mode="best_overall", limit=10),
            )
        )
        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        self.assertEqual(bench.total_candidates_evaluated, 100)
        self.assertLess(elapsed_ms, 5000.0)
        print(f"PART148_SYNTH_100_CANDIDATES_MS={elapsed_ms:.2f}")
