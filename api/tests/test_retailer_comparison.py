"""Offline unit, comparability, savings, history, switching, security & API tests for PART 14.11."""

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
)
from app.schemas.public_catalogue import (
    PublicAvailabilitySummary,
    PublicCategoryRef,
    PublicMediaAsset,
    PublicProductCard,
    PublicRetailerOfferSummary,
    PublicRetailerSummary,
)
from app.schemas.retailer_comparison import (
    OfferChangeConfirmRequest,
    OfferChangePreviewRequest,
    OfferCommercialTerms,
)
from app.schemas.shopping_lists import (
    CreateShoppingListItemRequest,
    CreateShoppingListRequest,
    RecordPurchaseRequest,
)
from app.services.budget_planner import CatalogueOfferLookup, RoomBudgetService, RoomContextRecord
from app.services.public_catalogue import _EligibleOfferRecord, _Snapshot
from app.services.retailer_comparison import (
    ComparableOfferValidator,
    OfferObservationRow,
    OfferTermsMeta,
    RetailerPriceComparisonService,
    RetailerSavingsCalculationService,
    ShoppingOfferSelectionService,
)
from app.services.retailer_urls import ApprovedRetailerDomain
from app.services.shopping_lists import ShoppingListService, ShoppingRoomRef


def _make_offer(
    *,
    pid: UUID,
    vid: UUID,
    rid: UUID,
    rname: str,
    url: str,
    price: Decimal,
    now: datetime,
    currency: str = "INR",
    price_age_hours: int = 1,
    avail_age_hours: int = 1,
    delivery_included: bool | None = None,
    tax_included: bool | None = None,
    reference_price: Decimal | None = None,
    offer_status: str = "active",
    availability_status: str = "in_stock",
) -> _EligibleOfferRecord:
    p_ts = now - timedelta(hours=price_age_hours)
    a_ts = now - timedelta(hours=avail_age_hours)
    p_fresh = "fresh" if price_age_hours <= 24 else "stale"
    a_fresh = "fresh" if avail_age_hours <= 12 else "stale"
    ret = PublicRetailerSummary(id=rid, slug=rname.lower().replace(" ", "-"), name=rname, country_code="IN")
    pub = PublicRetailerOfferSummary(
        id=uuid4(),
        variant_id=vid,
        variant_name="Natural Oak",
        retailer=ret,
        product_url=url,
        currency=currency,  # type: ignore[arg-type]
        current_price=price,
        reference_price=reference_price,
        availability_status=availability_status,  # type: ignore[arg-type]
        tax_included=tax_included,
        delivery_included=delivery_included,
        price_observed_at=p_ts,
        availability_observed_at=a_ts,
        price_freshness=p_fresh,  # type: ignore[arg-type]
        availability_freshness=a_fresh,  # type: ignore[arg-type]
    )
    ev = RetailerOfferResponse(
        id=pub.id,
        product_id=pid,
        variant_id=vid,
        retailer_id=rid,
        external_product_identifier=f"ext-{pub.id}",
        product_url=url,
        currency=currency,  # type: ignore[arg-type]
        current_price=price,
        reference_price=reference_price,
        availability_status=availability_status,  # type: ignore[arg-type]
        offer_status=offer_status,  # type: ignore[arg-type]
        price_observed_at=p_ts,
        availability_observed_at=a_ts,
        price_freshness=p_fresh,  # type: ignore[arg-type]
        availability_freshness=a_fresh,  # type: ignore[arg-type]
        created_at=now,
        updated_at=now,
    )
    return _EligibleOfferRecord(public_offer=pub, price_eval=ev)


