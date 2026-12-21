"""Offline unit, partial-purchase, budget-sync, security & API tests for PART 14.10."""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime, timedelta
from decimal import Decimal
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
from app.schemas.budget import BudgetAllocationInput, CreateBudgetPlanRequest
from app.schemas.public_catalogue import (
    PublicAvailabilitySummary,
    PublicCategoryRef,
    PublicMediaAsset,
    PublicProductCard,
    PublicRetailerOfferSummary,
    PublicRetailerSummary,
)
from app.schemas.shopping_lists import (
    BudgetSyncConfirmRequest,
    BudgetSyncPreviewRequest,
    CorrectPurchaseRequest,
    CreateShoppingListItemRequest,
    CreateShoppingListRequest,
    RecordPurchaseRequest,
    ShoppingListImportPreviewRequest,
    ShoppingPriceRefreshRequest,
    UpdateShoppingListItemRequest,
)
from app.services.budget_planner import RoomBudgetService, RoomContextRecord
from app.services.public_catalogue import _EligibleOfferRecord, _Snapshot
from app.services.retailer_urls import ApprovedRetailerDomain
from app.services.shopping_lists import ShoppingListService, ShoppingRoomRef


def _make_offer(*, pid: UUID, vid: UUID, rid: UUID, rname: str, url: str, price: Decimal, now: datetime, fresh: bool = True) -> _EligibleOfferRecord:
    ts = now if fresh else now - timedelta(hours=48)
    ret = PublicRetailerSummary(id=rid, slug="ret", name=rname, country_code="IN")
    pub = PublicRetailerOfferSummary(
        id=uuid4(), variant_id=vid, variant_name="Oak", retailer=ret, product_url=url,
        currency="INR", current_price=price, availability_status="in_stock",
        price_observed_at=ts, availability_observed_at=ts,
        price_freshness="fresh" if fresh else "stale",
        availability_freshness="fresh" if fresh else "stale",
    )
    ev = RetailerOfferResponse(
        id=pub.id, product_id=pid, variant_id=vid, retailer_id=rid,
        external_product_identifier=f"e-{pub.id}", product_url=url,
        currency="INR", current_price=price, availability_status="in_stock", offer_status="active",
        price_observed_at=ts, availability_observed_at=ts,
        price_freshness="fresh" if fresh else "stale",
        availability_freshness="fresh" if fresh else "stale",
        created_at=now, updated_at=now,
    )
    return _EligibleOfferRecord(public_offer=pub, price_eval=ev)


def _fixture():
    now = datetime.now(UTC)
    owner, other, proj, room = uuid4(), uuid4(), uuid4(), uuid4()
    cat_chair = uuid4()
    ret_ok = uuid4()
    p_chair, v_chair = uuid4(), uuid4()
    cat_map = {str(cat_chair): {"id": str(cat_chair), "slug": "chairs", "name": "Chairs", "parent_id": None, "is_active": True}}
    prod = {"id": str(p_chair), "slug": "oak-chair", "name": "Oak Dining Chair", "category_id": str(cat_chair), "publication_status": "published"}
    off = _make_offer(pid=p_chair, vid=v_chair, rid=ret_ok, rname="Craft Studio", url="https://craft.example/chair", price=Decimal("5000.00"), now=now)
    snap = _Snapshot(
        now=now, active_cats=cat_map, active_brands={}, active_styles={},
        active_retailers={str(ret_ok): {"id": str(ret_ok), "name": "Craft Studio", "is_active": True}},
        domains_by_retailer={str(ret_ok): [ApprovedRetailerDomain(hostname="craft.example", allow_subdomains=False, verification_status="verified", is_active=True)]},
        products=[prod],
        variants_by_product={str(p_chair): [{"id": str(v_chair), "variant_name": "Natural Oak", "is_active": True}]},
        images_by_product={str(p_chair): [{"id": str(uuid4()), "product_id": str(p_chair), "is_public_eligible": True, "media_status": "ready", "rights_status": "licensed"}]},
        offers_by_product={str(p_chair): [off]},
        styles_by_product={}, rooms_by_product={}, attr_defs={}, prod_attrs_by_product={},
    )
    card = PublicProductCard(
        id=p_chair, slug="oak-chair", name="Oak Dining Chair",
        category=PublicCategoryRef(id=cat_chair, slug="chairs", name="Chairs"),
        primary_image=PublicMediaAsset(alt_text="Oak Dining Chair", full_url="https://cdn.ruumivo.example/c.webp", expires_in=3600),
        availability_summary=PublicAvailabilitySummary(status="in_stock", freshness="fresh", eligible_offer_count=1, eligible_retailer_count=1, last_observed_at=now),
        eligible_variant_count=1, updated_at=now,
    )
    budget_svc = RoomBudgetService()
    budget_svc.register_room(RoomContextRecord(project_id=proj, room_id=room, user_id=owner, room_type="dining_room", preferred_currency="INR"))
    budget_svc.register_category(cat_chair, "Chairs")
    plan = budget_svc.create_plan(user_id=owner, project_id=proj, room_id=room, payload=CreateBudgetPlanRequest(name="Dining Budget", total_budget=Decimal("30000.00")))
    budget_svc.replace_allocations(user_id=owner, budget_id=plan.id, expected_version=plan.version, allocations=[BudgetAllocationInput(category_id=cat_chair, allocated_amount=Decimal("22000.00"))])
    plan = budget_svc.get_plan(user_id=owner, budget_id=plan.id)

    svc = ShoppingListService(snapshot=snap, product_cards={str(p_chair): card}, budget_service=budget_svc)
    svc.register_room(ShoppingRoomRef(project_id=proj, room_id=room, user_id=owner, name="Dining Room", currency="INR"))
    return {
        "svc": svc, "budget_svc": budget_svc, "plan": plan, "snap": snap,
        "owner": owner, "other": other, "proj": proj, "room": room,
        "cat_chair": cat_chair, "p_chair": p_chair, "v_chair": v_chair, "off": off,
    }


