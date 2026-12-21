"""Furniture Wishlist & Favorites Management services (PART 14.9).

Service boundaries:
  - `WishlistPriceComparisonService`
  - `WishlistCollectionService`
  - `WishlistItemService`
  - `WishlistBudgetIntegrationService`
  - `WishlistService`

All monetary calculations use `Decimal` (`ROUND_HALF_UP`, `0.01`).
Zero paid AI requests. Never exposes restricted metadata or revoked media
for unpublished/archived/ineligible products.
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import ROUND_HALF_UP, Decimal
from typing import Any
from uuid import UUID, uuid4

from fastapi import status

from app.core.errors import AppError
from app.schemas.attributes_offers import (
    AVAILABILITY_FRESHNESS_HOURS,
    PRICE_FRESHNESS_HOURS,
    AvailabilityStatus,
    FreshnessState,
    classify_freshness,
)
from app.schemas.budget import CreateBudgetItemRequest, MONEY_QUANT
from app.schemas.media import APPROVAL_RIGHTS_STATUSES
from app.schemas.public_catalogue import PublicMediaAsset, PublicProductCard
from app.schemas.rooms import SupportedCurrency
from app.schemas.wishlists import (
    DEFAULT_FAVORITES_NAME,
    MAX_ITEMS_PER_WISHLIST,
    MAX_WISHLISTS_PER_USER,
    CreateWishlistRequest,
    MoveOrCopyWishlistItemRequest,
    PaginatedWishlistItemsResponse,
    SaveWishlistItemRequest,
    UpdateWishlistItemRequest,
    UpdateWishlistRequest,
    WishlistAddToBudgetRequest,
    WishlistAddToBudgetResponse,
    WishlistBudgetPreviewRequest,
    WishlistBudgetPreviewResponse,
    WishlistComparisonBasis,
    WishlistItemPriority,
    WishlistItemResponse,
    WishlistMembershipBatchResponse,
    WishlistMembershipEntry,
    WishlistMembershipKey,
    WishlistPriceComparison,
    WishlistPriceStatus,
    WishlistResponse,
    WishlistSort,
)
from app.services.budget_planner import (
    BudgetCalculationService,
    CatalogueOfferLookup,
    RoomBudgetService,
)
from app.services.public_catalogue import (
    _EligibleOfferRecord,
    _Snapshot,
    is_category_effectively_active,
)
from app.services.retailer_urls import RetailerUrlValidator

ZERO = Decimal("0.00")
HUNDRED = Decimal("100.00")
_UNAVAILABLE_LABEL = "Unavailable furniture item"


def _q(val: Decimal) -> Decimal:
    return val.quantize(MONEY_QUANT, rounding=ROUND_HALF_UP)


def _headers() -> dict[str, str]:
    return {"Cache-Control": "private, no-store"}


@dataclass(frozen=True, slots=True)
class StoredWishlist:
    id: UUID
    user_id: UUID
    name: str
    description: str | None
    room_id: UUID | None
    is_default: bool
    created_at: datetime
    updated_at: datetime


@dataclass(frozen=True, slots=True)
class StoredWishlistItem:
    id: UUID
    wishlist_id: UUID
    product_id: UUID
    variant_id: UUID | None
    preferred_retailer_offer_id: UUID | None
    source_design_revision_id: UUID | None
    saved_price: Decimal | None
    saved_currency: SupportedCurrency | None
    price_observed_at: datetime | None
    priority: WishlistItemPriority
    notes: str | None
    created_at: datetime
    updated_at: datetime


@dataclass(frozen=True, slots=True)
class OwnedRoomRef:
    room_id: UUID
    user_id: UUID
    name: str


def _has_approved_media(snap: _Snapshot, *, product_id: str, variant_id: str | None) -> bool:
    for img in snap.images_by_product.get(product_id, ()):
        if not bool(img.get("is_public_eligible", False)):
            continue
        if img.get("media_status") != "ready":
            continue
        if img.get("rights_status") not in APPROVAL_RIGHTS_STATUSES:
            continue
        img_vid = img.get("variant_id")
        if variant_id is not None and img_vid is not None and str(img_vid) != variant_id:
            continue
        return True
    return False


def _is_offer_eligible(
    snap: _Snapshot,
    *,
    offer_rec: _EligibleOfferRecord,
    variant_id: str | None,
    currency: SupportedCurrency | None,
) -> bool:
    ev = offer_rec.price_eval
    pub = offer_rec.public_offer
    if ev.offer_status != "active":
        return False
    if variant_id is not None and (str(pub.variant_id) != variant_id or str(ev.variant_id) != variant_id):
        return False
    if currency is not None and (pub.currency != currency or ev.currency != currency):
        return False
    if pub.current_price is None or pub.current_price < ZERO:
        return False
    rid = str(pub.retailer.id)
    ret = snap.active_retailers.get(rid)
    if not ret or not bool(ret.get("is_active", False)):
        return False
    domains = snap.domains_by_retailer.get(rid)
    if not domains:
        return False
    try:
        RetailerUrlValidator.validate_url(
            pub.product_url,
            retailer_is_active=True,
            domains=domains,
        )
    except ValueError:
        return False
    return True


def _pick_snapshot_offer(
    snap: _Snapshot,
    *,
    product_id: UUID,
    variant_id: UUID | None,
    preferred_offer_id: UUID | None,
    currency: SupportedCurrency | None = None,
) -> _EligibleOfferRecord | None:
    recs = snap.offers_by_product.get(str(product_id), ())
    vid_str = str(variant_id) if variant_id is not None else None
    if preferred_offer_id is not None:
        exact = next(
            (r for r in recs if r.public_offer.id == preferred_offer_id),
            None,
        )
        if exact is None:
            return None
        if not _is_offer_eligible(snap, offer_rec=exact, variant_id=vid_str, currency=currency):
            return None
        return exact

    eligible = [
        r for r in recs if _is_offer_eligible(snap, offer_rec=r, variant_id=vid_str, currency=currency)
    ]
    if not eligible:
        return None
    eligible.sort(
        key=lambda r: (
            r.public_offer.current_price if r.public_offer.current_price is not None else Decimal("999999999999"),
            0 if classify_freshness(r.public_offer.price_observed_at, max_age_hours=PRICE_FRESHNESS_HOURS, now=snap.now) == "fresh" else 1,
            str(r.public_offer.id),
        )
    )
    return eligible[0]


class WishlistPriceComparisonService:
    """Strict same-basis, same-currency Decimal price comparison & catalogue safety gate."""

    @staticmethod
    def resolve_item(
        *,
        snap: _Snapshot,
        product_cards: dict[str, PublicProductCard],
        stored: StoredWishlistItem,
    ) -> WishlistItemResponse:
        pid = str(stored.product_id)
        vid = str(stored.variant_id) if stored.variant_id is not None else None

        prod = next((p for p in snap.products if str(p["id"]) == pid), None)
        cat_str = str(prod.get("category_id") or "") if prod else ""
        cat_ok = bool(prod) and cat_str in snap.active_cats and is_category_effectively_active(cat_str, snap.active_cats)
        pub_ok = bool(prod) and ("publication_status" not in prod or prod.get("publication_status") == "published")

        matched_var: dict[str, Any] | None = None
        if prod and vid is not None:
            matched_var = next(
                (v for v in snap.variants_by_product.get(pid, ()) if str(v["id"]) == vid),
                None,
            )
            var_ok = matched_var is not None and ("is_active" not in matched_var or bool(matched_var.get("is_active", False)))
        else:
            var_ok = bool(prod)

        media_ok = bool(prod) and _has_approved_media(snap, product_id=pid, variant_id=vid)

        if not prod or not pub_ok or not cat_ok or not var_ok or not media_ok:
            reason = (
                "This saved furniture item is currently unpublished, archived, or lacks approved media."
            )
            return WishlistItemResponse(
                id=stored.id,
                wishlist_id=stored.wishlist_id,
                product_id=stored.product_id,
                variant_id=stored.variant_id,
                preferred_retailer_offer_id=stored.preferred_retailer_offer_id,
                source_design_revision_id=stored.source_design_revision_id,
                priority=stored.priority,
                notes=stored.notes,
                is_available_in_catalogue=False,
                unavailable_reason=reason,
                # Do NOT leak restricted catalogue metadata or revoked media!
                product_slug=None,
                product_name=_UNAVAILABLE_LABEL,
                variant_name=None,
                brand_name=None,
                category_id=None,
                category_name=None,
                retailer_name=None,
                image=None,
                availability_status="unknown",
                availability_freshness="unknown",
                price_comparison=WishlistPriceComparison(
                    saved_price=stored.saved_price,
                    saved_currency=stored.saved_currency,
                    saved_observed_at=stored.price_observed_at,
                    comparison_basis="unavailable",
                    price_status="comparison_unavailable",
                    explanation="Current catalogue offer is unavailable for comparison.",
                ),
                created_at=stored.created_at,
                updated_at=stored.updated_at,
            )

        assert prod is not None
        cat_row = snap.active_cats[cat_str]
        brand_row = snap.active_brands.get(str(prod.get("brand_id") or "")) if prod.get("brand_id") else None
        card = product_cards.get(pid)
        img: PublicMediaAsset | None = card.primary_image if card is not None else None

        # Compare strictly using matching basis:
        # - retailer_offer: ONLY the exact pinned offer
        # - lowest_eligible_catalogue: lowest eligible offer for the same variant & saved_currency
        basis: WishlistComparisonBasis = "unavailable"
        current_offer: _EligibleOfferRecord | None = None
        if stored.preferred_retailer_offer_id is not None:
            basis = "retailer_offer"
            current_offer = _pick_snapshot_offer(
                snap,
                product_id=stored.product_id,
                variant_id=stored.variant_id,
                preferred_offer_id=stored.preferred_retailer_offer_id,
                currency=stored.saved_currency,
            )
        else:
            basis = "lowest_eligible_catalogue"
            current_offer = _pick_snapshot_offer(
                snap,
                product_id=stored.product_id,
                variant_id=stored.variant_id,
                preferred_offer_id=None,
                currency=stored.saved_currency,
            )

        avail_status: AvailabilityStatus = "unknown"
        avail_fresh: FreshnessState = "unknown"
        price_fresh: FreshnessState = "unknown"
        cur_price: Decimal | None = None
        cur_currency: SupportedCurrency | None = None
        cur_obs: datetime | None = None
        retailer_name: str | None = None
        delta: Decimal | None = None
        delta_pct: Decimal | None = None
        p_status: WishlistPriceStatus = "comparison_unavailable"
        explanation = "No comparable eligible offer price is currently available."

        if current_offer is not None:
            pub = current_offer.public_offer
            avail_status = pub.availability_status
            avail_fresh = classify_freshness(
                pub.availability_observed_at, max_age_hours=AVAILABILITY_FRESHNESS_HOURS, now=snap.now
            )
            price_fresh = classify_freshness(
                pub.price_observed_at, max_age_hours=PRICE_FRESHNESS_HOURS, now=snap.now
            )
            cur_price = _q(pub.current_price) if pub.current_price is not None else None
            cur_currency = pub.currency
            cur_obs = pub.price_observed_at
            retailer_name = pub.retailer.name

            if stored.saved_price is not None and cur_price is not None and stored.saved_currency == cur_currency:
                if price_fresh != "fresh" or avail_fresh != "fresh":
                    p_status = "confirmation_required"
                    delta = _q(cur_price - stored.saved_price)
                    if stored.saved_price > ZERO:
                        delta_pct = _q((delta / stored.saved_price) * HUNDRED)
                    explanation = (
                        "Observed price or availability is stale/unknown — confirm current "
                        "pricing on the retailer site."
                    )
                else:
                    delta = _q(cur_price - stored.saved_price)
                    if stored.saved_price > ZERO:
                        delta_pct = _q((delta / stored.saved_price) * HUNDRED)
                    basis_label = (
                        f"same retailer ({retailer_name})"
                        if basis == "retailer_offer"
                        else "lowest eligible catalogue offer"
                    )
                    if delta < ZERO:
                        p_status = "decreased"
                        explanation = f"Price decreased by {cur_currency} {abs(delta)} ({basis_label})."
                    elif delta > ZERO:
                        p_status = "increased"
                        explanation = f"Price increased by {cur_currency} {delta} ({basis_label})."
                    else:
                        p_status = "unchanged"
                        explanation = f"Price unchanged ({basis_label})."
            elif cur_price is not None and stored.saved_price is None:
                p_status = "comparison_unavailable"
                explanation = "No saved price snapshot existed when this item was added."
        elif stored.preferred_retailer_offer_id is not None:
            basis = "retailer_offer"
            explanation = (
                "The pinned retailer offer is no longer active or eligible; "
                "not substituted with a different retailer."
            )

        return WishlistItemResponse(
            id=stored.id,
            wishlist_id=stored.wishlist_id,
            product_id=stored.product_id,
            variant_id=stored.variant_id,
            preferred_retailer_offer_id=stored.preferred_retailer_offer_id,
            source_design_revision_id=stored.source_design_revision_id,
            priority=stored.priority,
            notes=stored.notes,
            is_available_in_catalogue=True,
            unavailable_reason=None,
            product_slug=str(prod["slug"]),
            product_name=str(prod["name"]),
            variant_name=str(matched_var["variant_name"]) if matched_var else None,
            brand_name=str(brand_row["name"]) if brand_row else None,
            category_id=UUID(cat_str),
            category_name=str(cat_row["name"]),
            retailer_name=retailer_name,
            image=img,
            availability_status=avail_status,
            availability_freshness=avail_fresh,
            price_comparison=WishlistPriceComparison(
                saved_price=stored.saved_price,
                saved_currency=stored.saved_currency,
                saved_observed_at=stored.price_observed_at,
                current_price=cur_price,
                current_currency=cur_currency,
                current_observed_at=cur_obs,
                price_freshness=price_fresh,
                comparison_basis=basis,
                price_status=p_status,
                price_delta=delta,
                price_delta_percentage=delta_pct,
                explanation=explanation,
            ),
            created_at=stored.created_at,
            updated_at=stored.updated_at,
        )


class _WishlistStore:
    """In-memory concurrency-safe store mirroring PostgreSQL unique indexes & RLS checks."""

    def __init__(self) -> None:
        self.lock = asyncio.Lock()
        self.wishlists: dict[UUID, StoredWishlist] = {}
        self.items: dict[UUID, StoredWishlistItem] = {}
        self.rooms: dict[UUID, OwnedRoomRef] = {}
        self.design_revisions: dict[UUID, UUID] = {}  # revision_id -> owner user_id


class WishlistCollectionService:
    """Manages default Favorites and custom named wishlist collections."""

    def __init__(self, store: _WishlistStore) -> None:
        self._store = store

    def _to_response(self, row: StoredWishlist) -> WishlistResponse:
        room = self._store.rooms.get(row.room_id) if row.room_id else None
        count = sum(1 for it in self._store.items.values() if it.wishlist_id == row.id)
        return WishlistResponse(
            id=row.id,
            user_id=row.user_id,
            name=row.name,
            description=row.description,
            room_id=row.room_id,
            room_name=room.name if room and room.user_id == row.user_id else None,
            is_default=row.is_default,
            item_count=count,
            created_at=row.created_at,
            updated_at=row.updated_at,
        )

    def _check_room(self, user_id: UUID, room_id: UUID | None) -> None:
        if room_id is None:
            return
        room = self._store.rooms.get(room_id)
        if room is None or room.user_id != user_id:
            raise AppError(
                status_code=status.HTTP_404_NOT_FOUND,
                code="ROOM_NOT_FOUND",
                message="Room not found.",
                headers=_headers(),
            )

    def ensure_default_unlocked(self, user_id: UUID) -> StoredWishlist:
        existing = next(
            (w for w in self._store.wishlists.values() if w.user_id == user_id and w.is_default),
            None,
        )
        if existing is not None:
            return existing
        now = datetime.now(UTC)
        fav = StoredWishlist(
            id=uuid4(),
            user_id=user_id,
            name=DEFAULT_FAVORITES_NAME,
            description="Your saved furniture favorites.",
            room_id=None,
            is_default=True,
            created_at=now,
            updated_at=now,
        )
        self._store.wishlists[fav.id] = fav
        return fav

    def get_owned_unlocked(self, user_id: UUID, wishlist_id: UUID) -> StoredWishlist:
        row = self._store.wishlists.get(wishlist_id)
        if row is None or row.user_id != user_id:
            raise AppError(
                status_code=status.HTTP_404_NOT_FOUND,
                code="WISHLIST_NOT_FOUND",
                message="Wishlist collection not found.",
                headers=_headers(),
            )
        return row

    async def list_collections(self, *, user_id: UUID) -> list[WishlistResponse]:
        async with self._store.lock:
            self.ensure_default_unlocked(user_id)
            rows = [w for w in self._store.wishlists.values() if w.user_id == user_id]
            rows.sort(key=lambda w: (0 if w.is_default else 1, -w.updated_at.timestamp(), str(w.id)))
            return [self._to_response(r) for r in rows]

    async def get_collection(self, *, user_id: UUID, wishlist_id: UUID) -> WishlistResponse:
        async with self._store.lock:
            return self._to_response(self.get_owned_unlocked(user_id, wishlist_id))

    async def create_collection(
        self, *, user_id: UUID, payload: CreateWishlistRequest
    ) -> WishlistResponse:
        async with self._store.lock:
            self.ensure_default_unlocked(user_id)
            self._check_room(user_id, payload.room_id)
            owned = [w for w in self._store.wishlists.values() if w.user_id == user_id]
            if len(owned) >= MAX_WISHLISTS_PER_USER:
                raise AppError(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    code="WISHLIST_LIMIT_REACHED",
                    message=f"You may maintain at most {MAX_WISHLISTS_PER_USER} wishlist collections.",
                    headers=_headers(),
                )
            norm = payload.name.strip().lower()
            if any(w.name.strip().lower() == norm for w in owned):
                raise AppError(
                    status_code=status.HTTP_409_CONFLICT,
                    code="WISHLIST_NAME_EXISTS",
                    message="A collection with this name already exists.",
                    headers=_headers(),
                )
            now = datetime.now(UTC)
            row = StoredWishlist(
                id=uuid4(),
                user_id=user_id,
                name=payload.name,
                description=payload.description,
                room_id=payload.room_id,
                is_default=False,
                created_at=now,
                updated_at=now,
            )
            self._store.wishlists[row.id] = row
            return self._to_response(row)

    async def update_collection(
        self, *, user_id: UUID, wishlist_id: UUID, payload: UpdateWishlistRequest
    ) -> WishlistResponse:
        async with self._store.lock:
            cur = self.get_owned_unlocked(user_id, wishlist_id)
            if payload.name is not None:
                norm = payload.name.strip().lower()
                if any(
                    w.user_id == user_id and w.id != wishlist_id and w.name.strip().lower() == norm
                    for w in self._store.wishlists.values()
                ):
                    raise AppError(
                        status_code=status.HTTP_409_CONFLICT,
                        code="WISHLIST_NAME_EXISTS",
                        message="Another collection already uses this name.",
                        headers=_headers(),
                    )
            next_room = None if payload.clear_room_id else (payload.room_id if payload.room_id is not None else cur.room_id)
            self._check_room(user_id, next_room)
            next_desc = (
                None
                if payload.clear_description
                else (payload.description if payload.description is not None else cur.description)
            )
            updated = StoredWishlist(
                id=cur.id,
                user_id=cur.user_id,
                name=payload.name if payload.name is not None else cur.name,
                description=next_desc,
                room_id=next_room,
                is_default=cur.is_default,
                created_at=cur.created_at,
                updated_at=datetime.now(UTC),
            )
            self._store.wishlists[wishlist_id] = updated
            return self._to_response(updated)

    async def delete_collection(self, *, user_id: UUID, wishlist_id: UUID) -> None:
        async with self._store.lock:
            cur = self.get_owned_unlocked(user_id, wishlist_id)
            if cur.is_default:
                raise AppError(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    code="DEFAULT_WISHLIST_PROTECTED",
                    message="The default Favorites collection cannot be deleted.",
                    headers=_headers(),
                )
            # Remove only wishlist associations — never catalogue, budget, or design records.
            to_drop = [iid for iid, it in self._store.items.items() if it.wishlist_id == wishlist_id]
            for iid in to_drop:
                del self._store.items[iid]
            del self._store.wishlists[wishlist_id]


class WishlistItemService:
    """Idempotent wishlist item lifecycle, atomic move/copy, filtering & batch membership."""

    def __init__(
        self,
        *,
        store: _WishlistStore,
        collections: WishlistCollectionService,
        snapshot: _Snapshot,
        product_cards: dict[str, PublicProductCard],
    ) -> None:
        self._store = store
        self._collections = collections
        self._snap = snapshot
        self._cards = product_cards

    def _validate_catalogue_ref(
        self,
        *,
        product_id: UUID,
        variant_id: UUID | None,
        offer_id: UUID | None,
    ) -> _EligibleOfferRecord | None:
        pid = str(product_id)
        prod = next((p for p in self._snap.products if str(p["id"]) == pid), None)
        if prod is None or ("publication_status" in prod and prod.get("publication_status") != "published"):
            raise AppError(
                status_code=status.HTTP_400_BAD_REQUEST,
                code="INELIGIBLE_PRODUCT",
                message="Product is missing or no longer published.",
                headers=_headers(),
            )
        cat_str = str(prod.get("category_id") or "")
        if cat_str not in self._snap.active_cats or not is_category_effectively_active(cat_str, self._snap.active_cats):
            raise AppError(
                status_code=status.HTTP_400_BAD_REQUEST,
                code="INELIGIBLE_CATEGORY",
                message="Product category is inactive.",
                headers=_headers(),
            )
        if variant_id is not None:
            var = next((v for v in self._snap.variants_by_product.get(pid, ()) if str(v["id"]) == str(variant_id)), None)
            if var is None or ("is_active" in var and not bool(var.get("is_active", False))):
                raise AppError(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    code="INELIGIBLE_VARIANT",
                    message="Selected variant does not belong to this product or is inactive.",
                    headers=_headers(),
                )
        if offer_id is not None:
            if variant_id is None:
                raise AppError(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    code="OFFER_REQUIRES_VARIANT",
                    message="preferred_retailer_offer_id requires variant_id.",
                    headers=_headers(),
                )
            offer = _pick_snapshot_offer(
                self._snap,
                product_id=product_id,
                variant_id=variant_id,
                preferred_offer_id=offer_id,
                currency=None,
            )
            if offer is None:
                raise AppError(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    code="INELIGIBLE_RETAILER_OFFER",
                    message="Selected retailer offer is missing, inactive, or ineligible.",
                    headers=_headers(),
                )
            return offer
        return _pick_snapshot_offer(
            self._snap,
            product_id=product_id,
            variant_id=variant_id,
            preferred_offer_id=None,
            currency=None,
        )

    async def save_item(
        self,
        *,
        user_id: UUID,
        wishlist_id: UUID,
        payload: SaveWishlistItemRequest,
    ) -> WishlistItemResponse:
        async with self._store.lock:
            col = self._collections.get_owned_unlocked(user_id, wishlist_id)
            if payload.source_design_revision_id is not None:
                rev_owner = self._store.design_revisions.get(payload.source_design_revision_id)
                if rev_owner != user_id:
                    raise AppError(
                        status_code=status.HTTP_404_NOT_FOUND,
                        code="DESIGN_REVISION_NOT_FOUND",
                        message="Design revision not found.",
                        headers=_headers(),
                    )
            # Idempotency check mirroring nullable-safe unique index.
            dup = next(
                (
                    it
                    for it in self._store.items.values()
                    if it.wishlist_id == wishlist_id
                    and it.product_id == payload.product_id
                    and it.variant_id == payload.variant_id
                ),
                None,
            )
            if dup is not None:
                return WishlistPriceComparisonService.resolve_item(
                    snap=self._snap, product_cards=self._cards, stored=dup
                )
            count = sum(1 for it in self._store.items.values() if it.wishlist_id == wishlist_id)
            if count >= MAX_ITEMS_PER_WISHLIST:
                raise AppError(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    code="WISHLIST_ITEM_LIMIT_REACHED",
                    message=f"Each collection supports at most {MAX_ITEMS_PER_WISHLIST} saved items.",
                    headers=_headers(),
                )
            # Validate catalogue & resolve authoritative server-side price snapshot.
            offer = self._validate_catalogue_ref(
                product_id=payload.product_id,
                variant_id=payload.variant_id,
                offer_id=payload.preferred_retailer_offer_id,
            )
            now = datetime.now(UTC)
            saved_price = _q(offer.public_offer.current_price) if (offer and offer.public_offer.current_price is not None) else None
            saved_currency = offer.public_offer.currency if saved_price is not None and offer else None
            obs_at = offer.public_offer.price_observed_at if saved_price is not None and offer else None

            row = StoredWishlistItem(
                id=uuid4(),
                wishlist_id=wishlist_id,
                product_id=payload.product_id,
                variant_id=payload.variant_id,
                preferred_retailer_offer_id=payload.preferred_retailer_offer_id,
                source_design_revision_id=payload.source_design_revision_id,
                saved_price=saved_price,
                saved_currency=saved_currency,
                price_observed_at=obs_at,
                priority=payload.priority,
                notes=payload.notes,
                created_at=now,
                updated_at=now,
            )
            self._store.items[row.id] = row
            self._store.wishlists[col.id] = StoredWishlist(
                id=col.id, user_id=col.user_id, name=col.name, description=col.description,
                room_id=col.room_id, is_default=col.is_default, created_at=col.created_at, updated_at=now,
            )
            return WishlistPriceComparisonService.resolve_item(
                snap=self._snap, product_cards=self._cards, stored=row
            )

    async def list_items(
        self,
        *,
        user_id: UUID,
        wishlist_id: UUID,
        q: str | None = None,
        category_id: UUID | None = None,
        room_id: UUID | None = None,
        availability: AvailabilityStatus | None = None,
        priority: WishlistItemPriority | None = None,
        price_status: WishlistPriceStatus | None = None,
        currency: SupportedCurrency | None = None,
        sort: WishlistSort = "recently_saved",
        offset: int = 0,
        limit: int = 24,
    ) -> PaginatedWishlistItemsResponse:
        async with self._store.lock:
            col = self._collections.get_owned_unlocked(user_id, wishlist_id)
            if room_id is not None and col.room_id != room_id:
                return PaginatedWishlistItemsResponse(
                    wishlist=self._collections._to_response(col),
                    total_count=0,
                    offset=offset,
                    limit=limit,
                    has_more=False,
                    items=[],
                )
            resolved = [
                WishlistPriceComparisonService.resolve_item(
                    snap=self._snap, product_cards=self._cards, stored=it
                )
                for it in self._store.items.values()
                if it.wishlist_id == wishlist_id
            ]
            if q and q.strip():
                needle = q.strip().lower()
                resolved = [
                    r for r in resolved
                    if needle in r.product_name.lower()
                    or (r.brand_name and needle in r.brand_name.lower())
                    or (r.notes and needle in r.notes.lower())
                ]
            if category_id is not None:
                resolved = [r for r in resolved if r.category_id == category_id]
            if availability is not None:
                resolved = [r for r in resolved if r.availability_status == availability]
            if priority is not None:
                resolved = [r for r in resolved if r.priority == priority]
            if price_status is not None:
                resolved = [r for r in resolved if r.price_comparison.price_status == price_status]
            if currency is not None:
                resolved = [
                    r for r in resolved
                    if r.price_comparison.current_currency == currency or r.price_comparison.saved_currency == currency
                ]

            # Never sort mixed currencies as directly comparable numeric amounts.
            if sort in ("price_asc", "price_desc"):
                seen_curs = {
                    r.price_comparison.current_currency
                    for r in resolved
                    if r.price_comparison.current_currency is not None
                }
                if len(seen_curs) > 1:
                    raise AppError(
                        status_code=status.HTTP_400_BAD_REQUEST,
                        code="MIXED_CURRENCY_SORT_UNSUPPORTED",
                        message="Filter to a single currency before sorting wishlist items by price.",
                        headers=_headers(),
                    )
                if sort == "price_asc":
                    resolved.sort(
                        key=lambda r: (
                            0 if r.price_comparison.current_price is not None else 1,
                            r.price_comparison.current_price if r.price_comparison.current_price is not None else Decimal("999999999999"),
                            str(r.id),
                        )
                    )
                else:
                    resolved.sort(
                        key=lambda r: (
                            0 if r.price_comparison.current_price is not None else 1,
                            -(r.price_comparison.current_price if r.price_comparison.current_price is not None else Decimal("-1")),
                            str(r.id),
                        )
                    )
            elif sort == "oldest_saved":
                resolved.sort(key=lambda r: (r.created_at, str(r.id)))
            elif sort == "product_name":
                resolved.sort(key=lambda r: (r.product_name.lower(), str(r.id)))
            else:  # recently_saved
                resolved.sort(key=lambda r: (-r.created_at.timestamp(), str(r.id)))

            page = resolved[offset : offset + limit]
            return PaginatedWishlistItemsResponse(
                wishlist=self._collections._to_response(col),
                total_count=len(resolved),
                offset=offset,
                limit=limit,
                has_more=(offset + len(page)) < len(resolved),
                items=page,
            )

    async def update_item(
        self,
        *,
        user_id: UUID,
        wishlist_id: UUID,
        item_id: UUID,
        payload: UpdateWishlistItemRequest,
    ) -> WishlistItemResponse:
        async with self._store.lock:
            self._collections.get_owned_unlocked(user_id, wishlist_id)
            cur = self._store.items.get(item_id)
            if cur is None or cur.wishlist_id != wishlist_id:
                raise AppError(
                    status_code=status.HTTP_404_NOT_FOUND,
                    code="WISHLIST_ITEM_NOT_FOUND",
                    message="Wishlist item not found.",
                    headers=_headers(),
                )
            next_notes = None if payload.clear_notes else (payload.notes if payload.notes is not None else cur.notes)
            upd = StoredWishlistItem(
                id=cur.id, wishlist_id=cur.wishlist_id, product_id=cur.product_id,
                variant_id=cur.variant_id, preferred_retailer_offer_id=cur.preferred_retailer_offer_id,
                source_design_revision_id=cur.source_design_revision_id,
                saved_price=cur.saved_price, saved_currency=cur.saved_currency,
                price_observed_at=cur.price_observed_at,
                priority=payload.priority if payload.priority is not None else cur.priority,
                notes=next_notes,
                created_at=cur.created_at, updated_at=datetime.now(UTC),
            )
            self._store.items[item_id] = upd
            return WishlistPriceComparisonService.resolve_item(
                snap=self._snap, product_cards=self._cards, stored=upd
            )

    async def remove_item(self, *, user_id: UUID, wishlist_id: UUID, item_id: UUID) -> None:
        async with self._store.lock:
            self._collections.get_owned_unlocked(user_id, wishlist_id)
            cur = self._store.items.get(item_id)
            if cur is None or cur.wishlist_id != wishlist_id:
                raise AppError(
                    status_code=status.HTTP_404_NOT_FOUND,
                    code="WISHLIST_ITEM_NOT_FOUND",
                    message="Wishlist item not found.",
                    headers=_headers(),
                )
            # Removes only wishlist entry — never touches catalogue, budgets, or designs.
            del self._store.items[item_id]

    async def move_item(
        self,
        *,
        user_id: UUID,
        source_wishlist_id: UUID,
        item_id: UUID,
        payload: MoveOrCopyWishlistItemRequest,
    ) -> WishlistItemResponse:
        async with self._store.lock:
            self._collections.get_owned_unlocked(user_id, source_wishlist_id)
            self._collections.get_owned_unlocked(user_id, payload.destination_wishlist_id)
            cur = self._store.items.get(item_id)
            if cur is None or cur.wishlist_id != source_wishlist_id:
                raise AppError(
                    status_code=status.HTTP_404_NOT_FOUND,
                    code="WISHLIST_ITEM_NOT_FOUND",
                    message="Wishlist item not found.",
                    headers=_headers(),
                )
            if payload.destination_wishlist_id == source_wishlist_id:
                return WishlistPriceComparisonService.resolve_item(
                    snap=self._snap, product_cards=self._cards, stored=cur
                )
            conflict = any(
                it.wishlist_id == payload.destination_wishlist_id
                and it.product_id == cur.product_id
                and it.variant_id == cur.variant_id
                for it in self._store.items.values()
            )
            if conflict:
                raise AppError(
                    status_code=status.HTTP_409_CONFLICT,
                    code="WISHLIST_ITEM_ALREADY_EXISTS",
                    message="Destination collection already contains this product and variant.",
                    headers=_headers(),
                )
            dest_count = sum(1 for it in self._store.items.values() if it.wishlist_id == payload.destination_wishlist_id)
            if dest_count >= MAX_ITEMS_PER_WISHLIST:
                raise AppError(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    code="WISHLIST_ITEM_LIMIT_REACHED",
                    message="Destination collection has reached its item limit.",
                    headers=_headers(),
                )
            # Atomic move — updates wishlist_id only after destination conflict check succeeds.
            moved = StoredWishlistItem(
                id=cur.id, wishlist_id=payload.destination_wishlist_id, product_id=cur.product_id,
                variant_id=cur.variant_id, preferred_retailer_offer_id=cur.preferred_retailer_offer_id,
                source_design_revision_id=cur.source_design_revision_id,
                saved_price=cur.saved_price, saved_currency=cur.saved_currency,
                price_observed_at=cur.price_observed_at,
                priority=cur.priority, notes=cur.notes,
                created_at=cur.created_at, updated_at=datetime.now(UTC),
            )
            self._store.items[item_id] = moved
            return WishlistPriceComparisonService.resolve_item(
                snap=self._snap, product_cards=self._cards, stored=moved
            )

    async def copy_item(
        self,
        *,
        user_id: UUID,
        source_wishlist_id: UUID,
        item_id: UUID,
        payload: MoveOrCopyWishlistItemRequest,
    ) -> WishlistItemResponse:
        async with self._store.lock:
            self._collections.get_owned_unlocked(user_id, source_wishlist_id)
            self._collections.get_owned_unlocked(user_id, payload.destination_wishlist_id)
            cur = self._store.items.get(item_id)
            if cur is None or cur.wishlist_id != source_wishlist_id:
                raise AppError(
                    status_code=status.HTTP_404_NOT_FOUND,
                    code="WISHLIST_ITEM_NOT_FOUND",
                    message="Wishlist item not found.",
                    headers=_headers(),
                )
            conflict = any(
                it.wishlist_id == payload.destination_wishlist_id
                and it.product_id == cur.product_id
                and it.variant_id == cur.variant_id
                for it in self._store.items.values()
            )
            if conflict:
                raise AppError(
                    status_code=status.HTTP_409_CONFLICT,
                    code="WISHLIST_ITEM_ALREADY_EXISTS",
                    message="Destination collection already contains this product and variant.",
                    headers=_headers(),
                )
            dest_count = sum(1 for it in self._store.items.values() if it.wishlist_id == payload.destination_wishlist_id)
            if dest_count >= MAX_ITEMS_PER_WISHLIST:
                raise AppError(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    code="WISHLIST_ITEM_LIMIT_REACHED",
                    message="Destination collection has reached its item limit.",
                    headers=_headers(),
                )
            now = datetime.now(UTC)
            copied = StoredWishlistItem(
                id=uuid4(), wishlist_id=payload.destination_wishlist_id, product_id=cur.product_id,
                variant_id=cur.variant_id, preferred_retailer_offer_id=cur.preferred_retailer_offer_id,
                source_design_revision_id=cur.source_design_revision_id,
                saved_price=cur.saved_price, saved_currency=cur.saved_currency,
                price_observed_at=cur.price_observed_at,
                priority=cur.priority, notes=cur.notes,
                created_at=now, updated_at=now,
            )
            self._store.items[copied.id] = copied
            return WishlistPriceComparisonService.resolve_item(
                snap=self._snap, product_cards=self._cards, stored=copied
            )

    async def batch_membership(
        self, *, user_id: UUID, keys: list[WishlistMembershipKey]
    ) -> WishlistMembershipBatchResponse:
        async with self._store.lock:
            fav = self._collections.ensure_default_unlocked(user_id)
            owned_ids = {w.id for w in self._store.wishlists.values() if w.user_id == user_id}
            user_items = [it for it in self._store.items.values() if it.wishlist_id in owned_ids]
            entries: list[WishlistMembershipEntry] = []
            for k in keys:
                matches = [
                    it for it in user_items
                    if it.product_id == k.product_id and it.variant_id == k.variant_id
                ]
                wids = sorted({m.wishlist_id for m in matches}, key=str)
                fav_match = next((m for m in matches if m.wishlist_id == fav.id), None)
                entries.append(
                    WishlistMembershipEntry(
                        product_id=k.product_id,
                        variant_id=k.variant_id,
                        is_saved=bool(matches),
                        is_in_favorites=fav_match is not None,
                        wishlist_ids=wids,
                        favorite_item_id=fav_match.id if fav_match else None,
                    )
                )
            return WishlistMembershipBatchResponse(
                default_wishlist_id=fav.id,
                entries=entries,
                paid_ai_triggered=False,
            )


class WishlistBudgetIntegrationService:
    """Connects wishlist items cleanly to `RoomBudgetService` (PART 14.7) & future shopping lists."""

    def __init__(
        self,
        *,
        store: _WishlistStore,
        collections: WishlistCollectionService,
        budget_service: RoomBudgetService,
        snapshot: _Snapshot,
    ) -> None:
        self._store = store
        self._collections = collections
        self._budget = budget_service
        self._snap = snapshot

    def _resolve_for_budget(
        self,
        *,
        user_id: UUID,
        wishlist_id: UUID,
        item_id: UUID,
        budget_plan_id: UUID,
        variant_id: UUID | None,
        offer_id: UUID | None,
    ) -> tuple[StoredWishlistItem, UUID, _EligibleOfferRecord, UUID, str]:
        self._collections.get_owned_unlocked(user_id, wishlist_id)
        stored = self._store.items.get(item_id)
        if stored is None or stored.wishlist_id != wishlist_id:
            raise AppError(
                status_code=status.HTTP_404_NOT_FOUND,
                code="WISHLIST_ITEM_NOT_FOUND",
                message="Wishlist item not found.",
                headers=_headers(),
            )
        plan, _allocs, _items, _cats, _room = self._budget.get_plan_snapshot_for_user(
            user_id=user_id, budget_id=budget_plan_id
        )
        pid = str(stored.product_id)
        prod = next((p for p in self._snap.products if str(p["id"]) == pid), None)
        if prod is None or ("publication_status" in prod and prod.get("publication_status") != "published"):
            raise AppError(
                status_code=status.HTTP_400_BAD_REQUEST,
                code="INELIGIBLE_PRODUCT",
                message="Saved product is no longer published or eligible for budgeting.",
                headers=_headers(),
            )
        eff_vid = variant_id or stored.variant_id
        if eff_vid is None:
            raise AppError(
                status_code=status.HTTP_400_BAD_REQUEST,
                code="VARIANT_REQUIRED",
                message="Select a specific active variant before adding this item to a room budget.",
                headers=_headers(),
            )
        eff_oid = offer_id or stored.preferred_retailer_offer_id
        offer = _pick_snapshot_offer(
            self._snap,
            product_id=stored.product_id,
            variant_id=eff_vid,
            preferred_offer_id=eff_oid,
            currency=plan.currency,
        )
        if offer is None:
            raise AppError(
                status_code=status.HTTP_400_BAD_REQUEST,
                code="INELIGIBLE_RETAILER_OFFER",
                message=f"No eligible {plan.currency} retailer offer exists for this variant.",
                headers=_headers(),
            )
        cat_id = UUID(str(prod["category_id"]))
        return stored, eff_vid, offer, cat_id, str(prod["name"])

    async def preview_add_to_budget(
        self,
        *,
        user_id: UUID,
        wishlist_id: UUID,
        item_id: UUID,
        payload: WishlistBudgetPreviewRequest,
    ) -> WishlistBudgetPreviewResponse:
        async with self._store.lock:
            stored, eff_vid, offer, cat_id, item_name = self._resolve_for_budget(
                user_id=user_id, wishlist_id=wishlist_id, item_id=item_id,
                budget_plan_id=payload.budget_plan_id,
                variant_id=payload.variant_id, offer_id=payload.retailer_offer_id,
            )
        plan, allocs, items, cats, _room = self._budget.get_plan_snapshot_for_user(
            user_id=user_id, budget_id=payload.budget_plan_id
        )
        summary = BudgetCalculationService.summarize_items(
            plan=plan, allocations=allocs, items=items, category_names=cats
        )
        unit = _q(offer.public_offer.current_price or ZERO)
        line = _q(unit * Decimal(payload.quantity))
        proj_after = _q(summary.projected_total_expenditure + line)
        rem_after = _q(plan.total_budget - proj_after)
        cat_sum = next((c for c in summary.categories if c.category_id == cat_id), None)
        cat_alloc = _q(cat_sum.allocated_amount) if cat_sum else ZERO
        cat_after = _q((cat_sum.projected_expenditure if cat_sum else ZERO) + line)
        cat_rem = _q(cat_alloc - cat_after)
        exceeds_cat = cat_alloc > ZERO and cat_after > cat_alloc
        exceeds_room = proj_after > plan.total_budget
        already = any(it.retailer_offer_id == offer.public_offer.id for it in items)

        warnings: list[str] = []
        if exceeds_cat:
            warnings.append("Adding this item exceeds the remaining category allocation.")
        if exceeds_room:
            warnings.append("Adding this item exceeds the overall room budget.")
        if already:
            warnings.append("This retailer offer is already present in the selected budget plan.")
        if not summary.is_projection_complete:
            warnings.append("Room budget contains unpriced items; projected totals are incomplete.")

        return WishlistBudgetPreviewResponse(
            wishlist_item_id=stored.id,
            budget_plan_id=plan.id,
            session_version=plan.version,
            product_id=stored.product_id,
            variant_id=eff_vid,
            retailer_offer_id=offer.public_offer.id,
            item_name=item_name,
            quantity=payload.quantity,
            currency=plan.currency,
            unit_price=unit,
            estimated_line_cost=line,
            current_projected_expenditure=summary.projected_total_expenditure,
            projected_expenditure_after_add=proj_after,
            projected_remaining_budget=rem_after,
            projected_category_expenditure=cat_after,
            category_allocation=cat_alloc,
            projected_category_remaining=cat_rem,
            exceeds_category_allocation=exceeds_cat,
            exceeds_room_budget=exceeds_room,
            is_projection_complete=summary.is_projection_complete,
            already_in_budget=already,
            warnings=warnings,
            paid_ai_triggered=False,
            visual_design_modified=False,
        )

    async def add_to_budget(
        self,
        *,
        user_id: UUID,
        wishlist_id: UUID,
        item_id: UUID,
        payload: WishlistAddToBudgetRequest,
    ) -> WishlistAddToBudgetResponse:
        async with self._store.lock:
            stored, eff_vid, offer, cat_id, item_name = self._resolve_for_budget(
                user_id=user_id, wishlist_id=wishlist_id, item_id=item_id,
                budget_plan_id=payload.budget_plan_id,
                variant_id=payload.variant_id, offer_id=payload.retailer_offer_id,
            )
        pub = offer.public_offer
        unit = _q(pub.current_price or ZERO)
        self._budget.register_category(cat_id, self._snap.active_cats[str(cat_id)]["name"])
        self._budget.register_offer(
            CatalogueOfferLookup(
                product_id=stored.product_id,
                variant_id=eff_vid,
                offer_id=pub.id,
                category_id=cat_id,
                item_name=item_name,
                unit_price=unit,
                currency=pub.currency,
                observed_at=pub.price_observed_at,
                is_eligible=True,
            )
        )
        added = self._budget.add_item(
            user_id=user_id,
            budget_id=payload.budget_plan_id,
            payload=CreateBudgetItemRequest(
                expected_version=payload.expected_version,
                category_id=cat_id,
                item_name=item_name[:160],
                quantity=payload.quantity,
                product_id=stored.product_id,
                variant_id=eff_vid,
                retailer_offer_id=pub.id,
                source_design_revision_id=stored.source_design_revision_id,
                allow_duplicate_catalogue_item=payload.allow_duplicate_catalogue_item,
            ),
        )
        plan = self._budget.get_plan(user_id=user_id, budget_id=payload.budget_plan_id)
        summary = self._budget.get_summary(user_id=user_id, budget_id=payload.budget_plan_id)
        return WishlistAddToBudgetResponse(
            wishlist_item_id=stored.id,
            budget_plan_id=plan.id,
            session_version=plan.version,
            added_item=added,
            summary=summary,
            paid_ai_triggered=False,
            visual_design_modified=False,
        )


class WishlistService:
    """Unified facade implementing the full `WishlistBackend` protocol."""

    def __init__(
        self,
        *,
        snapshot: _Snapshot,
        product_cards: dict[str, PublicProductCard],
        budget_service: RoomBudgetService,
    ) -> None:
        self._store = _WishlistStore()
        self.collections = WishlistCollectionService(self._store)
        self.items = WishlistItemService(
            store=self._store, collections=self.collections, snapshot=snapshot, product_cards=product_cards
        )
        self.budget = WishlistBudgetIntegrationService(
            store=self._store, collections=self.collections, budget_service=budget_service, snapshot=snapshot
        )

    def register_room(self, room: OwnedRoomRef) -> None:
        self._store.rooms[room.room_id] = room

    def register_design_revision(self, revision_id: UUID, owner_id: UUID) -> None:
        self._store.design_revisions[revision_id] = owner_id

    async def list_collections(self, *, user_id: UUID) -> list[WishlistResponse]:
        return await self.collections.list_collections(user_id=user_id)

    async def create_collection(self, *, user_id: UUID, payload: CreateWishlistRequest) -> WishlistResponse:
        return await self.collections.create_collection(user_id=user_id, payload=payload)

    async def get_collection(self, *, user_id: UUID, wishlist_id: UUID) -> WishlistResponse:
        return await self.collections.get_collection(user_id=user_id, wishlist_id=wishlist_id)

    async def update_collection(self, *, user_id: UUID, wishlist_id: UUID, payload: UpdateWishlistRequest) -> WishlistResponse:
        return await self.collections.update_collection(user_id=user_id, wishlist_id=wishlist_id, payload=payload)

    async def delete_collection(self, *, user_id: UUID, wishlist_id: UUID) -> None:
        return await self.collections.delete_collection(user_id=user_id, wishlist_id=wishlist_id)

    async def list_items(self, **kwargs: Any) -> PaginatedWishlistItemsResponse:
        return await self.items.list_items(**kwargs)

    async def save_item(self, *, user_id: UUID, wishlist_id: UUID, payload: SaveWishlistItemRequest) -> WishlistItemResponse:
        return await self.items.save_item(user_id=user_id, wishlist_id=wishlist_id, payload=payload)

    async def update_item(self, *, user_id: UUID, wishlist_id: UUID, item_id: UUID, payload: UpdateWishlistItemRequest) -> WishlistItemResponse:
        return await self.items.update_item(user_id=user_id, wishlist_id=wishlist_id, item_id=item_id, payload=payload)

    async def remove_item(self, *, user_id: UUID, wishlist_id: UUID, item_id: UUID) -> None:
        return await self.items.remove_item(user_id=user_id, wishlist_id=wishlist_id, item_id=item_id)

    async def move_item(self, *, user_id: UUID, wishlist_id: UUID, item_id: UUID, payload: MoveOrCopyWishlistItemRequest) -> WishlistItemResponse:
        return await self.items.move_item(user_id=user_id, source_wishlist_id=wishlist_id, item_id=item_id, payload=payload)

    async def copy_item(self, *, user_id: UUID, wishlist_id: UUID, item_id: UUID, payload: MoveOrCopyWishlistItemRequest) -> WishlistItemResponse:
        return await self.items.copy_item(user_id=user_id, source_wishlist_id=wishlist_id, item_id=item_id, payload=payload)

    async def batch_membership(self, *, user_id: UUID, keys: list[WishlistMembershipKey]) -> WishlistMembershipBatchResponse:
        return await self.items.batch_membership(user_id=user_id, keys=keys)

    async def preview_add_to_budget(self, *, user_id: UUID, wishlist_id: UUID, item_id: UUID, payload: WishlistBudgetPreviewRequest) -> WishlistBudgetPreviewResponse:
        return await self.budget.preview_add_to_budget(user_id=user_id, wishlist_id=wishlist_id, item_id=item_id, payload=payload)

    async def add_to_budget(self, *, user_id: UUID, wishlist_id: UUID, item_id: UUID, payload: WishlistAddToBudgetRequest) -> WishlistAddToBudgetResponse:
        return await self.budget.add_to_budget(user_id=user_id, wishlist_id=wishlist_id, item_id=item_id, payload=payload)