def _base_fixture():
    now = datetime.now(UTC)
    owner, other, proj, room = uuid4(), uuid4(), uuid4(), uuid4()
    cat_chair = uuid4()
    p_chair, v_oak, v_walnut = uuid4(), uuid4(), uuid4()
    r_alpha, r_beta, r_revoked = uuid4(), uuid4(), uuid4()

    off_alpha = _make_offer(
        pid=p_chair, vid=v_oak, rid=r_alpha, rname="Alpha Living",
        url="https://alpha.example/oak-chair", price=Decimal("10000.00"),
        now=now, delivery_included=True, tax_included=True,
    )
    off_beta = _make_offer(
        pid=p_chair, vid=v_oak, rid=r_beta, rname="Beta Home",
        url="https://beta.example/oak-chair", price=Decimal("8500.00"),
        now=now, delivery_included=False, tax_included=True,
    )
    off_other_variant = _make_offer(
        pid=p_chair, vid=v_walnut, rid=r_beta, rname="Beta Home",
        url="https://beta.example/walnut-chair", price=Decimal("5000.00"),
        now=now, delivery_included=True,
    )
    off_usd = _make_offer(
        pid=p_chair, vid=v_oak, rid=r_beta, rname="Beta Home",
        url="https://beta.example/oak-chair-usd", price=Decimal("100.00"),
        now=now, currency="USD", delivery_included=True,
    )
    off_revoked = _make_offer(
        pid=p_chair, vid=v_oak, rid=r_revoked, rname="Revoked Shop",
        url="https://revoked.example/oak-chair", price=Decimal("3000.00"),
        now=now, delivery_included=True,
    )

    cat_map = {str(cat_chair): {"id": str(cat_chair), "slug": "chairs", "name": "Chairs", "parent_id": None, "is_active": True}}
    prod = {"id": str(p_chair), "slug": "oak-chair", "name": "Oak Dining Chair", "category_id": str(cat_chair), "publication_status": "published"}
    draft_prod_id = uuid4()
    draft_prod = {"id": str(draft_prod_id), "slug": "draft-chair", "name": "Draft Chair", "category_id": str(cat_chair), "publication_status": "draft"}

    snap = _Snapshot(
        now=now,
        active_cats=cat_map,
        active_brands={},
        active_styles={},
        active_retailers={
            str(r_alpha): {"id": str(r_alpha), "name": "Alpha Living", "is_active": True},
            str(r_beta): {"id": str(r_beta), "name": "Beta Home", "is_active": True},
            str(r_revoked): {"id": str(r_revoked), "name": "Revoked Shop", "is_active": True},
        },
        domains_by_retailer={
            str(r_alpha): [ApprovedRetailerDomain(hostname="alpha.example", allow_subdomains=False, verification_status="verified", is_active=True)],
            str(r_beta): [ApprovedRetailerDomain(hostname="beta.example", allow_subdomains=False, verification_status="verified", is_active=True)],
            str(r_revoked): [ApprovedRetailerDomain(hostname="revoked.example", allow_subdomains=False, verification_status="revoked", is_active=False)],
        },
        products=[prod, draft_prod],
        variants_by_product={
            str(p_chair): [
                {"id": str(v_oak), "variant_name": "Natural Oak", "is_active": True},
                {"id": str(v_walnut), "variant_name": "Walnut", "is_active": True},
            ],
            str(draft_prod_id): [{"id": str(uuid4()), "variant_name": "Draft", "is_active": True}],
        },
        images_by_product={str(p_chair): [{"id": str(uuid4()), "product_id": str(p_chair), "is_public_eligible": True, "media_status": "ready", "rights_status": "licensed"}]},
        offers_by_product={str(p_chair): [off_alpha, off_beta, off_other_variant, off_usd, off_revoked]},
        styles_by_product={},
        rooms_by_product={},
        attr_defs={},
        prod_attrs_by_product={},
    )
    comp = RetailerPriceComparisonService(snap)
    comp.register_offer_terms(
        off_alpha.public_offer.id,
        OfferTermsMeta(package_quantity=1, product_condition="new", pricing_basis="unit", mandatory_additional_charge=Decimal("0.00")),
    )
    comp.register_offer_terms(
        off_beta.public_offer.id,
        OfferTermsMeta(package_quantity=1, product_condition="new", pricing_basis="unit", shipping_charge=Decimal("800.00"), mandatory_additional_charge=Decimal("200.00")),
    )

    card = PublicProductCard(
        id=p_chair,
        slug="oak-chair",
        name="Oak Dining Chair",
        category=PublicCategoryRef(id=cat_chair, slug="chairs", name="Chairs"),
        primary_image=PublicMediaAsset(alt_text="Oak Dining Chair", full_url="https://cdn.ruumivo.example/c.webp", expires_in=3600),
        availability_summary=PublicAvailabilitySummary(status="in_stock", freshness="fresh", eligible_offer_count=2, eligible_retailer_count=2, last_observed_at=now),
        eligible_variant_count=2,
        updated_at=now,
    )
    budget_svc = RoomBudgetService()
    budget_svc.register_room(RoomContextRecord(project_id=proj, room_id=room, user_id=owner, room_type="dining_room", preferred_currency="INR"))
    budget_svc.register_category(cat_chair, "Chairs")
    budget_svc.register_offer(CatalogueOfferLookup(
        product_id=p_chair, variant_id=v_oak, offer_id=off_alpha.public_offer.id,
        category_id=cat_chair, item_name="Oak Dining Chair", unit_price=Decimal("10000.00"),
        currency="INR", observed_at=now, is_eligible=True,
    ))
    budget_svc.register_offer(CatalogueOfferLookup(
        product_id=p_chair, variant_id=v_oak, offer_id=off_beta.public_offer.id,
        category_id=cat_chair, item_name="Oak Dining Chair", unit_price=Decimal("8500.00"),
        currency="INR", observed_at=now, is_eligible=True,
    ))
    plan = budget_svc.create_plan(user_id=owner, project_id=proj, room_id=room, payload=CreateBudgetPlanRequest(name="Dining Budget", total_budget=Decimal("50000.00")))
    budget_svc.replace_allocations(user_id=owner, budget_id=plan.id, expected_version=plan.version, allocations=[BudgetAllocationInput(category_id=cat_chair, allocated_amount=Decimal("40000.00"))])
    plan = budget_svc.get_plan(user_id=owner, budget_id=plan.id)

    shopping_svc = ShoppingListService(snapshot=snap, product_cards={str(p_chair): card}, budget_service=budget_svc)
    shopping_svc.register_room(ShoppingRoomRef(project_id=proj, room_id=room, user_id=owner, name="Dining Room", currency="INR"))
    selection_svc = ShoppingOfferSelectionService(comparison=comp, budget_service=budget_svc, shopping_service=shopping_svc)

    return {
        "now": now, "owner": owner, "other": other, "proj": proj, "room": room,
        "cat_chair": cat_chair, "p_chair": p_chair, "v_oak": v_oak, "v_walnut": v_walnut,
        "r_alpha": r_alpha, "r_beta": r_beta, "r_revoked": r_revoked,
        "off_alpha": off_alpha, "off_beta": off_beta, "off_other_variant": off_other_variant,
        "off_usd": off_usd, "off_revoked": off_revoked,
        "snap": snap, "comp": comp, "budget_svc": budget_svc, "plan": plan,
        "shopping_svc": shopping_svc, "selection_svc": selection_svc,
    }