class TestRoomShoppingLists(unittest.TestCase):
    def test_partial_purchase_correction_history_and_budget_sync(self) -> None:
        fx = _fixture()
        svc: ShoppingListService = fx["svc"]
        budget_svc: RoomBudgetService = fx["budget_svc"]
        owner, proj, room, plan = fx["owner"], fx["proj"], fx["room"], fx["plan"]

        sl = asyncio.run(svc.create_shopping_list(user_id=owner, project_id=proj, room_id=room, payload=CreateShoppingListRequest(name="Dining Buy List", budget_plan_id=plan.id)))
        item = asyncio.run(
            svc.add_item(
                user_id=owner, list_id=sl.id,
                payload=CreateShoppingListItemRequest(
                    expected_version=sl.version, item_name="Oak Dining Chair", quantity=4,
                    product_id=fx["p_chair"], variant_id=fx["v_chair"], retailer_offer_id=fx["off"].public_offer.id,
                ),
            )
        )
        self.assertEqual(item.estimated_unit_price, Decimal("5000.00"))
        self.assertTrue(item.retailer_url_verified)

        # Duplicate catalogue entry rejected cleanly.
        sl = asyncio.run(svc.get_shopping_list(user_id=owner, list_id=sl.id))
        with self.assertRaises(AppError) as dup_exc:
            asyncio.run(
                svc.add_item(
                    user_id=owner, list_id=sl.id,
                    payload=CreateShoppingListItemRequest(
                        expected_version=sl.version, item_name="Oak Dining Chair", quantity=1,
                        product_id=fx["p_chair"], variant_id=fx["v_chair"], retailer_offer_id=fx["off"].public_offer.id,
                    ),
                )
            )
        self.assertEqual(dup_exc.exception.code, "DUPLICATE_SHOPPING_ITEM")

        # Partial purchase: 2 of 4 chairs @ 4800.00 + 300.00 shipping = 9900.00 confirmed.
        after_p1 = asyncio.run(
            svc.record_purchase(
                user_id=owner, list_id=sl.id, item_id=item.id,
                payload=RecordPurchaseRequest(
                    expected_version=sl.version, quantity=2,
                    actual_unit_price=Decimal("4800.00"), additional_cost=Decimal("300.00"),
                    idempotency_key="idem-chair-p1",
                ),
            )
        )
        self.assertEqual(after_p1.purchase_status, "partially_purchased")
        self.assertEqual(after_p1.purchased_quantity, 2)
        self.assertEqual(after_p1.remaining_quantity, 2)
        self.assertEqual(after_p1.confirmed_purchase_expenditure, Decimal("9900.00"))
        self.assertEqual(after_p1.estimated_remaining_expenditure, Decimal("10000.00"))

        # Idempotent retry must NOT duplicate purchase record!
        sl = asyncio.run(svc.get_shopping_list(user_id=owner, list_id=sl.id))
        replay = asyncio.run(
            svc.record_purchase(
                user_id=owner, list_id=sl.id, item_id=item.id,
                payload=RecordPurchaseRequest(
                    expected_version=sl.version, quantity=2,
                    actual_unit_price=Decimal("4800.00"), additional_cost=Decimal("300.00"),
                    idempotency_key="idem-chair-p1",
                ),
            )
        )
        self.assertEqual(len(replay.purchase_records), 1)

        # Overflow purchase rejected (2 + 3 > 4).
        with self.assertRaises(AppError) as ov_exc:
            asyncio.run(
                svc.record_purchase(
                    user_id=owner, list_id=sl.id, item_id=item.id,
                    payload=RecordPurchaseRequest(expected_version=sl.version, quantity=3, actual_unit_price=Decimal("4800.00")),
                )
            )
        self.assertEqual(ov_exc.exception.code, "PURCHASE_QTY_EXCEEDS_REQUESTED")

        # Cannot shrink quantity below purchased_quantity (1 < 2).
        with self.assertRaises(AppError) as sh_exc:
            asyncio.run(svc.update_item(user_id=owner, list_id=sl.id, item_id=item.id, payload=UpdateShoppingListItemRequest(expected_version=sl.version, quantity=1)))
        self.assertEqual(sh_exc.exception.code, "QUANTITY_BELOW_PURCHASED")

        # Cannot hard-delete item with purchase records.
        with self.assertRaises(AppError) as del_exc:
            asyncio.run(svc.delete_item(user_id=owner, list_id=sl.id, item_id=item.id, expected_version=sl.version))
        self.assertEqual(del_exc.exception.code, "ITEM_HAS_PURCHASE_HISTORY")

        # Summary reports quantity-based completion (50.00%) and projected total = 9900 + 10000 = 19900.
        summary = asyncio.run(svc.get_summary(user_id=owner, list_id=sl.id))
        self.assertEqual(summary.completion_basis, "quantity")
        self.assertEqual(summary.purchase_completion_percentage, Decimal("50.00"))
        self.assertEqual(summary.confirmed_purchase_expenditure, Decimal("9900.00"))
        self.assertEqual(summary.estimated_remaining_expenditure, Decimal("10000.00"))
        self.assertEqual(summary.projected_total_expenditure, Decimal("19900.00"))

        # Budget sync preserves partial purchase status (NOT silently marked purchased!) and zero double-counting!
        bp = asyncio.run(svc.budget_sync_preview(user_id=owner, list_id=sl.id, payload=BudgetSyncPreviewRequest(budget_plan_id=plan.id)))
        self.assertEqual(bp.rows[0].action, "create_budget_item")
        self.assertEqual(bp.rows[0].purchase_status, "partially_purchased")
        sync_res = asyncio.run(
            svc.budget_sync_confirm(
                user_id=owner, list_id=sl.id,
                payload=BudgetSyncConfirmRequest(
                    budget_plan_id=plan.id,
                    expected_list_version=bp.shopping_list_version,
                    expected_budget_version=bp.budget_plan_version,
                    item_ids=[item.id], confirm_sync=True,
                ),
            )
        )
        self.assertEqual(sync_res.created_budget_item_count, 1)
        bsum = budget_svc.get_summary(user_id=owner, budget_id=plan.id)
        self.assertEqual(bsum.confirmed_purchase_subtotal, Decimal("9900.00"))
        self.assertEqual(bsum.remaining_planned_expenditure, Decimal("10000.00"))
        self.assertEqual(bsum.projected_total_expenditure, Decimal("19900.00"))
        self.assertEqual(bsum.remaining_budget, Decimal("10100.00"))

        # Correct purchase record -> recalc updates cleanly.
        sl = asyncio.run(svc.get_shopping_list(user_id=owner, list_id=sl.id))
        pur_id = after_p1.purchase_records[0].id
        corr = asyncio.run(
            svc.correct_purchase(
                user_id=owner, list_id=sl.id, item_id=item.id, purchase_id=pur_id,
                payload=CorrectPurchaseRequest(expected_version=sl.version, actual_unit_price=Decimal("4900.00")),
            )
        )
        self.assertEqual(corr.confirmed_purchase_expenditure, Decimal("10100.00"))

        # Cross-user access denied (404).
        with self.assertRaises(AppError) as xu:
            asyncio.run(svc.get_shopping_list(user_id=fx["other"], list_id=sl.id))
        self.assertEqual(xu.exception.status_code, 404)

    def test_api_fail_closed_and_wired_endpoints(self) -> None:
        fx = _fixture()
        owner, proj, room = fx["owner"], fx["proj"], fx["room"]
        app_bare = FastAPI()
        register_exception_handlers(app_bare, get_settings())
        app_bare.include_router(api_v1_router, prefix="/api/v1")
        app_bare.dependency_overrides[get_current_user] = lambda: AuthenticatedUser(user_id=owner, email="a@example.com", role="authenticated")
        with TestClient(app_bare) as client:
            r503 = client.get(f"/api/v1/projects/{proj}/rooms/{room}/shopping-lists")
            self.assertEqual(r503.status_code, 503)
            self.assertEqual(r503.headers.get("cache-control"), "private, no-store")

        app = FastAPI()
        register_exception_handlers(app, get_settings())
        app.include_router(api_v1_router, prefix="/api/v1")
        app.dependency_overrides[get_current_user] = lambda: AuthenticatedUser(user_id=owner, email="a@example.com", role="authenticated")
        app.state.shopping_list_backend = fx["svc"]
        with TestClient(app) as client:
            rc = client.post(f"/api/v1/projects/{proj}/rooms/{room}/shopping-lists", json={"name": "Main List"})
            self.assertEqual(rc.status_code, 201)
            lid = rc.json()["id"]
            rs = client.get(f"/api/v1/shopping-lists/{lid}/summary")
            self.assertEqual(rs.status_code, 200)
            self.assertIsNone(rs.json()["purchase_completion_percentage"])  # zero denominator handled!
            self.assertFalse(rs.json()["paid_ai_triggered"])
            rr = client.post(f"/api/v1/shopping-lists/{lid}/price-refresh", json={"apply": False})
            self.assertEqual(rr.status_code, 200)
            self.assertFalse(rr.json()["applied"])
            ri = client.post(f"/api/v1/shopping-lists/{lid}/import/preview", json={"source_kind": "catalogue", "items": []})
            self.assertEqual(ri.status_code, 200)
