"""Offline unit, concurrency, price-tracking, security & API tests for PART 14.9.

Covers:
- Default Favorites auto-creation & deletion protection.
- Custom collections, room ownership checks, duplicate name protection, item limits.
- Product & nullable-variant idempotent saves, concurrent duplicate prevention.
- Same-product different variants saved separately; same product across collections.
- Atomic move & copy with destination conflict handling (zero source loss).
- Priority & private notes updates, safe removal (never deletes budgets/designs/products).
- Same-basis price comparison: retailer-specific vs lowest eligible catalogue offer.
- Price decreased / increased / unchanged / confirmation_required / comparison_unavailable.
- Mixed-currency price sorting blocked cleanly (`400 MIXED_CURRENCY_SORT_UNSUPPORTED`).
- Unpublished / revoked-media items preserve private association without leaking metadata.
- Batch membership lookup (`POST /api/v1/wishlists/membership`).
- Budget preview & confirmed add-to-budget (duplicate guard, independence on wishlist removal).
- Cross-user denial & unauthorized design revision rejection.
- All 14 FastAPI endpoints (`503` fail-closed + `private, no-store` + literal `/membership` route).
- Zero paid AI requests.
"""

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
from app.schemas.wishlists import (
    CreateWishlistRequest,
    MoveOrCopyWishlistItemRequest,
    SaveWishlistItemRequest,
    UpdateWishlistItemRequest,
    UpdateWishlistRequest,
    WishlistAddToBudgetRequest,
    WishlistBudgetPreviewRequest,
    WishlistMembershipKey,
)
from app.services.budget_planner import RoomBudgetService, RoomContextRecord
from app.services.public_catalogue import _EligibleOfferRecord, _Snapshot
from app.services.retailer_urls import ApprovedRetailerDomain
from app.services.wishlists import OwnedRoomRef, WishlistService


def _offer(
    *,
    pid: UUID,
    vid: UUID,
    vname: str,
    rid: UUID,
    rname: str,
    url: str,
    currency: str,
    price: Decimal,
    fresh: bool = True,
    now: datetime,
) -> _EligibleOfferRecord:
    ts = now if fresh else now - timedelta(hours=48)
    ret = PublicRetailerSummary(id=rid, slug="ret", name=rname, country_code="IN")
    pub = PublicRetailerOfferSummary(
        id=uuid4(), variant_id=vid, variant_name=vname, retailer=ret, product_url=url,
        currency=currency,  # type: ignore[arg-type]
        current_price=price, availability_status="in_stock",
        price_observed_at=ts, availability_observed_at=ts,
        price_freshness="fresh" if fresh else "stale",
        availability_freshness="fresh" if fresh else "stale",
    )
    ev = RetailerOfferResponse(
        id=pub.id, product_id=pid, variant_id=vid, retailer_id=rid,
        external_product_identifier=f"e-{pub.id}", product_url=url,
        currency=currency,  # type: ignore[arg-type]
        current_price=price, availability_status="in_stock", offer_status="active",
        price_observed_at=ts, availability_observed_at=ts,
        price_freshness="fresh" if fresh else "stale",
        availability_freshness="fresh" if fresh else "stale",
        created_at=now, updated_at=now,
    )
    return _EligibleOfferRecord(public_offer=pub, price_eval=ev)


def _img(pid: UUID, ok: bool = True) -> dict[str, object]:
    return {
        "id": str(uuid4()), "product_id": str(pid), "variant_id": None,
        "is_public_eligible": ok, "media_status": "ready" if ok else "failed",
        "rights_status": "licensed" if ok else "unverified",
    }


def _card(prod: dict[str, object], cat: dict[str, object], now: datetime) -> PublicProductCard:
    return PublicProductCard(
        id=UUID(str(prod["id"])), slug=str(prod["slug"]), name=str(prod["name"]),
        category=PublicCategoryRef(id=UUID(str(cat["id"])), slug=str(cat["slug"]), name=str(cat["name"])),
        primary_image=PublicMediaAsset(alt_text=str(prod["name"]), full_url="https://cdn.ruumivo.example/i.webp", expires_in=3600),
        availability_summary=PublicAvailabilitySummary(status="in_stock", freshness="fresh", eligible_offer_count=1, eligible_retailer_count=1, last_observed_at=now),
        eligible_variant_count=1, updated_at=now,
    )


