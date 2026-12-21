"""Room-Based Furniture Shopping List System services (PART 14.10).

Service boundaries:
  - `ShoppingListCalculationService`
  - `ShoppingListPurchaseTrackingService`
  - `ShoppingListPriceRefreshService`
  - `ShoppingListBudgetIntegrationService`
  - `ShoppingListItemService`
  - `ShoppingListService`

Authoritative monetary math uses `Decimal` (`ROUND_HALF_UP`, `0.01`).
Purchase status and `purchased_quantity` are derived strictly from authoritative
purchase records. Outbound retailer links are revalidated through `RetailerUrlValidator`.
Zero paid AI requests; zero arbitrary client redirect URLs.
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
    PRICE_FRESHNESS_HOURS,
    AvailabilityStatus,
    FreshnessState,
    classify_freshness,
)
from app.schemas.budget import CreateBudgetItemRequest, MONEY_QUANT
from app.schemas.media import APPROVAL_RIGHTS_STATUSES
from app.schemas.public_catalogue import PublicMediaAsset, PublicProductCard
from app.schemas.rooms import SupportedCurrency
from app.schemas.shopping_lists import (
    BudgetSyncConfirmRequest,
    BudgetSyncConfirmResponse,
    BudgetSyncPreviewRequest,
    BudgetSyncPreviewResponse,
    BudgetSyncRow,
    CorrectPurchaseRequest,
    CreateShoppingListItemRequest,
    CreateShoppingListRequest,
    PaginatedShoppingListItemsResponse,
    PurchaseRecordResponse,
    PurchaseStatus,
    RecordPurchaseRequest,
    RetailerGroupSummary,
    ShoppingListImportConfirmRequest,
    ShoppingListImportConfirmResponse,
    ShoppingListImportPreviewRequest,
    ShoppingListImportPreviewResponse,
    ShoppingListImportPreviewRow,
    ShoppingListItemResponse,
    ShoppingListResponse,
    ShoppingListStatus,
    ShoppingListSummaryResponse,
    ShoppingPriceRefreshProposal,
    ShoppingPriceRefreshRequest,
    ShoppingPriceRefreshResponse,
    ShoppingPriority,
    UpdateShoppingListItemRequest,
    UpdateShoppingListRequest,
)
from app.services.budget_planner import CatalogueOfferLookup, RoomBudgetService
from app.services.public_catalogue import (
    _EligibleOfferRecord,
    _Snapshot,
    is_category_effectively_active,
)
from app.services.retailer_urls import RetailerUrlValidator
from app.services.wishlists import WishlistService

ZERO = Decimal("0.00")
HUNDRED = Decimal("100.00")


def _q(val: Decimal) -> Decimal:
    return val.quantize(MONEY_QUANT, rounding=ROUND_HALF_UP)


def _headers() -> dict[str, str]:
    return {"Cache-Control": "private, no-store"}


@dataclass(frozen=True, slots=True)
class ShoppingRoomRef:
    project_id: UUID
    room_id: UUID
    user_id: UUID
    name: str
    currency: SupportedCurrency


@dataclass(frozen=True, slots=True)
class StoredShoppingList:
    id: UUID
    user_id: UUID
    room_id: UUID
    design_revision_id: UUID | None
    budget_plan_id: UUID | None
    name: str
    description: str | None
    currency: SupportedCurrency
    status: ShoppingListStatus
    version: int
    created_at: datetime
    updated_at: datetime
    archived_at: datetime | None


@dataclass(frozen=True, slots=True)
class StoredShoppingListItem:
    id: UUID
    shopping_list_id: UUID
    product_id: UUID | None
    variant_id: UUID | None
    retailer_offer_id: UUID | None
    budget_item_id: UUID | None
    recognized_object_id: UUID | None
    source_design_revision_id: UUID | None
    category_id: UUID | None
    item_name: str
    quantity: int
    estimated_unit_price: Decimal | None
    price_observed_at: datetime | None
    priority: ShoppingPriority
    is_excluded: bool
    notes: str | None
    created_at: datetime
    updated_at: datetime


@dataclass(frozen=True, slots=True)
class StoredPurchaseRecord:
    id: UUID
    shopping_list_item_id: UUID
    quantity: int
    actual_unit_price: Decimal | None
    additional_cost: Decimal | None
    idempotency_key: str | None
    purchased_at: datetime
    notes: str | None
    created_at: datetime
    updated_at: datetime


def _has_approved_media(snap: _Snapshot, pid: str, vid: str | None) -> bool:
    for img in snap.images_by_product.get(pid, ()):
        if not bool(img.get("is_public_eligible", False)):
            continue
        if img.get("media_status") != "ready":
            continue
        if img.get("rights_status") not in APPROVAL_RIGHTS_STATUSES:
            continue
        iv = img.get("variant_id")
        if vid is not None and iv is not None and str(iv) != vid:
            continue
        return True
    return False


def _validate_eligible_offer(
    snap: _Snapshot,
    *,
    product_id: UUID,
    variant_id: UUID | None,
    offer_id: UUID | None,
    currency: SupportedCurrency,
) -> tuple[_EligibleOfferRecord | None, str | None, bool]:
    recs = snap.offers_by_product.get(str(product_id), ())
    vid_s = str(variant_id) if variant_id is not None else None
    candidates = [
        r for r in recs
        if (offer_id is None or r.public_offer.id == offer_id)
        and (vid_s is None or str(r.public_offer.variant_id) == vid_s)
        and r.public_offer.currency == currency
        and r.price_eval.offer_status == "active"
        and r.public_offer.current_price is not None
        and r.public_offer.current_price >= ZERO
    ]
    if not candidates:
        return None, None, False
    candidates.sort(
        key=lambda r: (
            r.public_offer.current_price if r.public_offer.current_price is not None else Decimal("999999999999"),
            str(r.public_offer.id),
        )
    )
    chosen = candidates[0]
    rid = str(chosen.public_offer.retailer.id)
    ret = snap.active_retailers.get(rid)
    domains = snap.domains_by_retailer.get(rid)
    if not ret or not bool(ret.get("is_active", False)) or not domains:
        return chosen, None, False
    try:
        safe_url = RetailerUrlValidator.validate_url(
            chosen.public_offer.product_url,
            retailer_is_active=True,
            domains=domains,
        )
        return chosen, safe_url, True
    except ValueError:
        return chosen, None, False


class _ShoppingStore:
    def __init__(self) -> None:
        self.lock = asyncio.Lock()
        self.rooms: dict[tuple[UUID, UUID], ShoppingRoomRef] = {}
        self.rooms_by_id: dict[UUID, ShoppingRoomRef] = {}
        self.design_revisions: dict[UUID, UUID] = {}
        self.lists: dict[UUID, StoredShoppingList] = {}
        self.items: dict[UUID, StoredShoppingListItem] = {}
        self.purchases: dict[UUID, StoredPurchaseRecord] = {}


def _purchase_to_response(rec: StoredPurchaseRecord) -> PurchaseRecordResponse:
    total: Decimal | None = None
    if rec.actual_unit_price is not None:
        base = _q(Decimal(rec.quantity) * rec.actual_unit_price)
        extra = _q(rec.additional_cost) if rec.additional_cost is not None else ZERO
        total = _q(base + extra)
    return PurchaseRecordResponse(
        id=rec.id,
        shopping_list_item_id=rec.shopping_list_item_id,
        quantity=rec.quantity,
        actual_unit_price=rec.actual_unit_price,
        additional_cost=rec.additional_cost,
        recorded_total_cost=total,
        purchased_at=rec.purchased_at,
        notes=rec.notes,
        created_at=rec.created_at,
        updated_at=rec.updated_at,
    )


class ShoppingListCalculationService:
    """Authoritative Decimal-only partial purchase & expenditure math engine."""

    @staticmethod
    def derive_item_metrics(
        *,
        item: StoredShoppingListItem,
        purchase_records: list[StoredPurchaseRecord],
    ) -> tuple[int, int, PurchaseStatus, Decimal | None, Decimal | None, Decimal, bool]:
        purchased_qty = sum(r.quantity for r in purchase_records)
        remaining_qty = max(0, item.quantity - purchased_qty)
        if item.is_excluded:
            p_status: PurchaseStatus = "excluded"
        elif purchased_qty == 0:
            p_status = "planned"
        elif purchased_qty < item.quantity:
            p_status = "partially_purchased"
        else:
            p_status = "purchased"

        est_line = (
            _q(Decimal(item.quantity) * item.estimated_unit_price)
            if item.estimated_unit_price is not None
            else None
        )
        est_rem = (
            _q(Decimal(remaining_qty) * item.estimated_unit_price)
            if (not item.is_excluded and item.estimated_unit_price is not None and remaining_qty > 0)
            else (ZERO if (item.is_excluded or remaining_qty == 0) else None)
        )
        confirmed = ZERO
        unknown_cost = False
        for rec in purchase_records:
            if rec.actual_unit_price is None:
                unknown_cost = True
                continue
            confirmed += _q(Decimal(rec.quantity) * rec.actual_unit_price)
            if rec.additional_cost is not None:
                confirmed += _q(rec.additional_cost)
        return (
            purchased_qty,
            remaining_qty,
            p_status,
            est_line,
            est_rem,
            _q(confirmed),
            unknown_cost,
        )

    @staticmethod
    def build_summary(
        *,
        sl: StoredShoppingList,
        items: list[ShoppingListItemResponse],
        remaining_room_budget: Decimal | None,
    ) -> ShoppingListSummaryResponse:
        total_req = 0
        total_pur = 0
        total_rem = 0
        est_rem_sum = ZERO
        confirmed_sum = ZERO
        unpriced_rem = 0
        unknown_pur_cost = 0
        stale_prices = 0
        retailer_buckets: dict[str, dict[str, Any]] = {}
        warnings: list[str] = []

        for it in items:
            # Always preserve confirmed purchase expenditure even when unpurchased remainder is excluded.
            confirmed_sum += it.confirmed_purchase_expenditure
            if it.has_unknown_purchase_cost:
                unknown_pur_cost += 1
            if it.purchase_status == "excluded":
                # Include already-purchased qty only if needed; excluded unpurchased qty omitted from denominator.
                total_pur += it.purchased_quantity
                total_req += it.purchased_quantity
                continue

            total_req += it.quantity
            total_pur += it.purchased_quantity
            total_rem += it.remaining_quantity

            if it.price_freshness == "stale":
                stale_prices += 1
            if it.remaining_quantity > 0:
                if it.estimated_remaining_expenditure is None:
                    unpriced_rem += 1
                else:
                    est_rem_sum += it.estimated_remaining_expenditure

            rkey = it.retailer_name or "Manual / Unassigned"
            rb = retailer_buckets.setdefault(
                rkey, {"count": 0, "subtotal": ZERO, "unpriced": False}
            )
            rb["count"] += 1
            if it.remaining_quantity > 0:
                if it.estimated_remaining_expenditure is None:
                    rb["unpriced"] = True
                else:
                    rb["subtotal"] += it.estimated_remaining_expenditure

        projected = _q(confirmed_sum + est_rem_sum)
        pct = (
            _q((Decimal(total_pur) / Decimal(total_req)) * HUNDRED)
            if total_req > 0
            else None
        )
        is_complete = unpriced_rem == 0 and unknown_pur_cost == 0

        if unpriced_rem > 0:
            warnings.append(
                f"{unpriced_rem} remaining item(s) lack estimated prices; totals are incomplete."
            )
        if unknown_pur_cost > 0:
            warnings.append(
                f"{unknown_pur_cost} item(s) have purchase records without recorded actual cost."
            )
        if stale_prices > 0:
            warnings.append(
                f"{stale_prices} item(s) have stale prices (> {PRICE_FRESHNESS_HOURS}h old)."
            )
        if remaining_room_budget is not None and remaining_room_budget < ZERO:
            warnings.append(
                f"Linked room budget is over budget by {sl.currency} {abs(remaining_room_budget)}."
            )

        retailer_groups = [
            RetailerGroupSummary(
                retailer_name=name,
                item_count=int(b["count"]),
                estimated_remaining_subtotal=None if b["unpriced"] else _q(b["subtotal"]),
                currency=sl.currency,
                has_unpriced_items=bool(b["unpriced"]),
            )
            for name, b in sorted(retailer_buckets.items())
        ]

        return ShoppingListSummaryResponse(
            shopping_list_id=sl.id,
            version=sl.version,
            currency=sl.currency,
            total_items=len(items),
            total_requested_quantity=total_req,
            total_purchased_quantity=total_pur,
            total_remaining_quantity=total_rem,
            purchase_completion_percentage=pct,
            estimated_remaining_expenditure=_q(est_rem_sum),
            confirmed_purchase_expenditure=_q(confirmed_sum),
            projected_total_expenditure=projected,
            is_projection_complete=is_complete,
            unpriced_remaining_item_count=unpriced_rem,
            unknown_purchase_cost_count=unknown_pur_cost,
            stale_price_count=stale_prices,
            linked_budget_plan_id=sl.budget_plan_id,
            remaining_room_budget=remaining_room_budget,
            retailer_groups=retailer_groups,
            warnings=warnings,
            paid_ai_triggered=False,
        )


class ShoppingListPurchaseTrackingService:
    """Authoritative purchase ledger enforcing quantity bounds & idempotency."""

    def __init__(self, store: _ShoppingStore) -> None:
        self._store = store

    def list_for_item(self, item_id: UUID) -> list[StoredPurchaseRecord]:
        rows = [r for r in self._store.purchases.values() if r.shopping_list_item_id == item_id]
        rows.sort(key=lambda r: (r.purchased_at, str(r.id)))
        return rows

    def record_purchase_unlocked(
        self,
        *,
        sl: StoredShoppingList,
        item: StoredShoppingListItem,
        payload: RecordPurchaseRequest,
    ) -> tuple[StoredPurchaseRecord, StoredShoppingList]:
        if payload.idempotency_key:
            existing = next(
                (
                    r for r in self._store.purchases.values()
                    if r.shopping_list_item_id == item.id and r.idempotency_key == payload.idempotency_key
                ),
                None,
            )
            if existing is not None:
                return existing, sl

        existing_qty = sum(r.quantity for r in self.list_for_item(item.id))
        if existing_qty + payload.quantity > item.quantity:
            raise AppError(
                status_code=status.HTTP_409_CONFLICT,
                code="PURCHASE_QTY_EXCEEDS_REQUESTED",
                message=(
                    f"Recording {payload.quantity} purchased would exceed requested quantity "
                    f"({item.quantity}); currently purchased: {existing_qty}."
                ),
                headers=_headers(),
            )
        now = datetime.now(UTC)
        rec = StoredPurchaseRecord(
            id=uuid4(),
            shopping_list_item_id=item.id,
            quantity=payload.quantity,
            actual_unit_price=_q(payload.actual_unit_price) if payload.actual_unit_price is not None else None,
            additional_cost=_q(payload.additional_cost) if payload.additional_cost is not None else None,
            idempotency_key=payload.idempotency_key,
            purchased_at=payload.purchased_at or now,
            notes=payload.notes,
            created_at=now,
            updated_at=now,
        )
        self._store.purchases[rec.id] = rec
        upd_sl = StoredShoppingList(
            id=sl.id, user_id=sl.user_id, room_id=sl.room_id,
            design_revision_id=sl.design_revision_id, budget_plan_id=sl.budget_plan_id,
            name=sl.name, description=sl.description, currency=sl.currency,
            status=sl.status, version=sl.version + 1,
            created_at=sl.created_at, updated_at=now, archived_at=sl.archived_at,
        )
        self._store.lists[sl.id] = upd_sl
        return rec, upd_sl

    def correct_purchase_unlocked(
        self,
        *,
        sl: StoredShoppingList,
        item: StoredShoppingListItem,
        purchase_id: UUID,
        payload: CorrectPurchaseRequest,
    ) -> tuple[StoredPurchaseRecord, StoredShoppingList]:
        cur = self._store.purchases.get(purchase_id)
        if cur is None or cur.shopping_list_item_id != item.id:
            raise AppError(
                status_code=status.HTTP_404_NOT_FOUND,
                code="PURCHASE_RECORD_NOT_FOUND",
                message="Purchase record not found for this item.",
                headers=_headers(),
            )
        next_qty = payload.quantity if payload.quantity is not None else cur.quantity
        other_qty = sum(
            r.quantity for r in self.list_for_item(item.id) if r.id != purchase_id
        )
        if other_qty + next_qty > item.quantity:
            raise AppError(
                status_code=status.HTTP_409_CONFLICT,
                code="PURCHASE_QTY_EXCEEDS_REQUESTED",
                message="Corrected purchase quantity exceeds item requested quantity.",
                headers=_headers(),
            )
        next_unit = (
            None
            if payload.clear_actual_unit_price
            else (_q(payload.actual_unit_price) if payload.actual_unit_price is not None else cur.actual_unit_price)
        )
        next_extra = (
            None
            if payload.clear_additional_cost
            else (_q(payload.additional_cost) if payload.additional_cost is not None else cur.additional_cost)
        )
        next_notes = (
            None if payload.clear_notes else (payload.notes if payload.notes is not None else cur.notes)
        )
        now = datetime.now(UTC)
        upd = StoredPurchaseRecord(
            id=cur.id, shopping_list_item_id=cur.shopping_list_item_id,
            quantity=next_qty, actual_unit_price=next_unit, additional_cost=next_extra,
            idempotency_key=cur.idempotency_key, purchased_at=cur.purchased_at,
            notes=next_notes, created_at=cur.created_at, updated_at=now,
        )
        self._store.purchases[purchase_id] = upd
        upd_sl = StoredShoppingList(
            id=sl.id, user_id=sl.user_id, room_id=sl.room_id,
            design_revision_id=sl.design_revision_id, budget_plan_id=sl.budget_plan_id,
            name=sl.name, description=sl.description, currency=sl.currency,
            status=sl.status, version=sl.version + 1,
            created_at=sl.created_at, updated_at=now, archived_at=sl.archived_at,
        )
        self._store.lists[sl.id] = upd_sl
        return upd, upd_sl


class ShoppingListPriceRefreshService:
    """Two-step price refresh preview & confirmed update (never alters purchase records)."""

    @staticmethod
    def build_proposals(
        *,
        snap: _Snapshot,
        sl: StoredShoppingList,
        items: list[StoredShoppingListItem],
    ) -> list[ShoppingPriceRefreshProposal]:
        out: list[ShoppingPriceRefreshProposal] = []
        for it in items:
            if it.product_id is None or it.is_excluded:
                continue
            offer, _url, verified = _validate_eligible_offer(
                snap,
                product_id=it.product_id,
                variant_id=it.variant_id,
                offer_id=it.retailer_offer_id,
                currency=sl.currency,
            )
            if offer is None or not verified or offer.public_offer.current_price is None:
                out.append(
                    ShoppingPriceRefreshProposal(
                        item_id=it.id,
                        item_name=it.item_name,
                        current_estimated_unit_price=it.estimated_unit_price,
                        proposed_estimated_unit_price=None,
                        price_changed=False,
                        price_freshness="unknown",
                        unavailable_reason="No active verified-domain offer in this currency.",
                    )
                )
                continue
            proposed = _q(offer.public_offer.current_price)
            out.append(
                ShoppingPriceRefreshProposal(
                    item_id=it.id,
                    item_name=it.item_name,
                    current_estimated_unit_price=it.estimated_unit_price,
                    proposed_estimated_unit_price=proposed,
                    price_changed=it.estimated_unit_price != proposed,
                    price_freshness=classify_freshness(
                        offer.public_offer.price_observed_at,
                        max_age_hours=PRICE_FRESHNESS_HOURS,
                        now=snap.now,
                    ),
                )
            )
        return out


class ShoppingListBudgetIntegrationService:
    """Transactional single-source-of-truth synchronization with `RoomBudgetService`."""

    def __init__(
        self,
        *,
        store: _ShoppingStore,
        purchases: ShoppingListPurchaseTrackingService,
        budget_service: RoomBudgetService,
        snap: _Snapshot,
    ) -> None:
        self._store = store
        self._purchases = purchases
        self._budget = budget_service
        self._snap = snap

    def build_preview(
        self,
        *,
        user_id: UUID,
        sl: StoredShoppingList,
        items: list[StoredShoppingListItem],
        payload: BudgetSyncPreviewRequest,
    ) -> BudgetSyncPreviewResponse:
        plan, _alloc, budget_items, _cats, _room = self._budget.get_plan_snapshot_for_user(
            user_id=user_id, budget_id=payload.budget_plan_id
        )
        if plan.currency != sl.currency:
            raise AppError(
                status_code=status.HTTP_400_BAD_REQUEST,
                code="CURRENCY_MISMATCH",
                message=f"Budget plan currency '{plan.currency}' does not match shopping list '{sl.currency}'.",
                headers=_headers(),
            )
        budget_by_id = {b.id: b for b in budget_items}
        rows: list[BudgetSyncRow] = []
        for it in items:
            recs = self._purchases.list_for_item(it.id)
            p_qty, _rem, p_status, _el, _er, conf_sum, unk = ShoppingListCalculationService.derive_item_metrics(
                item=it, purchase_records=recs
            )
            conf_total = None if (p_qty > 0 and unk) else (conf_sum if p_qty > 0 else None)
            if it.budget_item_id is not None and it.budget_item_id in budget_by_id:
                rows.append(
                    BudgetSyncRow(
                        shopping_list_item_id=it.id,
                        budget_item_id=it.budget_item_id,
                        action="sync_linked_item",
                        item_name=it.item_name,
                        quantity=it.quantity,
                        purchased_quantity=p_qty,
                        purchase_status=p_status,
                        confirmed_actual_total=conf_total,
                        estimated_unit_price=it.estimated_unit_price,
                        detail="Updates existing linked budget item (zero double-counting).",
                    )
                )
            elif it.category_id is None:
                rows.append(
                    BudgetSyncRow(
                        shopping_list_item_id=it.id,
                        budget_item_id=None,
                        action="skip_unavailable",
                        item_name=it.item_name,
                        quantity=it.quantity,
                        purchased_quantity=p_qty,
                        purchase_status=p_status,
                        confirmed_actual_total=conf_total,
                        estimated_unit_price=it.estimated_unit_price,
                        detail="Assign a catalogue category before adding to a room budget plan.",
                    )
                )
            else:
                rows.append(
                    BudgetSyncRow(
                        shopping_list_item_id=it.id,
                        budget_item_id=None,
                        action="create_budget_item",
                        item_name=it.item_name,
                        quantity=it.quantity,
                        purchased_quantity=p_qty,
                        purchase_status=p_status,
                        confirmed_actual_total=conf_total,
                        estimated_unit_price=it.estimated_unit_price,
                        detail="Creates one authoritative linked budget entry.",
                    )
                )
        return BudgetSyncPreviewResponse(
            shopping_list_id=sl.id,
            budget_plan_id=plan.id,
            shopping_list_version=sl.version,
            budget_plan_version=plan.version,
            currency=sl.currency,
            rows=rows,
            paid_ai_triggered=False,
            visual_design_modified=False,
        )

    def confirm_sync_unlocked(
        self,
        *,
        user_id: UUID,
        sl: StoredShoppingList,
        payload: BudgetSyncConfirmRequest,
    ) -> BudgetSyncConfirmResponse:
        if sl.version != payload.expected_list_version:
            raise AppError(
                status_code=status.HTTP_409_CONFLICT,
                code="SHOPPING_LIST_VERSION_CONFLICT",
                message="Shopping list changed concurrently; reload and retry.",
                headers=_headers(),
            )
        plan, _alloc, budget_items, _cats, _room = self._budget.get_plan_snapshot_for_user(
            user_id=user_id, budget_id=payload.budget_plan_id
        )
        if plan.currency != sl.currency:
            raise AppError(
                status_code=status.HTTP_400_BAD_REQUEST,
                code="CURRENCY_MISMATCH",
                message="Budget plan currency does not match shopping list currency.",
                headers=_headers(),
            )
        if plan.version != payload.expected_budget_version:
            raise AppError(
                status_code=status.HTTP_409_CONFLICT,
                code="BUDGET_VERSION_CONFLICT",
                message="Budget plan changed concurrently; refresh preview and retry.",
                headers=_headers(),
            )

        budget_by_id = {b.id: b for b in budget_items}
        cur_budget_ver = plan.version
        created_cnt = 0
        updated_cnt = 0
        seen: set[UUID] = set()
        now = datetime.now(UTC)

        for iid in payload.item_ids:
            if iid in seen:
                continue
            seen.add(iid)
            it = self._store.items.get(iid)
            if it is None or it.shopping_list_id != sl.id:
                raise AppError(
                    status_code=status.HTTP_404_NOT_FOUND,
                    code="SHOPPING_LIST_ITEM_NOT_FOUND",
                    message="Shopping list item not found.",
                    headers=_headers(),
                )
            recs = self._purchases.list_for_item(it.id)
            p_qty, _rem, p_status, _el, _er, conf_sum, unk = ShoppingListCalculationService.derive_item_metrics(
                item=it, purchase_records=recs
            )
            conf_total = None if (p_qty > 0 and unk) else (conf_sum if p_qty > 0 else None)

            if it.budget_item_id is not None and it.budget_item_id in budget_by_id:
                new_plan, _upd, _sum = self._budget.sync_linked_item_atomic(
                    user_id=user_id,
                    budget_id=plan.id,
                    budget_item_id=it.budget_item_id,
                    expected_version=cur_budget_ver,
                    quantity=it.quantity,
                    purchased_quantity=p_qty,
                    confirmed_actual_total=conf_total,
                    estimated_unit_price=it.estimated_unit_price,
                    expense_status=p_status,
                )
                cur_budget_ver = new_plan.version
                updated_cnt += 1
            elif it.category_id is not None:
                if it.retailer_offer_id is not None and it.product_id is not None and it.variant_id is not None:
                    offer, _url, ok = _validate_eligible_offer(
                        self._snap,
                        product_id=it.product_id,
                        variant_id=it.variant_id,
                        offer_id=it.retailer_offer_id,
                        currency=sl.currency,
                    )
                    if offer is not None and ok and offer.public_offer.current_price is not None:
                        self._budget.register_offer(
                            CatalogueOfferLookup(
                                product_id=it.product_id,
                                variant_id=it.variant_id,
                                offer_id=it.retailer_offer_id,
                                category_id=it.category_id,
                                item_name=it.item_name,
                                unit_price=_q(offer.public_offer.current_price),
                                currency=sl.currency,
                                observed_at=offer.public_offer.price_observed_at,
                                is_eligible=True,
                            )
                        )
                added = self._budget.add_item(
                    user_id=user_id,
                    budget_id=plan.id,
                    payload=CreateBudgetItemRequest(
                        expected_version=cur_budget_ver,
                        category_id=it.category_id,
                        item_name=it.item_name,
                        quantity=it.quantity,
                        product_id=it.product_id,
                        variant_id=it.variant_id,
                        retailer_offer_id=it.retailer_offer_id,
                        source_design_revision_id=it.source_design_revision_id,
                        estimated_unit_price=it.estimated_unit_price,
                        expense_status="planned",
                        allow_duplicate_catalogue_item=True,
                    ),
                )
                cur_budget_ver += 1
                # Immediately reflect partial/full purchase record state without silently overriding.
                if p_qty > 0 or p_status != "planned":
                    new_plan, _upd, _sum = self._budget.sync_linked_item_atomic(
                        user_id=user_id,
                        budget_id=plan.id,
                        budget_item_id=added.id,
                        expected_version=cur_budget_ver,
                        quantity=it.quantity,
                        purchased_quantity=p_qty,
                        confirmed_actual_total=conf_total,
                        estimated_unit_price=it.estimated_unit_price,
                        expense_status=p_status,
                    )
                    cur_budget_ver = new_plan.version
                self._store.items[it.id] = StoredShoppingListItem(
                    id=it.id, shopping_list_id=it.shopping_list_id, product_id=it.product_id,
                    variant_id=it.variant_id, retailer_offer_id=it.retailer_offer_id,
                    budget_item_id=added.id, recognized_object_id=it.recognized_object_id,
                    source_design_revision_id=it.source_design_revision_id,
                    category_id=it.category_id, item_name=it.item_name,
                    quantity=it.quantity, estimated_unit_price=it.estimated_unit_price,
                    price_observed_at=it.price_observed_at, priority=it.priority,
                    is_excluded=it.is_excluded, notes=it.notes,
                    created_at=it.created_at, updated_at=now,
                )
                created_cnt += 1

        new_list_ver = sl.version + 1
        self._store.lists[sl.id] = StoredShoppingList(
            id=sl.id, user_id=sl.user_id, room_id=sl.room_id,
            design_revision_id=sl.design_revision_id, budget_plan_id=plan.id,
            name=sl.name, description=sl.description, currency=sl.currency,
            status=sl.status, version=new_list_ver,
            created_at=sl.created_at, updated_at=now, archived_at=sl.archived_at,
        )
        return BudgetSyncConfirmResponse(
            shopping_list_id=sl.id,
            budget_plan_id=plan.id,
            shopping_list_version=new_list_ver,
            budget_plan_version=cur_budget_ver,
            synced_item_count=created_cnt + updated_cnt,
            created_budget_item_count=created_cnt,
            updated_budget_item_count=updated_cnt,
            paid_ai_triggered=False,
            visual_design_modified=False,
        )


class ShoppingListItemService:
    """Resolves catalogue metadata safely & manages item lifecycle + import preview/confirm."""

    def __init__(
        self,
        *,
        store: _ShoppingStore,
        purchases: ShoppingListPurchaseTrackingService,
        snap: _Snapshot,
        cards: dict[str, PublicProductCard],
    ) -> None:
        self._store = store
        self._purchases = purchases
        self._snap = snap
        self._cards = cards

    def resolve_item(self, sl: StoredShoppingList, item: StoredShoppingListItem) -> ShoppingListItemResponse:
        recs = self._purchases.list_for_item(item.id)
        p_qty, rem_qty, p_status, est_line, est_rem, conf_sum, unk_cost = (
            ShoppingListCalculationService.derive_item_metrics(item=item, purchase_records=recs)
        )
        purchase_dtos = [_purchase_to_response(r) for r in recs]

        is_avail = True
        unavail_reason: str | None = None
        slug: str | None = None
        var_name: str | None = None
        cat_name: str | None = None
        ret_name: str | None = None
        ret_url: str | None = None
        ret_verified = False
        latest_price: Decimal | None = None
        p_fresh: FreshnessState = "unknown"
        avail_status: AvailabilityStatus = "unknown"
        img: PublicMediaAsset | None = None
        display_name = item.item_name

        if item.category_id is not None and str(item.category_id) in self._snap.active_cats:
            cat_name = str(self._snap.active_cats[str(item.category_id)]["name"])

        if item.product_id is not None:
            pid = str(item.product_id)
            vid = str(item.variant_id) if item.variant_id else None
            prod = next((p for p in self._snap.products if str(p["id"]) == pid), None)
            cat_s = str(prod.get("category_id") or "") if prod else ""
            pub_ok = bool(prod) and ("publication_status" not in prod or prod.get("publication_status") == "published")
            cat_ok = bool(prod) and cat_s in self._snap.active_cats and is_category_effectively_active(cat_s, self._snap.active_cats)
            media_ok = bool(prod) and _has_approved_media(self._snap, pid, vid)
            if not prod or not pub_ok or not cat_ok or not media_ok:
                is_avail = False
                unavail_reason = "Saved product is unpublished, archived, or lacks approved media."
                display_name = "Unavailable furniture item"
            else:
                slug = str(prod["slug"])
                cat_name = str(self._snap.active_cats[cat_s]["name"])
                card = self._cards.get(pid)
                img = card.primary_image if card else None
                if vid is not None:
                    vrow = next((v for v in self._snap.variants_by_product.get(pid, ()) if str(v["id"]) == vid), None)
                    var_name = str(vrow["variant_name"]) if vrow else None
                offer, safe_url, verified = _validate_eligible_offer(
                    self._snap,
                    product_id=item.product_id,
                    variant_id=item.variant_id,
                    offer_id=item.retailer_offer_id,
                    currency=sl.currency,
                )
                if offer is not None:
                    pub = offer.public_offer
                    ret_name = pub.retailer.name
                    ret_url = safe_url
                    ret_verified = verified
                    latest_price = _q(pub.current_price) if pub.current_price is not None else None
                    avail_status = pub.availability_status
                    p_fresh = classify_freshness(
                        pub.price_observed_at, max_age_hours=PRICE_FRESHNESS_HOURS, now=self._snap.now
                    )
        else:
            p_fresh = "unknown"

        return ShoppingListItemResponse(
            id=item.id,
            shopping_list_id=item.shopping_list_id,
            product_id=item.product_id if is_avail else None,
            product_slug=slug,
            variant_id=item.variant_id if is_avail else None,
            variant_name=var_name,
            retailer_offer_id=item.retailer_offer_id if is_avail else None,
            retailer_name=ret_name,
            retailer_url=ret_url,
            retailer_url_verified=ret_verified,
            budget_item_id=item.budget_item_id,
            recognized_object_id=item.recognized_object_id,
            source_design_revision_id=item.source_design_revision_id,
            category_id=item.category_id,
            category_name=cat_name,
            item_name=display_name,
            is_available_in_catalogue=is_avail,
            unavailable_reason=unavail_reason,
            image=img,
            quantity=item.quantity,
            purchased_quantity=p_qty,
            remaining_quantity=rem_qty,
            estimated_unit_price=item.estimated_unit_price,
            latest_catalogue_price=latest_price,
            estimated_line_total=est_line,
            estimated_remaining_expenditure=est_rem,
            confirmed_purchase_expenditure=conf_sum,
            has_unknown_purchase_cost=unk_cost,
            price_observed_at=item.price_observed_at,
            price_freshness=p_fresh,
            availability_status=avail_status,
            priority=item.priority,
            purchase_status=p_status,
            notes=item.notes,
            purchase_records=purchase_dtos,
            created_at=item.created_at,
            updated_at=item.updated_at,
        )


class ShoppingListService:
    """Unified facade implementing all 17 authenticated shopping list endpoints."""

    def __init__(
        self,
        *,
        snapshot: _Snapshot,
        product_cards: dict[str, PublicProductCard],
        budget_service: RoomBudgetService,
        wishlist_service: WishlistService | None = None,
    ) -> None:
        self._store = _ShoppingStore()
        self._snap = snapshot
        self._cards = product_cards
        self._budget = budget_service
        self._wishlist = wishlist_service
        self.purchases = ShoppingListPurchaseTrackingService(self._store)
        self.items_svc = ShoppingListItemService(
            store=self._store, purchases=self.purchases, snap=snapshot, cards=product_cards
        )
        self.budget_sync = ShoppingListBudgetIntegrationService(
            store=self._store, purchases=self.purchases, budget_service=budget_service, snap=snapshot
        )

    def register_room(self, room: ShoppingRoomRef) -> None:
        self._store.rooms[(room.project_id, room.room_id)] = room
        self._store.rooms_by_id[room.room_id] = room

    def register_design_revision(self, revision_id: UUID, owner_id: UUID) -> None:
        self._store.design_revisions[revision_id] = owner_id

    def _get_list_owned(self, user_id: UUID, list_id: UUID) -> StoredShoppingList:
        sl = self._store.lists.get(list_id)
        if sl is None or sl.user_id != user_id:
            raise AppError(
                status_code=status.HTTP_404_NOT_FOUND,
                code="SHOPPING_LIST_NOT_FOUND",
                message="Shopping list not found.",
                headers=_headers(),
            )
        return sl

    def _ensure_active(self, sl: StoredShoppingList) -> None:
        if sl.status == "archived":
            raise AppError(
                status_code=status.HTTP_400_BAD_REQUEST,
                code="SHOPPING_LIST_ARCHIVED",
                message="Archived shopping lists are read-only.",
                headers=_headers(),
            )

    def _ensure_version(self, sl: StoredShoppingList, expected_version: int) -> None:
        if sl.version != expected_version:
            raise AppError(
                status_code=status.HTTP_409_CONFLICT,
                code="SHOPPING_LIST_VERSION_CONFLICT",
                message="Shopping list changed concurrently; reload and retry.",
                headers=_headers(),
            )

    def _to_dto(self, sl: StoredShoppingList) -> ShoppingListResponse:
        rm = self._store.rooms_by_id.get(sl.room_id)
        return ShoppingListResponse(
            id=sl.id, user_id=sl.user_id, room_id=sl.room_id,
            room_name=rm.name if rm else "Room",
            design_revision_id=sl.design_revision_id,
            budget_plan_id=sl.budget_plan_id,
            name=sl.name, description=sl.description,
            currency=sl.currency, status=sl.status, version=sl.version,
            created_at=sl.created_at, updated_at=sl.updated_at, archived_at=sl.archived_at,
        )

    async def list_room_shopping_lists(self, *, user_id: UUID, project_id: UUID, room_id: UUID) -> list[ShoppingListResponse]:
        async with self._store.lock:
            rm = self._store.rooms.get((project_id, room_id))
            if rm is None or rm.user_id != user_id:
                raise AppError(status_code=status.HTTP_404_NOT_FOUND, code="ROOM_NOT_FOUND", message="Room not found.", headers=_headers())
            rows = [l for l in self._store.lists.values() if l.user_id == user_id and l.room_id == room_id]
            rows.sort(key=lambda l: -l.updated_at.timestamp())
            return [self._to_dto(r) for r in rows]

    async def create_shopping_list(self, *, user_id: UUID, project_id: UUID, room_id: UUID, payload: CreateShoppingListRequest) -> ShoppingListResponse:
        async with self._store.lock:
            rm = self._store.rooms.get((project_id, room_id))
            if rm is None or rm.user_id != user_id:
                raise AppError(status_code=status.HTTP_404_NOT_FOUND, code="ROOM_NOT_FOUND", message="Room not found.", headers=_headers())
            if payload.design_revision_id is not None and self._store.design_revisions.get(payload.design_revision_id) != user_id:
                raise AppError(status_code=status.HTTP_404_NOT_FOUND, code="DESIGN_REVISION_NOT_FOUND", message="Design revision not found.", headers=_headers())
            eff_currency = payload.currency or rm.currency
            if payload.budget_plan_id is not None:
                bp = self._budget.get_plan(user_id=user_id, budget_id=payload.budget_plan_id)
                if bp.currency != eff_currency:
                    raise AppError(status_code=status.HTTP_400_BAD_REQUEST, code="CURRENCY_MISMATCH", message="Budget plan currency does not match shopping list currency.", headers=_headers())
            now = datetime.now(UTC)
            sl = StoredShoppingList(
                id=uuid4(), user_id=user_id, room_id=room_id,
                design_revision_id=payload.design_revision_id,
                budget_plan_id=payload.budget_plan_id,
                name=payload.name, description=payload.description,
                currency=eff_currency, status="active", version=1,
                created_at=now, updated_at=now, archived_at=None,
            )
            self._store.lists[sl.id] = sl
            return self._to_dto(sl)

    async def get_shopping_list(self, *, user_id: UUID, list_id: UUID) -> ShoppingListResponse:
        async with self._store.lock:
            return self._to_dto(self._get_list_owned(user_id, list_id))

    async def update_shopping_list(self, *, user_id: UUID, list_id: UUID, payload: UpdateShoppingListRequest) -> ShoppingListResponse:
        async with self._store.lock:
            sl = self._get_list_owned(user_id, list_id)
            self._ensure_active(sl)
            self._ensure_version(sl, payload.expected_version)
            if payload.budget_plan_id is not None:
                bp = self._budget.get_plan(user_id=user_id, budget_id=payload.budget_plan_id)
                if bp.currency != sl.currency:
                    raise AppError(status_code=status.HTTP_400_BAD_REQUEST, code="CURRENCY_MISMATCH", message="Budget plan currency mismatch.", headers=_headers())
            upd = StoredShoppingList(
                id=sl.id, user_id=sl.user_id, room_id=sl.room_id,
                design_revision_id=sl.design_revision_id,
                budget_plan_id=payload.budget_plan_id if payload.budget_plan_id is not None else sl.budget_plan_id,
                name=payload.name if payload.name is not None else sl.name,
                description=None if payload.clear_description else (payload.description if payload.description is not None else sl.description),
                currency=sl.currency,
                status=payload.status if payload.status is not None else sl.status,
                version=sl.version + 1,
                created_at=sl.created_at, updated_at=datetime.now(UTC), archived_at=sl.archived_at,
            )
            self._store.lists[list_id] = upd
            return self._to_dto(upd)

    async def archive_shopping_list(self, *, user_id: UUID, list_id: UUID, expected_version: int) -> ShoppingListResponse:
        async with self._store.lock:
            sl = self._get_list_owned(user_id, list_id)
            self._ensure_version(sl, expected_version)
            if sl.status == "archived":
                return self._to_dto(sl)
            now = datetime.now(UTC)
            upd = StoredShoppingList(
                id=sl.id, user_id=sl.user_id, room_id=sl.room_id,
                design_revision_id=sl.design_revision_id, budget_plan_id=sl.budget_plan_id,
                name=sl.name, description=sl.description, currency=sl.currency,
                status="archived", version=sl.version + 1,
                created_at=sl.created_at, updated_at=now, archived_at=now,
            )
            self._store.lists[list_id] = upd
            return self._to_dto(upd)

    async def get_summary(self, *, user_id: UUID, list_id: UUID) -> ShoppingListSummaryResponse:
        async with self._store.lock:
            sl = self._get_list_owned(user_id, list_id)
            resolved = [
                self.items_svc.resolve_item(sl, it)
                for it in self._store.items.values()
                if it.shopping_list_id == list_id
            ]
            rem_budget: Decimal | None = None
            if sl.budget_plan_id is not None:
                rem_budget = self._budget.get_summary(user_id=user_id, budget_id=sl.budget_plan_id).remaining_budget
            return ShoppingListCalculationService.build_summary(
                sl=sl, items=resolved, remaining_room_budget=rem_budget
            )

    async def list_items(
        self,
        *,
        user_id: UUID,
        list_id: UUID,
        category_id: UUID | None = None,
        retailer: str | None = None,
        priority: ShoppingPriority | None = None,
        purchase_status: PurchaseStatus | None = None,
        offset: int = 0,
        limit: int = 50,
    ) -> PaginatedShoppingListItemsResponse:
        async with self._store.lock:
            sl = self._get_list_owned(user_id, list_id)
            resolved = [
                self.items_svc.resolve_item(sl, it)
                for it in self._store.items.values()
                if it.shopping_list_id == list_id
            ]
            if category_id is not None:
                resolved = [r for r in resolved if r.category_id == category_id]
            if retailer and retailer.strip():
                needle = retailer.strip().lower()
                resolved = [r for r in resolved if (r.retailer_name or "manual").lower() == needle]
            if priority is not None:
                resolved = [r for r in resolved if r.priority == priority]
            if purchase_status is not None:
                resolved = [r for r in resolved if r.purchase_status == purchase_status]
            resolved.sort(key=lambda r: (-r.created_at.timestamp(), str(r.id)))
            page = resolved[offset : offset + limit]
            return PaginatedShoppingListItemsResponse(
                shopping_list=self._to_dto(sl),
                total_count=len(resolved),
                offset=offset,
                limit=limit,
                has_more=(offset + len(page)) < len(resolved),
                items=page,
                paid_ai_triggered=False,
            )

    def _add_item_unlocked(self, sl: StoredShoppingList, payload: CreateShoppingListItemRequest) -> tuple[StoredShoppingListItem, StoredShoppingList]:
        if payload.variant_id is not None and payload.product_id is None:
            raise AppError(status_code=status.HTTP_400_BAD_REQUEST, code="VARIANT_REQUIRES_PRODUCT", message="variant_id requires product_id.", headers=_headers())
        if payload.retailer_offer_id is not None and payload.variant_id is None:
            raise AppError(status_code=status.HTTP_400_BAD_REQUEST, code="OFFER_REQUIRES_VARIANT", message="retailer_offer_id requires variant_id.", headers=_headers())

        if payload.product_id is not None and not payload.allow_duplicate:
            dup = any(
                it.shopping_list_id == sl.id
                and it.product_id == payload.product_id
                and it.variant_id == payload.variant_id
                and it.retailer_offer_id == payload.retailer_offer_id
                for it in self._store.items.values()
            )
            if dup:
                raise AppError(
                    status_code=status.HTTP_409_CONFLICT,
                    code="DUPLICATE_SHOPPING_ITEM",
                    message="This product/variant/offer is already on the shopping list.",
                    headers=_headers(),
                )

        est_price = payload.estimated_unit_price
        obs_at: datetime | None = None
        cat_id = payload.category_id
        if payload.product_id is not None:
            prod = next((p for p in self._snap.products if str(p["id"]) == str(payload.product_id)), None)
            if prod is not None and cat_id is None:
                cat_id = UUID(str(prod["category_id"]))
            offer, _url, ok = _validate_eligible_offer(
                self._snap,
                product_id=payload.product_id,
                variant_id=payload.variant_id,
                offer_id=payload.retailer_offer_id,
                currency=sl.currency,
            )
            if offer is not None and ok and offer.public_offer.current_price is not None:
                est_price = _q(offer.public_offer.current_price)
                obs_at = offer.public_offer.price_observed_at

        now = datetime.now(UTC)
        row = StoredShoppingListItem(
            id=uuid4(), shopping_list_id=sl.id,
            product_id=payload.product_id, variant_id=payload.variant_id,
            retailer_offer_id=payload.retailer_offer_id, budget_item_id=payload.budget_item_id,
            recognized_object_id=payload.recognized_object_id,
            source_design_revision_id=payload.source_design_revision_id or sl.design_revision_id,
            category_id=cat_id, item_name=payload.item_name,
            quantity=payload.quantity, estimated_unit_price=est_price,
            price_observed_at=obs_at, priority=payload.priority,
            is_excluded=False, notes=payload.notes, created_at=now, updated_at=now,
        )
        self._store.items[row.id] = row
        upd_sl = StoredShoppingList(
            id=sl.id, user_id=sl.user_id, room_id=sl.room_id,
            design_revision_id=sl.design_revision_id, budget_plan_id=sl.budget_plan_id,
            name=sl.name, description=sl.description, currency=sl.currency,
            status=sl.status, version=sl.version + 1,
            created_at=sl.created_at, updated_at=now, archived_at=sl.archived_at,
        )
        self._store.lists[sl.id] = upd_sl
        return row, upd_sl

    async def add_item(self, *, user_id: UUID, list_id: UUID, payload: CreateShoppingListItemRequest) -> ShoppingListItemResponse:
        async with self._store.lock:
            sl = self._get_list_owned(user_id, list_id)
            self._ensure_active(sl)
            self._ensure_version(sl, payload.expected_version)
            row, upd_sl = self._add_item_unlocked(sl, payload)
            return self.items_svc.resolve_item(upd_sl, row)

    async def update_item(self, *, user_id: UUID, list_id: UUID, item_id: UUID, payload: UpdateShoppingListItemRequest) -> ShoppingListItemResponse:
        async with self._store.lock:
            sl = self._get_list_owned(user_id, list_id)
            self._ensure_active(sl)
            self._ensure_version(sl, payload.expected_version)
            cur = self._store.items.get(item_id)
            if cur is None or cur.shopping_list_id != list_id:
                raise AppError(status_code=status.HTTP_404_NOT_FOUND, code="SHOPPING_LIST_ITEM_NOT_FOUND", message="Item not found.", headers=_headers())
            next_qty = payload.quantity if payload.quantity is not None else cur.quantity
            p_qty = sum(r.quantity for r in self.purchases.list_for_item(item_id))
            if next_qty < p_qty:
                raise AppError(
                    status_code=status.HTTP_409_CONFLICT,
                    code="QUANTITY_BELOW_PURCHASED",
                    message=f"Requested quantity ({next_qty}) cannot be below recorded purchased quantity ({p_qty}).",
                    headers=_headers(),
                )
            now = datetime.now(UTC)
            upd = StoredShoppingListItem(
                id=cur.id, shopping_list_id=cur.shopping_list_id,
                product_id=cur.product_id, variant_id=cur.variant_id,
                retailer_offer_id=cur.retailer_offer_id, budget_item_id=cur.budget_item_id,
                recognized_object_id=cur.recognized_object_id,
                source_design_revision_id=cur.source_design_revision_id,
                category_id=cur.category_id,
                item_name=payload.item_name if payload.item_name is not None else cur.item_name,
                quantity=next_qty,
                estimated_unit_price=_q(payload.estimated_unit_price) if payload.estimated_unit_price is not None else cur.estimated_unit_price,
                price_observed_at=cur.price_observed_at,
                priority=payload.priority if payload.priority is not None else cur.priority,
                is_excluded=payload.excluded if payload.excluded is not None else cur.is_excluded,
                notes=None if payload.clear_notes else (payload.notes if payload.notes is not None else cur.notes),
                created_at=cur.created_at, updated_at=now,
            )
            self._store.items[item_id] = upd
            upd_sl = StoredShoppingList(
                id=sl.id, user_id=sl.user_id, room_id=sl.room_id,
                design_revision_id=sl.design_revision_id, budget_plan_id=sl.budget_plan_id,
                name=sl.name, description=sl.description, currency=sl.currency,
                status=sl.status, version=sl.version + 1,
                created_at=sl.created_at, updated_at=now, archived_at=sl.archived_at,
            )
            self._store.lists[list_id] = upd_sl
            return self.items_svc.resolve_item(upd_sl, upd)

    async def delete_item(self, *, user_id: UUID, list_id: UUID, item_id: UUID, expected_version: int) -> None:
        async with self._store.lock:
            sl = self._get_list_owned(user_id, list_id)
            self._ensure_active(sl)
            self._ensure_version(sl, expected_version)
            cur = self._store.items.get(item_id)
            if cur is None or cur.shopping_list_id != list_id:
                raise AppError(status_code=status.HTTP_404_NOT_FOUND, code="SHOPPING_LIST_ITEM_NOT_FOUND", message="Item not found.", headers=_headers())
            if self.purchases.list_for_item(item_id):
                raise AppError(
                    status_code=status.HTTP_409_CONFLICT,
                    code="ITEM_HAS_PURCHASE_HISTORY",
                    message="Items with recorded purchases cannot be hard-deleted; mark as excluded to preserve purchase history.",
                    headers=_headers(),
                )
            del self._store.items[item_id]
            self._store.lists[list_id] = StoredShoppingList(
                id=sl.id, user_id=sl.user_id, room_id=sl.room_id,
                design_revision_id=sl.design_revision_id, budget_plan_id=sl.budget_plan_id,
                name=sl.name, description=sl.description, currency=sl.currency,
                status=sl.status, version=sl.version + 1,
                created_at=sl.created_at, updated_at=datetime.now(UTC), archived_at=sl.archived_at,
            )

    async def record_purchase(self, *, user_id: UUID, list_id: UUID, item_id: UUID, payload: RecordPurchaseRequest) -> ShoppingListItemResponse:
        async with self._store.lock:
            sl = self._get_list_owned(user_id, list_id)
            self._ensure_active(sl)
            self._ensure_version(sl, payload.expected_version)
            item = self._store.items.get(item_id)
            if item is None or item.shopping_list_id != list_id:
                raise AppError(status_code=status.HTTP_404_NOT_FOUND, code="SHOPPING_LIST_ITEM_NOT_FOUND", message="Item not found.", headers=_headers())
            _rec, upd_sl = self.purchases.record_purchase_unlocked(sl=sl, item=item, payload=payload)
            return self.items_svc.resolve_item(upd_sl, item)

    async def correct_purchase(self, *, user_id: UUID, list_id: UUID, item_id: UUID, purchase_id: UUID, payload: CorrectPurchaseRequest) -> ShoppingListItemResponse:
        async with self._store.lock:
            sl = self._get_list_owned(user_id, list_id)
            self._ensure_active(sl)
            self._ensure_version(sl, payload.expected_version)
            item = self._store.items.get(item_id)
            if item is None or item.shopping_list_id != list_id:
                raise AppError(status_code=status.HTTP_404_NOT_FOUND, code="SHOPPING_LIST_ITEM_NOT_FOUND", message="Item not found.", headers=_headers())
            _rec, upd_sl = self.purchases.correct_purchase_unlocked(sl=sl, item=item, purchase_id=purchase_id, payload=payload)
            return self.items_svc.resolve_item(upd_sl, item)

    async def import_preview(self, *, user_id: UUID, list_id: UUID, payload: ShoppingListImportPreviewRequest) -> ShoppingListImportPreviewResponse:
        async with self._store.lock:
            sl = self._get_list_owned(user_id, list_id)
            rows: list[ShoppingListImportPreviewRow] = []
            if payload.source_kind == "budget_plan" and payload.budget_plan_id is not None:
                _plan, _alloc, b_items, _cats, _rm = self._budget.get_plan_snapshot_for_user(user_id=user_id, budget_id=payload.budget_plan_id)
                for b in b_items:
                    if b.expense_status == "excluded":
                        continue
                    rows.append(
                        ShoppingListImportPreviewRow(
                            source_kind="budget_plan", source_id=b.id,
                            product_id=b.product_id, variant_id=b.variant_id,
                            retailer_offer_id=b.retailer_offer_id, budget_item_id=b.id,
                            item_name=b.item_name, quantity=b.quantity,
                            estimated_unit_price=b.estimated_unit_price, eligible=True,
                        )
                    )
            elif payload.source_kind == "wishlist" and payload.wishlist_id is not None and self._wishlist is not None:
                wl_page = await self._wishlist.list_items(user_id=user_id, wishlist_id=payload.wishlist_id, limit=50)
                for w in wl_page.items:
                    if not w.is_available_in_catalogue:
                        rows.append(
                            ShoppingListImportPreviewRow(
                                source_kind="wishlist", source_id=w.id,
                                item_name=w.product_name, quantity=1,
                                eligible=False, skip_reason="Product is unavailable in the catalogue.",
                            )
                        )
                    else:
                        rows.append(
                            ShoppingListImportPreviewRow(
                                source_kind="wishlist", source_id=w.id,
                                product_id=w.product_id, variant_id=w.variant_id,
                                retailer_offer_id=w.preferred_retailer_offer_id,
                                item_name=w.product_name, quantity=1,
                                estimated_unit_price=w.price_comparison.current_price,
                                eligible=True,
                            )
                        )
            else:
                for cand in payload.items:
                    rows.append(
                        ShoppingListImportPreviewRow(
                            source_kind=cand.source_kind, source_id=cand.source_id,
                            product_id=cand.product_id, variant_id=cand.variant_id,
                            retailer_offer_id=cand.retailer_offer_id,
                            budget_item_id=cand.budget_item_id,
                            item_name=cand.item_name, quantity=cand.quantity, eligible=True,
                        )
                    )
            return ShoppingListImportPreviewResponse(
                shopping_list_id=sl.id, session_version=sl.version, currency=sl.currency,
                rows=rows, paid_ai_triggered=False,
            )

    async def import_confirm(self, *, user_id: UUID, list_id: UUID, payload: ShoppingListImportConfirmRequest) -> ShoppingListImportConfirmResponse:
        async with self._store.lock:
            sl = self._get_list_owned(user_id, list_id)
            self._ensure_active(sl)
            self._ensure_version(sl, payload.expected_version)
            imported_ids: list[UUID] = []
            skipped = 0
            cur_sl = sl
            for cand in payload.items:
                try:
                    row, cur_sl = self._add_item_unlocked(
                        cur_sl,
                        CreateShoppingListItemRequest(
                            expected_version=cur_sl.version,
                            item_name=cand.item_name,
                            quantity=cand.quantity,
                            product_id=cand.product_id,
                            variant_id=cand.variant_id,
                            retailer_offer_id=cand.retailer_offer_id,
                            budget_item_id=cand.budget_item_id,
                        ),
                    )
                    imported_ids.append(row.id)
                except AppError as exc:
                    if exc.code == "DUPLICATE_SHOPPING_ITEM":
                        skipped += 1
                    else:
                        raise
            return ShoppingListImportConfirmResponse(
                shopping_list_id=cur_sl.id, session_version=cur_sl.version,
                imported_count=len(imported_ids), skipped_count=skipped,
                imported_item_ids=imported_ids, paid_ai_triggered=False,
            )

    async def refresh_prices(self, *, user_id: UUID, list_id: UUID, payload: ShoppingPriceRefreshRequest) -> ShoppingPriceRefreshResponse:
        async with self._store.lock:
            sl = self._get_list_owned(user_id, list_id)
            list_items = [it for it in self._store.items.values() if it.shopping_list_id == list_id]
            proposals = ShoppingListPriceRefreshService.build_proposals(snap=self._snap, sl=sl, items=list_items)
            if not payload.apply:
                return ShoppingPriceRefreshResponse(
                    shopping_list_id=sl.id, applied=False, session_version=sl.version,
                    proposals=proposals, paid_ai_triggered=False,
                )
            self._ensure_active(sl)
            if payload.expected_version is None:
                raise AppError(status_code=status.HTTP_400_BAD_REQUEST, code="EXPECTED_VERSION_REQUIRED", message="expected_version required to apply refresh.", headers=_headers())
            self._ensure_version(sl, payload.expected_version)
            selected = set(payload.item_ids)
            prop_map = {p.item_id: p for p in proposals if p.proposed_estimated_unit_price is not None}
            applied_ids: list[UUID] = []
            now = datetime.now(UTC)
            for iid, p in prop_map.items():
                if iid not in selected:
                    continue
                cur = self._store.items[iid]
                self._store.items[iid] = StoredShoppingListItem(
                    id=cur.id, shopping_list_id=cur.shopping_list_id,
                    product_id=cur.product_id, variant_id=cur.variant_id,
                    retailer_offer_id=cur.retailer_offer_id, budget_item_id=cur.budget_item_id,
                    recognized_object_id=cur.recognized_object_id,
                    source_design_revision_id=cur.source_design_revision_id,
                    category_id=cur.category_id, item_name=cur.item_name,
                    quantity=cur.quantity, estimated_unit_price=p.proposed_estimated_unit_price,
                    price_observed_at=now, priority=cur.priority, is_excluded=cur.is_excluded,
                    notes=cur.notes, created_at=cur.created_at, updated_at=now,
                )
                applied_ids.append(iid)
            next_ver = sl.version + (1 if applied_ids else 0)
            if applied_ids:
                self._store.lists[list_id] = StoredShoppingList(
                    id=sl.id, user_id=sl.user_id, room_id=sl.room_id,
                    design_revision_id=sl.design_revision_id, budget_plan_id=sl.budget_plan_id,
                    name=sl.name, description=sl.description, currency=sl.currency,
                    status=sl.status, version=next_ver,
                    created_at=sl.created_at, updated_at=now, archived_at=sl.archived_at,
                )
            return ShoppingListPriceRefreshResponse(
                shopping_list_id=sl.id, applied=True, session_version=next_ver,
                applied_item_ids=applied_ids, proposals=proposals, paid_ai_triggered=False,
            )

    async def budget_sync_preview(self, *, user_id: UUID, list_id: UUID, payload: BudgetSyncPreviewRequest) -> BudgetSyncPreviewResponse:
        async with self._store.lock:
            sl = self._get_list_owned(user_id, list_id)
            list_items = [it for it in self._store.items.values() if it.shopping_list_id == list_id]
            return self.budget_sync.build_preview(user_id=user_id, sl=sl, items=list_items, payload=payload)

    async def budget_sync_confirm(self, *, user_id: UUID, list_id: UUID, payload: BudgetSyncConfirmRequest) -> BudgetSyncConfirmResponse:
        async with self._store.lock:
            sl = self._get_list_owned(user_id, list_id)
            self._ensure_active(sl)
            return self.budget_sync.confirm_sync_unlocked(user_id=user_id, sl=sl, payload=payload)