def _make_app(comp: RetailerPriceComparisonService | None, sel: ShoppingOfferSelectionService | None, user_id: UUID) -> FastAPI:
    app = FastAPI()
    register_exception_handlers(app, get_settings())
    app.include_router(api_v1_router, prefix="/api/v1")
    app.state.retailer_comparison_backend = comp
    app.state.offer_selection_backend = sel

    async def _fake_user() -> AuthenticatedUser:
        return AuthenticatedUser(user_id=user_id, email="owner@ruumivo.example", role="authenticated")

    app.dependency_overrides[get_current_user] = _fake_user
    return app


class TestRetailerPriceComparison(unittest.TestCase):
    def test_exact_variant_currency_domain_filtering_and_delivered_savings(self) -> None:
        fx = _base_fixture()
        comp: RetailerPriceComparisonService = fx["comp"]
        res = asyncio.run(
            comp.compare_variant_offers(
                slug="oak-chair",
                variant_id=fx["v_oak"],
                currency="INR",
                requested_quantity=2,
                baseline_offer_id=fx["off_alpha"].public_offer.id,
                sort_by="lowest_delivered_total",
            )
        )
        # Only alpha & beta match exact variant + INR + verified active domain.
        self.assertEqual(res.eligible_offer_count, 2)
        self.assertEqual(res.comparable_offer_count, 2)
        self.assertEqual(res.excluded_incomparable_count, 0)
        self.assertFalse(res.paid_ai_triggered)
        self.assertEqual(res.lowest_fresh_recorded_price, Decimal("8500.00"))
        # Alpha delivered total: 2*10000 + 0 = 20000.00
        # Beta delivered total: 2*8500 + 800 + 200 = 18000.00 -> savings 2000.00 (10.00%)
        self.assertEqual(res.lowest_known_delivered_total, Decimal("18000.00"))
        beta = res.offers[0]
        self.assertEqual(beta.retailer_name, "Beta Home")
        self.assertTrue(beta.is_lowest_recorded_price)
        self.assertEqual(beta.comparable_delivered_total, Decimal("18000.00"))
        self.assertEqual(beta.potential_savings_vs_baseline, Decimal("2000.00"))
        self.assertEqual(beta.potential_savings_percentage, Decimal("10.00"))
        self.assertEqual(beta.savings_basis, "delivered_total")

    def test_incomparable_terms_and_unknown_charges_never_treated_as_zero(self) -> None:
        fx = _base_fixture()
        now, p_chair, v_oak, r_alpha = fx["now"], fx["p_chair"], fx["v_oak"], fx["r_alpha"]
        off_pack4 = _make_offer(pid=p_chair, vid=v_oak, rid=r_alpha, rname="Alpha Pack", url="https://alpha.example/p4", price=Decimal("6000.00"), now=now)
        off_openbox = _make_offer(pid=p_chair, vid=v_oak, rid=r_alpha, rname="Alpha OpenBox", url="https://alpha.example/ob", price=Decimal("5500.00"), now=now)
        off_set = _make_offer(pid=p_chair, vid=v_oak, rid=r_alpha, rname="Alpha Set", url="https://alpha.example/set", price=Decimal("5200.00"), now=now)
        off_unk = _make_offer(pid=p_chair, vid=v_oak, rid=r_alpha, rname="Alpha Unknown", url="https://alpha.example/unk", price=Decimal("9000.00"), now=now)
        fx["snap"].offers_by_product[str(p_chair)].extend([off_pack4, off_openbox, off_set, off_unk])
        comp: RetailerPriceComparisonService = fx["comp"]
        comp.register_offer_terms(off_pack4.public_offer.id, OfferTermsMeta(package_quantity=4, product_condition="new", pricing_basis="unit", mandatory_additional_charge=Decimal("0.00")))
        comp.register_offer_terms(off_openbox.public_offer.id, OfferTermsMeta(package_quantity=1, product_condition="open_box", pricing_basis="unit", mandatory_additional_charge=Decimal("0.00")))
        comp.register_offer_terms(off_set.public_offer.id, OfferTermsMeta(package_quantity=1, product_condition="new", pricing_basis="set", mandatory_additional_charge=Decimal("0.00")))
        # off_unk has no shipping / mandatory charges -> delivered total must be None!

        res = asyncio.run(
            comp.compare_variant_offers(
                slug="oak-chair", variant_id=v_oak, currency="INR", baseline_offer_id=fx["off_alpha"].public_offer.id
            )
        )
        by_id = {o.offer_id: o for o in res.offers}
        self.assertEqual(res.excluded_incomparable_count, 3)
        for bad_off in (off_pack4, off_openbox, off_set):
            entry = by_id[bad_off.public_offer.id]
            self.assertFalse(entry.is_comparable_to_baseline)
            self.assertFalse(entry.is_lowest_recorded_price)
            self.assertIsNone(entry.potential_savings_vs_baseline)
            self.assertEqual(entry.savings_basis, "unavailable")

        unk = by_id[off_unk.public_offer.id]
        self.assertTrue(unk.has_unknown_commercial_terms)
        self.assertIsNone(unk.comparable_delivered_total)
        # Never mixes delivered total with product subtotal.
        self.assertEqual(unk.savings_basis, "product_subtotal")

        # Direct unit check for zero baseline (no divide-by-zero) and unknown charge math.
        sub, addl, total, reason = RetailerSavingsCalculationService.compute_totals(
            unit_price=Decimal("1000.00"), quantity=2, terms=OfferCommercialTerms(delivery_included=False)
        )
        self.assertEqual(sub, Decimal("2000.00"))
        self.assertIsNone(addl)
        self.assertIsNone(total)
        self.assertIsNotNone(reason)
        diff, pct, basis = RetailerSavingsCalculationService.compute_savings(
            baseline_subtotal=Decimal("0.00"), baseline_delivered=Decimal("0.00"),
            cand_subtotal=Decimal("100.00"), cand_delivered=Decimal("100.00"), is_comparable=True,
        )
        self.assertEqual(diff, Decimal("-100.00"))
        self.assertIsNone(pct)
        self.assertEqual(basis, "delivered_total")

    def test_stale_offer_cannot_hold_lowest_recorded_price_badge(self) -> None:
        fx = _base_fixture()
        now, p_chair, v_oak, r_beta = fx["now"], fx["p_chair"], fx["v_oak"], fx["r_beta"]
        stale_cheap = _make_offer(
            pid=p_chair, vid=v_oak, rid=r_beta, rname="Beta Stale",
            url="https://beta.example/stale", price=Decimal("4000.00"),
            now=now, price_age_hours=48, avail_age_hours=24, delivery_included=True,
        )
        fx["snap"].offers_by_product[str(p_chair)].append(stale_cheap)
        res = asyncio.run(fx["comp"].compare_variant_offers(slug="oak-chair", variant_id=v_oak, currency="INR"))
        by_id = {o.offer_id: o for o in res.offers}
        self.assertFalse(by_id[stale_cheap.public_offer.id].is_lowest_recorded_price)
        self.assertEqual(by_id[stale_cheap.public_offer.id].price_freshness, "stale")
        self.assertEqual(res.lowest_fresh_recorded_price, Decimal("8500.00"))
        self.assertTrue(by_id[fx["off_beta"].public_offer.id].is_lowest_recorded_price)

    def test_price_history_real_observations_and_insufficient_history(self) -> None:
        fx = _base_fixture()
        comp: RetailerPriceComparisonService = fx["comp"]
        now = fx["now"]
        off_id = fx["off_beta"].public_offer.id
        comp.register_observations(
            off_id,
            [
                OfferObservationRow(observation_id=uuid4(), offer_id=off_id, currency="INR", observed_price=Decimal("9200.00"), observed_reference_price=None, observed_availability="in_stock", observed_at=now - timedelta(days=10)),
                OfferObservationRow(observation_id=uuid4(), offer_id=off_id, currency="INR", observed_price=Decimal("8100.00"), observed_reference_price=None, observed_availability="in_stock", observed_at=now - timedelta(days=5)),
                OfferObservationRow(observation_id=uuid4(), offer_id=off_id, currency="USD", observed_price=Decimal("99.00"), observed_reference_price=None, observed_availability="in_stock", observed_at=now - timedelta(days=3)),
                OfferObservationRow(observation_id=uuid4(), offer_id=off_id, currency="INR", observed_price=Decimal("8500.00"), observed_reference_price=None, observed_availability="in_stock", observed_at=now - timedelta(days=1)),
            ],
        )
        hist = asyncio.run(comp.get_offer_price_history(offer_id=off_id))
        self.assertTrue(hist.has_sufficient_history)
        self.assertEqual(hist.observation_count, 3)  # USD row excluded
        self.assertEqual(hist.historical_lowest_recorded_price, Decimal("8100.00"))
        self.assertEqual(hist.historical_highest_recorded_price, Decimal("9200.00"))
        self.assertEqual(hist.current_recorded_price, Decimal("8500.00"))

        # Single-observation/empty offer returns insufficient history honestly.
        empty_hist = asyncio.run(comp.get_offer_price_history(offer_id=fx["off_alpha"].public_offer.id))
        self.assertFalse(empty_hist.has_sufficient_history)
        self.assertEqual(empty_hist.observation_count, 0)
        self.assertIsNotNone(empty_hist.unavailable_reason)

        # Revoked-domain offer returns 404.
        with self.assertRaises(AppError) as ctx:
            asyncio.run(comp.get_offer_price_history(offer_id=fx["off_revoked"].public_offer.id))
        self.assertEqual(ctx.exception.status_code, 404)

    def test_unpublished_product_returns_404(self) -> None:
        fx = _base_fixture()
        with self.assertRaises(AppError) as ctx:
            asyncio.run(fx["comp"].compare_variant_offers(slug="draft-chair", variant_id=uuid4()))
        self.assertEqual(ctx.exception.status_code, 404)

    def test_offer_change_preview_confirm_preserves_partial_purchases_occ_and_cross_user(self) -> None:
        fx = _base_fixture()
        owner, other, proj, room = fx["owner"], fx["other"], fx["proj"], fx["room"]
        shopping_svc: ShoppingListService = fx["shopping_svc"]
        budget_svc: RoomBudgetService = fx["budget_svc"]
        sel: ShoppingOfferSelectionService = fx["selection_svc"]
        plan = fx["plan"]

        sl = asyncio.run(shopping_svc.create_shopping_list(user_id=owner, project_id=proj, room_id=room, payload=CreateShoppingListRequest(name="Chairs", budget_plan_id=plan.id)))
        item = asyncio.run(shopping_svc.add_item(user_id=owner, list_id=sl.id, payload=CreateShoppingListItemRequest(
            expected_version=sl.version,
            item_name="Oak Dining Chair", product_id=fx["p_chair"], variant_id=fx["v_oak"],
            retailer_offer_id=fx["off_alpha"].public_offer.id, category_id=fx["cat_chair"], quantity=4,
        )))
        # Purchase 1 unit already at 10000 -> remaining quantity is 3.
        asyncio.run(shopping_svc.record_purchase(user_id=owner, list_id=sl.id, item_id=item.id, payload=RecordPurchaseRequest(
            expected_version=sl.version + 1, quantity=1, actual_unit_price=Decimal("10000.00"), idempotency_key="buy-one-chair",
        )))
        sl_after_buy = asyncio.run(shopping_svc.get_shopping_list(user_id=owner, list_id=sl.id))

        # Reject different variant offer.
        with self.assertRaises(AppError) as vm:
            asyncio.run(sel.preview_shopping_list_offer_change(
                user_id=owner, list_id=sl.id, item_id=item.id,
                payload=OfferChangePreviewRequest(new_retailer_offer_id=fx["off_other_variant"].public_offer.id),
            ))
        self.assertEqual(vm.exception.code, "VARIANT_MISMATCH")

        # Reject USD offer on INR shopping list.
        with self.assertRaises(AppError) as cm:
            asyncio.run(sel.preview_shopping_list_offer_change(
                user_id=owner, list_id=sl.id, item_id=item.id,
                payload=OfferChangePreviewRequest(new_retailer_offer_id=fx["off_usd"].public_offer.id),
            ))
        self.assertEqual(cm.exception.code, "CURRENCY_MISMATCH")

        # Cross-user rejected with 404.
        with self.assertRaises(AppError) as cu:
            asyncio.run(sel.preview_shopping_list_offer_change(
                user_id=other, list_id=sl.id, item_id=item.id,
                payload=OfferChangePreviewRequest(new_retailer_offer_id=fx["off_beta"].public_offer.id),
            ))
        self.assertEqual(cu.exception.status_code, 404)

        # Preview applies strictly to remaining 3 units: 3*(10000 - 8500) = 4500.00
        prev = asyncio.run(sel.preview_shopping_list_offer_change(
            user_id=owner, list_id=sl.id, item_id=item.id,
            payload=OfferChangePreviewRequest(new_retailer_offer_id=fx["off_beta"].public_offer.id),
        ))
        self.assertEqual(prev.remaining_quantity, 3)
        self.assertEqual(prev.potential_savings, Decimal("4500.00"))
        self.assertFalse(prev.visual_design_modified)
        self.assertFalse(prev.paid_ai_triggered)

        # Stale version fails 409.
        with self.assertRaises(AppError) as occ:
            asyncio.run(sel.confirm_shopping_list_offer_change(
                user_id=owner, list_id=sl.id, item_id=item.id,
                payload=OfferChangeConfirmRequest(expected_version=sl_after_buy.version - 1, new_retailer_offer_id=fx["off_beta"].public_offer.id, confirm_change=True),
            ))
        self.assertEqual(occ.exception.status_code, 409)

        conf = asyncio.run(sel.confirm_shopping_list_offer_change(
            user_id=owner, list_id=sl.id, item_id=item.id,
            payload=OfferChangeConfirmRequest(expected_version=sl_after_buy.version, new_retailer_offer_id=fx["off_beta"].public_offer.id, confirm_change=True),
        ))
        self.assertEqual(conf.updated_item.retailer_offer_id, fx["off_beta"].public_offer.id)
        self.assertEqual(conf.updated_item.purchased_quantity, 1)
        self.assertEqual(conf.updated_item.remaining_quantity, 3)
        self.assertEqual(conf.potential_savings, Decimal("4500.00"))

        # Budget offer-change preview & confirm preserves plan totals without duplicating items.
        b_item = budget_svc.add_item(
            user_id=owner,
            budget_id=plan.id,
            payload=CreateBudgetItemRequest(
                expected_version=plan.version,
                item_name="Oak Dining Chair", category_id=fx["cat_chair"], quantity=2,
                product_id=fx["p_chair"], variant_id=fx["v_oak"], retailer_offer_id=fx["off_alpha"].public_offer.id,
            ),
        )
        plan_v = budget_svc.get_plan(user_id=owner, budget_id=plan.id)
        b_prev = asyncio.run(sel.preview_budget_offer_change(
            user_id=owner, budget_id=plan.id, item_id=b_item.id,
            payload=OfferChangePreviewRequest(new_retailer_offer_id=fx["off_beta"].public_offer.id),
        ))
        self.assertEqual(b_prev.potential_savings, Decimal("3000.00"))
        self.assertEqual(b_prev.projected_budget_before, Decimal("20000.00"))
        self.assertEqual(b_prev.projected_budget_after, Decimal("17000.00"))
        b_conf = asyncio.run(sel.confirm_budget_offer_change(
            user_id=owner, budget_id=plan.id, item_id=b_item.id,
            payload=OfferChangeConfirmRequest(expected_version=plan_v.version, new_retailer_offer_id=fx["off_beta"].public_offer.id, confirm_change=True),
        ))
        self.assertEqual(b_conf.updated_item.retailer_offer_id, fx["off_beta"].public_offer.id)
        self.assertEqual(b_conf.summary.projected_total_expenditure, Decimal("17000.00"))

    def test_http_endpoints_fail_closed_503_and_no_store(self) -> None:
        fx = _base_fixture()
        # 503 when backends missing
        unwired = TestClient(_make_app(None, None, fx["owner"]))
        r1 = unwired.get(f"/api/v1/catalogue/products/oak-chair/variants/{fx['v_oak']}/price-comparison")
        self.assertEqual(r1.status_code, 503)
        self.assertEqual(r1.headers.get("cache-control"), "private, no-store")
        r2 = unwired.get(f"/api/v1/catalogue/offers/{fx['off_alpha'].public_offer.id}/price-history")
        self.assertEqual(r2.status_code, 503)
        r3 = unwired.post(f"/api/v1/shopping-lists/{uuid4()}/items/{uuid4()}/offer-change/preview", json={"new_retailer_offer_id": str(uuid4())})
        self.assertEqual(r3.status_code, 503)
        r4 = unwired.post(f"/api/v1/budget-plans/{uuid4()}/items/{uuid4()}/offer-change/confirm", json={"expected_version": 1, "new_retailer_offer_id": str(uuid4()), "confirm_change": True})
        self.assertEqual(r4.status_code, 503)

        # Wired smoke check
        wired = TestClient(_make_app(fx["comp"], fx["selection_svc"], fx["owner"]))
        ok = wired.get(f"/api/v1/catalogue/products/oak-chair/variants/{fx['v_oak']}/price-comparison?currency=INR&quantity=1")
        self.assertEqual(ok.status_code, 200)
        self.assertEqual(ok.headers.get("cache-control"), "private, no-store")
        self.assertEqual(ok.json()["paid_ai_triggered"], False)

    def test_synthetic_60_offer_comparison_benchmark(self) -> None:
        fx = _base_fixture()
        now, p_chair, v_oak, r_alpha = fx["now"], fx["p_chair"], fx["v_oak"], fx["r_alpha"]
        extra = [
            _make_offer(
                pid=p_chair, vid=v_oak, rid=r_alpha, rname=f"Retailer {i:02d}",
                url=f"https://alpha.example/item-{i}", price=Decimal(f"{7000 + i * 100}.00"),
                now=now, delivery_included=(i % 2 == 0),
            )
            for i in range(60)
        ]
        fx["snap"].offers_by_product[str(p_chair)].extend(extra)
        comp: RetailerPriceComparisonService = fx["comp"]
        for o in extra:
            comp.register_offer_terms(
                o.public_offer.id,
                OfferTermsMeta(package_quantity=1, product_condition="new", pricing_basis="unit", shipping_charge=Decimal("250.00"), mandatory_additional_charge=Decimal("0.00")),
            )
        t0 = time.perf_counter()
        res = asyncio.run(comp.compare_variant_offers(slug="oak-chair", variant_id=v_oak, currency="INR", requested_quantity=2, limit=50))
        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        print(f"PART1411_SYNTH_OFFERS_MS={elapsed_ms:.2f}")
        self.assertEqual(res.eligible_offer_count, 62)
        self.assertEqual(len(res.offers), 50)