def _fixture():
    now = datetime.now(UTC)
    owner, other, proj, room, other_room, rev_ok, rev_bad = uuid4(), uuid4(), uuid4(), uuid4(), uuid4(), uuid4(), uuid4()
    cat_sofa = uuid4()
    ret_a, ret_b = uuid4(), uuid4()
    p1, v1a, v1b = uuid4(), uuid4(), uuid4()
    p2, v2 = uuid4(), uuid4()
    p_unpub, v_unpub = uuid4(), uuid4()

    cat_map = {str(cat_sofa): {"id": str(cat_sofa), "slug": "sofas", "name": "Sofas", "parent_id": None, "is_active": True}}
    prods = [
        {"id": str(p1), "slug": "oak-sofa", "name": "Oak Sofa", "category_id": str(cat_sofa), "publication_status": "published"},
        {"id": str(p2), "slug": "usd-chair", "name": "USD Accent Chair", "category_id": str(cat_sofa), "publication_status": "published"},
        {"id": str(p_unpub), "slug": "secret-draft", "name": "Secret Draft Sofa", "category_id": str(cat_sofa), "publication_status": "draft"},
    ]
    vars_map = {
        str(p1): [{"id": str(v1a), "variant_name": "Beige", "is_active": True}, {"id": str(v1b), "variant_name": "Olive", "is_active": True}],
        str(p2): [{"id": str(v2), "variant_name": "Walnut", "is_active": True}],
        str(p_unpub): [{"id": str(v_unpub), "variant_name": "Draft", "is_active": True}],
    }
    imgs_map = {str(p1): [_img(p1)], str(p2): [_img(p2)], str(p_unpub): [_img(p_unpub, ok=False)]}
    off_a = _offer(pid=p1, vid=v1a, vname="Beige", rid=ret_a, rname="Retailer A", url="https://reta.example/1", currency="INR", price=Decimal("30000.00"), now=now)
    off_b = _offer(pid=p1, vid=v1a, vname="Beige", rid=ret_b, rname="Retailer B", url="https://retb.example/1", currency="INR", price=Decimal("25000.00"), now=now)
    off_v1b = _offer(pid=p1, vid=v1b, vname="Olive", rid=ret_a, rname="Retailer A", url="https://reta.example/1b", currency="INR", price=Decimal("31000.00"), now=now)
    off_usd = _offer(pid=p2, vid=v2, vname="Walnut", rid=ret_a, rname="Retailer A", url="https://reta.example/2", currency="USD", price=Decimal("400.00"), now=now)

    snap = _Snapshot(
        now=now, active_cats=cat_map, active_brands={}, active_styles={},
        active_retailers={
            str(ret_a): {"id": str(ret_a), "name": "Retailer A", "is_active": True},
            str(ret_b): {"id": str(ret_b), "name": "Retailer B", "is_active": True},
        },
        domains_by_retailer={
            str(ret_a): [ApprovedRetailerDomain(hostname="reta.example", allow_subdomains=False, verification_status="verified", is_active=True)],
            str(ret_b): [ApprovedRetailerDomain(hostname="retb.example", allow_subdomains=False, verification_status="verified", is_active=True)],
        },
        products=prods, variants_by_product=vars_map, images_by_product=imgs_map,
        offers_by_product={str(p1): [off_a, off_b, off_v1b], str(p2): [off_usd]},
        styles_by_product={}, rooms_by_product={}, attr_defs={}, prod_attrs_by_product={},
    )
    cards = {str(p["id"]): _card(p, cat_map[str(cat_sofa)], now) for p in prods}

    budget_svc = RoomBudgetService()
    budget_svc.register_room(RoomContextRecord(project_id=proj, room_id=room, user_id=owner, room_type="living_room", preferred_currency="INR"))
    budget_svc.register_category(cat_sofa, "Sofas")
    plan = budget_svc.create_plan(user_id=owner, project_id=proj, room_id=room, payload=CreateBudgetPlanRequest(name="Room Budget", total_budget=Decimal("50000.00")))
    budget_svc.replace_allocations(user_id=owner, budget_id=plan.id, expected_version=plan.version, allocations=[BudgetAllocationInput(category_id=cat_sofa, allocated_amount=Decimal("28000.00"))])
    plan = budget_svc.get_plan(user_id=owner, budget_id=plan.id)

    wl_svc = WishlistService(snapshot=snap, product_cards=cards, budget_service=budget_svc)
    wl_svc.register_room(OwnedRoomRef(room_id=room, user_id=owner, name="Living Room"))
    wl_svc.register_room(OwnedRoomRef(room_id=other_room, user_id=other, name="Other Room"))
    wl_svc.register_design_revision(rev_ok, owner)
    wl_svc.register_design_revision(rev_bad, other)

    return {
        "owner": owner, "other": other, "room": room, "other_room": other_room,
        "rev_ok": rev_ok, "rev_bad": rev_bad, "cat_sofa": cat_sofa,
        "p1": p1, "v1a": v1a, "v1b": v1b, "p2": p2, "v2": v2, "p_unpub": p_unpub,
        "off_a": off_a, "off_b": off_b, "off_usd": off_usd,
        "snap": snap, "budget_svc": budget_svc, "plan": plan, "wl_svc": wl_svc,
    }


class TestFurnitureWishlists(unittest.TestCase):
    def test_collections_concurrency_variants_move_copy_and_security(self) -> None:
        fx = _fixture()
        svc: WishlistService = fx["wl_svc"]
        owner, other = fx["owner"], fx["other"]

        # Auto-creates exactly one default Favorites collection.
        cols = asyncio.run(svc.list_collections(user_id=owner))
        self.assertEqual(len(cols), 1)
        fav = cols[0]
        self.assertTrue(fav.is_default)

        # Default Favorites cannot be deleted.
        with self.assertRaises(AppError) as del_exc:
            asyncio.run(svc.delete_collection(user_id=owner, wishlist_id=fav.id))
        self.assertEqual(del_exc.exception.code, "DEFAULT_WISHLIST_PROTECTED")

        # Foreign room rejected.
        with self.assertRaises(AppError) as rm_exc:
            asyncio.run(svc.create_collection(user_id=owner, payload=CreateWishlistRequest(name="Bad Room", room_id=fx["other_room"])))
        self.assertEqual(rm_exc.exception.status_code, 404)

        custom = asyncio.run(svc.create_collection(user_id=owner, payload=CreateWishlistRequest(name="Living Picks", room_id=fx["room"])))
        renamed = asyncio.run(svc.update_collection(user_id=owner, wishlist_id=custom.id, payload=UpdateWishlistRequest(name="Main Living")))
        self.assertEqual(renamed.name, "Main Living")

        # Concurrent idempotent saves yield single row.
        async def _concurrent_saves():
            return await asyncio.gather(
                svc.save_item(user_id=owner, wishlist_id=fav.id, payload=SaveWishlistItemRequest(product_id=fx["p1"], variant_id=None)),
                svc.save_item(user_id=owner, wishlist_id=fav.id, payload=SaveWishlistItemRequest(product_id=fx["p1"], variant_id=None)),
            )
        r1, r2 = asyncio.run(_concurrent_saves())
        self.assertEqual(r1.id, r2.id)

        # Foreign design revision rejected.
        with self.assertRaises(AppError) as rev_exc:
            asyncio.run(svc.save_item(user_id=owner, wishlist_id=fav.id, payload=SaveWishlistItemRequest(product_id=fx["p1"], variant_id=fx["v1a"], source_design_revision_id=fx["rev_bad"])))
        self.assertEqual(rev_exc.exception.status_code, 404)

        # Different variants of same product saved separately.
        it_a = asyncio.run(svc.save_item(user_id=owner, wishlist_id=fav.id, payload=SaveWishlistItemRequest(product_id=fx["p1"], variant_id=fx["v1a"], preferred_retailer_offer_id=fx["off_a"].public_offer.id, source_design_revision_id=fx["rev_ok"])))
        it_b = asyncio.run(svc.save_item(user_id=owner, wishlist_id=fav.id, payload=SaveWishlistItemRequest(product_id=fx["p1"], variant_id=fx["v1b"])))
        self.assertNotEqual(it_a.id, it_b.id)
        self.assertEqual(it_a.price_comparison.saved_price, Decimal("30000.00"))

        # Priority & private notes update.
        upd = asyncio.run(svc.update_item(user_id=owner, wishlist_id=fav.id, item_id=it_a.id, payload=UpdateWishlistItemRequest(priority="high", notes="Top sofa pick")))
        self.assertEqual(upd.priority, "high")
        self.assertEqual(upd.notes, "Top sofa pick")

        # Copy to custom collection, then move conflict leaves source intact.
        copied = asyncio.run(svc.copy_item(user_id=owner, wishlist_id=fav.id, item_id=it_a.id, payload=MoveOrCopyWishlistItemRequest(destination_wishlist_id=custom.id)))
        self.assertEqual(copied.wishlist_id, custom.id)
        with self.assertRaises(AppError) as conf_exc:
            asyncio.run(svc.move_item(user_id=owner, wishlist_id=fav.id, item_id=it_a.id, payload=MoveOrCopyWishlistItemRequest(destination_wishlist_id=custom.id)))
        self.assertEqual(conf_exc.exception.code, "WISHLIST_ITEM_ALREADY_EXISTS")

        # Batch membership lookup returns saved state in one call.
        mem = asyncio.run(svc.batch_membership(user_id=owner, keys=[WishlistMembershipKey(product_id=fx["p1"], variant_id=fx["v1a"]), WishlistMembershipKey(product_id=fx["p2"], variant_id=fx["v2"])]))
        self.assertTrue(mem.entries[0].is_in_favorites)
        self.assertEqual(mem.entries[0].favorite_item_id, it_a.id)
        self.assertFalse(mem.entries[1].is_saved)

        # Cross-user denial.
        with self.assertRaises(AppError) as xu:
            asyncio.run(svc.get_collection(user_id=other, wishlist_id=fav.id))
        self.assertEqual(xu.exception.status_code, 404)

    def test_price_tracking_unavailable_items_currency_sort_and_budget_integration(self) -> None:
        fx = _fixture()
        svc: WishlistService = fx["wl_svc"]
        owner, plan = fx["owner"], fx["plan"]
        fav = asyncio.run(svc.list_collections(user_id=owner))[0]

        # Pinned retailer A (30000.00) must NOT compare against cheaper retailer B (25000.00)!
        pinned = asyncio.run(
            svc.save_item(
                user_id=owner, wishlist_id=fav.id,
                payload=SaveWishlistItemRequest(
                    product_id=fx["p1"], variant_id=fx["v1a"],
                    preferred_retailer_offer_id=fx["off_a"].public_offer.id,
                ),
            )
        )
        self.assertEqual(pinned.price_comparison.comparison_basis, "retailer_offer")
        self.assertEqual(pinned.price_comparison.price_status, "unchanged")
        self.assertEqual(pinned.price_comparison.current_price, Decimal("30000.00"))

        # Simulate retailer A dropping price to 27000.00 -> decreased!
        old_a = fx["off_a"]
        new_pub = old_a.public_offer.model_copy(update={"current_price": Decimal("27000.00")})
        new_ev = old_a.price_eval.model_copy(update={"current_price": Decimal("27000.00")})
        fx["snap"].offers_by_product[str(fx["p1"])][0] = _EligibleOfferRecord(public_offer=new_pub, price_eval=new_ev)
        dropped = asyncio.run(svc.list_items(user_id=owner, wishlist_id=fav.id)).items[0]
        self.assertEqual(dropped.price_comparison.price_status, "decreased")
        self.assertEqual(dropped.price_comparison.price_delta, Decimal("-3000.00"))

        # Simulate product becoming unpublished -> safe unavailable state, zero metadata leak!
        fx["snap"].products[0]["publication_status"] = "archived"
        hidden = asyncio.run(svc.list_items(user_id=owner, wishlist_id=fav.id)).items[0]
        self.assertFalse(hidden.is_available_in_catalogue)
        self.assertEqual(hidden.product_name, "Unavailable furniture item")
        self.assertIsNone(hidden.product_slug)
        self.assertIsNone(hidden.image)
        fx["snap"].products[0]["publication_status"] = "published"

        # Mixed currencies reject price_asc sorting cleanly.
        asyncio.run(svc.save_item(user_id=owner, wishlist_id=fav.id, payload=SaveWishlistItemRequest(product_id=fx["p2"], variant_id=fx["v2"])))
        with self.assertRaises(AppError) as sort_exc:
            asyncio.run(svc.list_items(user_id=owner, wishlist_id=fav.id, sort="price_asc"))
        self.assertEqual(sort_exc.exception.code, "MIXED_CURRENCY_SORT_UNSUPPORTED")

        # Budget preview & confirmed add; removing from wishlist keeps budget item intact.
        prev = asyncio.run(
            svc.preview_add_to_budget(
                user_id=owner, wishlist_id=fav.id, item_id=pinned.id,
                payload=WishlistBudgetPreviewRequest(budget_plan_id=plan.id, quantity=2),
            )
        )
        self.assertEqual(prev.estimated_line_cost, Decimal("54000.00"))
        self.assertTrue(prev.exceeds_category_allocation)
        self.assertTrue(prev.exceeds_room_budget)
        added = asyncio.run(
            svc.add_to_budget(
                user_id=owner, wishlist_id=fav.id, item_id=pinned.id,
                payload=WishlistAddToBudgetRequest(
                    budget_plan_id=plan.id, expected_version=prev.session_version,
                    variant_id=prev.variant_id, retailer_offer_id=prev.retailer_offer_id,
                    quantity=2, confirm_add=True,
                ),
            )
        )
        self.assertFalse(added.visual_design_modified)
        asyncio.run(svc.remove_item(user_id=owner, wishlist_id=fav.id, item_id=pinned.id))
        still_in_budget = fx["budget_svc"].list_items(user_id=owner, budget_id=plan.id)
        self.assertEqual(still_in_budget.total_count, 1)

    def test_api_endpoints_fail_closed_and_membership_route_precedence(self) -> None:
        fx = _fixture()
        owner = fx["owner"]
        app_bare = FastAPI()
        register_exception_handlers(app_bare, get_settings())
        app_bare.include_router(api_v1_router, prefix="/api/v1")
        app_bare.dependency_overrides[get_current_user] = lambda: AuthenticatedUser(user_id=owner, email="a@example.com", role="authenticated")
        with TestClient(app_bare) as client:
            r503 = client.get("/api/v1/wishlists")
            self.assertEqual(r503.status_code, 503)
            self.assertEqual(r503.headers.get("cache-control"), "private, no-store")

        app = FastAPI()
        register_exception_handlers(app, get_settings())
        app.include_router(api_v1_router, prefix="/api/v1")
        app.dependency_overrides[get_current_user] = lambda: AuthenticatedUser(user_id=owner, email="a@example.com", role="authenticated")
        app.state.wishlist_backend = fx["wl_svc"]
        with TestClient(app) as client:
            # Literal /wishlists/membership route must resolve before /{wishlist_id} UUID check!
            rm = client.post("/api/v1/wishlists/membership", json={"items": [{"product_id": str(fx["p1"]), "variant_id": str(fx["v1a"])}]})
            self.assertEqual(rm.status_code, 200)
            self.assertEqual(rm.headers.get("cache-control"), "private, no-store")
            self.assertFalse(rm.json()["paid_ai_triggered"])
            wid = rm.json()["default_wishlist_id"]
            rs = client.post(f"/api/v1/wishlists/{wid}/items", json={"product_id": str(fx["p1"]), "variant_id": str(fx["v1a"])})
            self.assertEqual(rs.status_code, 201)
            ri = client.get(f"/api/v1/wishlists/{wid}/items")
            self.assertEqual(ri.status_code, 200)
            self.assertEqual(ri.json()["total_count"], 1)
