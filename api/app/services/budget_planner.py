"""Intelligent Room Budget Planner services (PART 14.7).

All financial calculations use `Decimal` (`ROUND_HALF_UP`, `0.01` quantum) — zero binary
`float` arithmetic, zero mixed-currency aggregation, zero double-counting of purchased
items, zero treatment of unknown prices as zero, and zero paid AI requests.

Service boundaries:
  - `BudgetValidationService`
  - `BudgetCalculationService`
  - `BudgetAllocationService`
  - `BudgetSummaryService`
  - `BudgetPriceRefreshService`
  - `RoomBudgetService`
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import ROUND_HALF_UP, Decimal
from typing import Any
from uuid import UUID, uuid4

from fastapi import status

from app.core.errors import AppError
from app.schemas.attributes_offers import PRICE_FRESHNESS_HOURS, classify_freshness
from app.schemas.budget import (
    APPROACHING_THRESHOLD_PCT,
    MONEY_QUANT,
    NEAR_LIMIT_THRESHOLD_PCT,
    OVER_BUDGET_THRESHOLD_PCT,
    BudgetAllocationInput,
    BudgetAllocationResponse,
    BudgetHealthStatus,
    BudgetItemResponse,
    BudgetPlanResponse,
    BudgetSummaryResponse,
    BudgetWarning,
    CategoryBudgetSummary,
    CreateBudgetItemRequest,
    CreateBudgetPlanRequest,
    PaginatedBudgetItemsResponse,
    PriceRefreshProposal,
    PriceRefreshResponse,
    PriceSource,
    SuggestedAllocationItem,
    SuggestedAllocationResponse,
    UpdateBudgetItemRequest,
    UpdateBudgetPlanRequest,
)
from app.schemas.rooms import SupportedCurrency

ZERO = Decimal("0.00")
HUNDRED = Decimal("100.00")


def _q(val: Decimal) -> Decimal:
    return val.quantize(MONEY_QUANT, rounding=ROUND_HALF_UP)


def _headers() -> dict[str, str]:
    return {"Cache-Control": "private, no-store"}


@dataclass(frozen=True, slots=True)
class RoomContextRecord:
    project_id: UUID
    room_id: UUID
    user_id: UUID
    room_type: str
    preferred_currency: SupportedCurrency


@dataclass(frozen=True, slots=True)
class CatalogueOfferLookup:
    product_id: UUID
    variant_id: UUID
    offer_id: UUID
    category_id: UUID
    item_name: str
    unit_price: Decimal
    currency: str
    observed_at: datetime | None
    is_eligible: bool = True


# Deterministic editable room-type planning templates (percentages sum <= 100 of allocatable pool).
ROOM_ALLOCATION_WEIGHTS: dict[str, dict[str, Decimal]] = {
    "living_room": {
        "sofas": Decimal("40"),
        "tables": Decimal("15"),
        "chairs": Decimal("15"),
        "storage": Decimal("15"),
        "lighting": Decimal("8"),
        "rugs": Decimal("4"),
        "decor": Decimal("3"),
    },
    "bedroom": {
        "beds": Decimal("45"),
        "storage": Decimal("25"),
        "tables": Decimal("10"),
        "lighting": Decimal("10"),
        "rugs": Decimal("6"),
        "decor": Decimal("4"),
    },
    "dining_room": {
        "tables": Decimal("45"),
        "chairs": Decimal("30"),
        "storage": Decimal("12"),
        "lighting": Decimal("8"),
        "decor": Decimal("5"),
    },
    "home_office": {
        "tables": Decimal("35"),
        "chairs": Decimal("30"),
        "storage": Decimal("20"),
        "lighting": Decimal("10"),
        "decor": Decimal("5"),
    },
}


class BudgetValidationService:
    """Enforces currency consistency, allocation caps, relationship integrity, and active state."""

    @staticmethod
    def ensure_active(plan: BudgetPlanResponse) -> None:
        if plan.status != "active":
            raise AppError(
                status_code=status.HTTP_400_BAD_REQUEST,
                code="BUDGET_PLAN_ARCHIVED",
                message="Archived budget plans are read-only.",
                headers=_headers(),
            )

    @staticmethod
    def ensure_version(plan: BudgetPlanResponse, expected_version: int) -> None:
        if plan.version != expected_version:
            raise AppError(
                status_code=status.HTTP_409_CONFLICT,
                code="BUDGET_VERSION_CONFLICT",
                message="Budget plan changed concurrently; reload and retry.",
                headers=_headers(),
            )

    @staticmethod
    def ensure_contingency_within_total(total_budget: Decimal, contingency_amount: Decimal) -> None:
        if contingency_amount > total_budget:
            raise AppError(
                status_code=status.HTTP_400_BAD_REQUEST,
                code="CONTINGENCY_EXCEEDS_TOTAL",
                message="Contingency reserve cannot exceed the total room budget.",
                headers=_headers(),
            )

    @staticmethod
    def ensure_allocations_within_total(
        *,
        total_budget: Decimal,
        contingency_amount: Decimal,
        allocations: list[BudgetAllocationInput],
    ) -> None:
        seen: set[UUID] = set()
        allocated_sum = ZERO
        for row in allocations:
            if row.category_id in seen:
                raise AppError(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    code="DUPLICATE_CATEGORY_ALLOCATION",
                    message="Each category may appear at most once per budget plan allocation set.",
                    headers=_headers(),
                )
            seen.add(row.category_id)
            allocated_sum += _q(row.allocated_amount)
        if allocated_sum + contingency_amount > total_budget:
            raise AppError(
                status_code=status.HTTP_400_BAD_REQUEST,
                code="ALLOCATION_EXCEEDS_BUDGET",
                message="Category allocations plus contingency reserve cannot exceed the total budget.",
                headers=_headers(),
            )

    @staticmethod
    def validate_offer_matches_plan(
        *,
        plan: BudgetPlanResponse,
        req: CreateBudgetItemRequest,
        offer: CatalogueOfferLookup | None,
    ) -> None:
        if req.variant_id is not None and req.product_id is None:
            raise AppError(
                status_code=status.HTTP_400_BAD_REQUEST,
                code="VARIANT_REQUIRES_PRODUCT",
                message="variant_id requires product_id.",
                headers=_headers(),
            )
        if req.retailer_offer_id is not None and req.variant_id is None:
            raise AppError(
                status_code=status.HTTP_400_BAD_REQUEST,
                code="OFFER_REQUIRES_VARIANT",
                message="retailer_offer_id requires variant_id.",
                headers=_headers(),
            )
        if req.retailer_offer_id is None:
            return
        if offer is None or not offer.is_eligible:
            raise AppError(
                status_code=status.HTTP_400_BAD_REQUEST,
                code="INELIGIBLE_RETAILER_OFFER",
                message="Retailer offer is missing, inactive, or ineligible.",
                headers=_headers(),
            )
        if offer.product_id != req.product_id or offer.variant_id != req.variant_id:
            raise AppError(
                status_code=status.HTTP_400_BAD_REQUEST,
                code="OFFER_RELATIONSHIP_MISMATCH",
                message="Retailer offer does not belong to the specified product and variant.",
                headers=_headers(),
            )
        if offer.currency != plan.currency:
            raise AppError(
                status_code=status.HTTP_400_BAD_REQUEST,
                code="CURRENCY_MISMATCH",
                message=(
                    f"Offer currency '{offer.currency}' does not match budget currency "
                    f"'{plan.currency}'. Mixed currencies cannot be aggregated without FX conversion."
                ),
                headers=_headers(),
            )


class BudgetCalculationService:
    """Authoritative Decimal-only budget math engine."""

    @staticmethod
    def _classify_health(
        *,
        total: Decimal,
        projected: Decimal,
        is_complete: bool,
        approaching_pct: Decimal = APPROACHING_THRESHOLD_PCT,
        near_pct: Decimal = NEAR_LIMIT_THRESHOLD_PCT,
        over_pct: Decimal = OVER_BUDGET_THRESHOLD_PCT,
    ) -> tuple[Decimal | None, BudgetHealthStatus]:
        if total == ZERO:
            return None, "zero_budget"
        if not is_complete:
            util = _q((projected / total) * HUNDRED)
            return util, "incomplete_pricing"
        util = _q((projected / total) * HUNDRED)
        if util > over_pct:
            return util, "over_budget"
        if util >= near_pct:
            return util, "near_limit"
        if util >= approaching_pct:
            return util, "approaching_budget"
        return util, "within_budget"

    @staticmethod
    def compute_line_totals(
        *,
        quantity: int,
        estimated_unit_price: Decimal | None,
        actual_unit_price: Decimal | None,
    ) -> tuple[Decimal | None, Decimal | None]:
        qty = Decimal(quantity)
        est_total = _q(qty * estimated_unit_price) if estimated_unit_price is not None else None
        act_total = _q(qty * actual_unit_price) if actual_unit_price is not None else None
        return est_total, act_total

    @staticmethod
    def summarize_items(
        *,
        plan: BudgetPlanResponse,
        allocations: list[BudgetAllocationResponse],
        items: list[BudgetItemResponse],
        category_names: dict[UUID, str],
        approaching_pct: Decimal = APPROACHING_THRESHOLD_PCT,
        near_pct: Decimal = NEAR_LIMIT_THRESHOLD_PCT,
        over_pct: Decimal = OVER_BUDGET_THRESHOLD_PCT,
    ) -> BudgetSummaryResponse:
        total_allocated = _q(sum((a.allocated_amount for a in allocations), ZERO))
        unallocated = _q(plan.total_budget - plan.contingency_amount - total_allocated)

        est_item_sub = ZERO
        confirmed_sub = ZERO
        remaining_planned = ZERO
        potential_savings = ZERO
        unpriced_count = 0
        excluded_count = 0
        stale_count = 0
        is_complete = True

        alloc_by_cat: dict[UUID, Decimal] = {a.category_id: a.allocated_amount for a in allocations}
        cat_buckets: dict[UUID, dict[str, Any]] = {}
        for cid, amt in alloc_by_cat.items():
            cat_buckets[cid] = {
                "name": category_names.get(cid, "Category"),
                "allocated": amt,
                "est": ZERO,
                "confirmed": ZERO,
                "planned": ZERO,
                "unpriced": 0,
                "count": 0,
            }

        warnings: list[BudgetWarning] = []
        for item in items:
            if item.outdated_design_association:
                warnings.append(
                    BudgetWarning(
                        code="OUTDATED_DESIGN_ASSOCIATION",
                        severity="info",
                        category_id=item.category_id,
                        item_id=item.id,
                        message=(
                            f"Item '{item.item_name}' references an earlier design revision "
                            "(preserved safely; review association if needed)."
                        ),
                    )
                )
            if item.expense_status == "excluded":
                excluded_count += 1
                # Preserve already-recorded confirmed spend even if unpurchased remainder is excluded.
                if item.confirmed_actual_total is not None and item.confirmed_actual_total > ZERO:
                    confirmed_sub += _q(item.confirmed_actual_total)
                continue

            if item.price_freshness == "stale":
                stale_count += 1
                warnings.append(
                    BudgetWarning(
                        code="STALE_PRICE",
                        severity="warning",
                        category_id=item.category_id,
                        item_id=item.id,
                        message=f"Saved price for '{item.item_name}' is stale (> {PRICE_FRESHNESS_HOURS}h old).",
                    )
                )

            bucket = cat_buckets.setdefault(
                item.category_id,
                {
                    "name": item.category_name or category_names.get(item.category_id, "Category"),
                    "allocated": alloc_by_cat.get(item.category_id, ZERO),
                    "est": ZERO,
                    "confirmed": ZERO,
                    "planned": ZERO,
                    "unpriced": 0,
                    "count": 0,
                },
            )
            bucket["count"] += 1

            est_line, act_line = BudgetCalculationService.compute_line_totals(
                quantity=item.quantity,
                estimated_unit_price=item.estimated_unit_price,
                actual_unit_price=item.actual_unit_price,
            )
            if est_line is not None:
                est_item_sub += est_line
                bucket["est"] += est_line

            if item.expense_status == "purchased":
                eff_confirmed = (
                    _q(item.confirmed_actual_total)
                    if item.confirmed_actual_total is not None
                    else act_line
                )
                if eff_confirmed is None:
                    unpriced_count += 1
                    is_complete = False
                    bucket["unpriced"] += 1
                else:
                    # Purchased items contribute ONCE to confirmed_purchase_subtotal (never double-counted).
                    confirmed_sub += eff_confirmed
                    bucket["confirmed"] += eff_confirmed
                    if est_line is not None and est_line > eff_confirmed:
                        potential_savings += est_line - eff_confirmed
            elif item.expense_status == "partially_purchased":
                p_qty = min(item.quantity, max(0, item.purchased_quantity))
                rem_qty = item.quantity - p_qty
                eff_confirmed = (
                    _q(item.confirmed_actual_total)
                    if item.confirmed_actual_total is not None
                    else (
                        _q(Decimal(p_qty) * item.actual_unit_price)
                        if item.actual_unit_price is not None and p_qty > 0
                        else None
                    )
                )
                if p_qty > 0:
                    if eff_confirmed is None:
                        unpriced_count += 1
                        is_complete = False
                        bucket["unpriced"] += 1
                    else:
                        confirmed_sub += eff_confirmed
                        bucket["confirmed"] += eff_confirmed
                if rem_qty > 0:
                    if item.estimated_unit_price is None:
                        unpriced_count += 1
                        is_complete = False
                        bucket["unpriced"] += 1
                    else:
                        rem_est = _q(Decimal(rem_qty) * item.estimated_unit_price)
                        remaining_planned += rem_est
                        bucket["planned"] += rem_est
            else:  # planned
                if est_line is None:
                    unpriced_count += 1
                    is_complete = False
                    bucket["unpriced"] += 1
                else:
                    remaining_planned += est_line
                    bucket["planned"] += est_line

        projected = _q(confirmed_sub + remaining_planned)
        remaining = _q(plan.total_budget - projected)
        remaining_after_cont = _q(plan.total_budget - plan.contingency_amount - projected)
        over_amt = _q(max(ZERO, projected - plan.total_budget))

        util_pct, health = BudgetCalculationService._classify_health(
            total=plan.total_budget,
            projected=projected,
            is_complete=is_complete,
            approaching_pct=approaching_pct,
            near_pct=near_pct,
            over_pct=over_pct,
        )

        cat_summaries: list[CategoryBudgetSummary] = []
        for cid, b in sorted(cat_buckets.items(), key=lambda kv: kv[1]["name"]):
            cat_proj = _q(b["confirmed"] + b["planned"])
            cat_alloc = _q(b["allocated"])
            cat_rem = _q(cat_alloc - cat_proj)
            cat_util, cat_health = BudgetCalculationService._classify_health(
                total=cat_alloc,
                projected=cat_proj,
                is_complete=(b["unpriced"] == 0),
                approaching_pct=approaching_pct,
                near_pct=near_pct,
                over_pct=over_pct,
            )
            cat_summaries.append(
                CategoryBudgetSummary(
                    category_id=cid,
                    category_name=b["name"],
                    allocated_amount=cat_alloc,
                    estimated_subtotal=_q(b["est"]),
                    confirmed_purchase_subtotal=_q(b["confirmed"]),
                    remaining_planned_subtotal=_q(b["planned"]),
                    projected_expenditure=cat_proj,
                    remaining_allocation=cat_rem,
                    utilization_percentage=cat_util,
                    status_indicator=cat_health,
                    unpriced_item_count=b["unpriced"],
                    item_count=b["count"],
                )
            )
            if cat_alloc > ZERO and cat_proj > cat_alloc:
                warnings.append(
                    BudgetWarning(
                        code="CATEGORY_OVER_ALLOCATION",
                        severity="warning",
                        category_id=cid,
                        message=(
                            f"Category '{b['name']}' projected spend ({plan.currency} {cat_proj}) "
                            f"exceeds allocation ({plan.currency} {cat_alloc})."
                        ),
                    )
                )

        if plan.total_budget == ZERO:
            warnings.append(
                BudgetWarning(
                    code="ZERO_BUDGET",
                    severity="info",
                    message="Total budget is 0.00; utilization percentage is not defined.",
                )
            )
        if unpriced_count > 0:
            warnings.append(
                BudgetWarning(
                    code="MISSING_PRICES",
                    severity="warning",
                    message=(
                        f"{unpriced_count} active item(s) lack a confirmed/estimated price; "
                        "projected total reflects the known subtotal only and is incomplete."
                    ),
                )
            )
        if over_amt > ZERO:
            warnings.append(
                BudgetWarning(
                    code="OVER_BUDGET",
                    severity="error",
                    message=(
                        f"Projected expenditure exceeds total budget by {plan.currency} {over_amt}."
                    ),
                )
            )
        if unallocated > ZERO:
            warnings.append(
                BudgetWarning(
                    code="UNALLOCATED_BUDGET",
                    severity="info",
                    message=f"{plan.currency} {unallocated} remains unallocated across categories.",
                )
            )
        if potential_savings > ZERO:
            warnings.append(
                BudgetWarning(
                    code="POTENTIAL_SAVINGS",
                    severity="info",
                    message=(
                        f"Confirmed purchases are {plan.currency} {_q(potential_savings)} below saved estimates."
                    ),
                )
            )

        return BudgetSummaryResponse(
            budget_plan_id=plan.id,
            version=plan.version,
            currency=plan.currency,
            total_budget=plan.total_budget,
            contingency_amount=plan.contingency_amount,
            total_allocated=total_allocated,
            unallocated_budget=unallocated,
            estimated_item_subtotal=_q(est_item_sub),
            confirmed_purchase_subtotal=_q(confirmed_sub),
            remaining_planned_expenditure=_q(remaining_planned),
            projected_total_expenditure=projected,
            remaining_budget=remaining,
            remaining_spendable_after_contingency=remaining_after_cont,
            over_budget_amount=over_amt,
            potential_savings=_q(potential_savings),
            budget_utilization_percentage=util_pct,
            status_indicator=health,
            is_projection_complete=is_complete,
            unpriced_item_count=unpriced_count,
            excluded_item_count=excluded_count,
            stale_price_count=stale_count,
            categories=cat_summaries,
            warnings=warnings,
        )


class BudgetAllocationService:
    """Deterministic editable room-type allocation suggestions (zero paid AI)."""

    @staticmethod
    def suggest_allocations(
        *,
        room_type: str,
        currency: SupportedCurrency,
        total_budget: Decimal,
        contingency_amount: Decimal,
        categories: list[tuple[UUID, str, str]],  # (category_id, slug, name)
    ) -> SuggestedAllocationResponse:
        pool = max(ZERO, _q(total_budget - contingency_amount))
        weights = ROOM_ALLOCATION_WEIGHTS.get(room_type, ROOM_ALLOCATION_WEIGHTS["living_room"])
        matched: list[tuple[UUID, str, Decimal]] = []
        for cid, slug, name in categories:
            key = slug.lower()
            w = next((val for prefix, val in weights.items() if prefix in key), Decimal("0"))
            if w > Decimal("0"):
                matched.append((cid, name, w))
        if not matched and categories:
            even = (Decimal("100") / Decimal(len(categories))).quantize(MONEY_QUANT, rounding=ROUND_HALF_UP)
            matched = [(cid, name, even) for cid, _slug, name in categories]
        total_w = sum((w for _, _, w in matched), Decimal("0"))
        items: list[SuggestedAllocationItem] = []
        running = ZERO
        for idx, (cid, name, w) in enumerate(matched):
            pct = _q((w / total_w) * HUNDRED) if total_w > 0 else ZERO
            if idx == len(matched) - 1:
                amt = max(ZERO, _q(pool - running))
            else:
                amt = _q((pool * pct) / HUNDRED)
                running += amt
            items.append(
                SuggestedAllocationItem(
                    category_id=cid,
                    category_name=name,
                    suggested_percentage=pct,
                    suggested_amount=amt,
                )
            )
        return SuggestedAllocationResponse(
            currency=currency,
            total_budget=_q(total_budget),
            contingency_amount=_q(contingency_amount),
            items=items,
        )


class BudgetSummaryService:
    """Thin facade computing authoritative summaries for APIs & UI."""

    @staticmethod
    def build_summary(**kwargs: Any) -> BudgetSummaryResponse:
        return BudgetCalculationService.summarize_items(**kwargs)


class BudgetPriceRefreshService:
    """Two-step catalogue offer price refresh (preview first; explicit confirmed apply)."""

    @staticmethod
    def build_proposals(
        *,
        plan: BudgetPlanResponse,
        items: list[BudgetItemResponse],
        offers_by_id: dict[UUID, CatalogueOfferLookup],
        now: datetime | None = None,
    ) -> list[PriceRefreshProposal]:
        ref_now = now or datetime.now(UTC)
        proposals: list[PriceRefreshProposal] = []
        for item in items:
            if item.retailer_offer_id is None or item.expense_status == "excluded":
                continue
            offer = offers_by_id.get(item.retailer_offer_id)
            if offer is None or not offer.is_eligible:
                proposals.append(
                    PriceRefreshProposal(
                        item_id=item.id,
                        item_name=item.item_name,
                        current_estimated_unit_price=item.estimated_unit_price,
                        proposed_estimated_unit_price=None,
                        price_changed=False,
                        currency=plan.currency,
                        offer_freshness="unknown",
                        unavailable_reason="Linked retailer offer is no longer active or eligible.",
                    )
                )
                continue
            if offer.currency != plan.currency:
                proposals.append(
                    PriceRefreshProposal(
                        item_id=item.id,
                        item_name=item.item_name,
                        current_estimated_unit_price=item.estimated_unit_price,
                        proposed_estimated_unit_price=None,
                        price_changed=False,
                        currency=plan.currency,
                        offer_freshness=classify_freshness(
                            offer.observed_at, max_age_hours=PRICE_FRESHNESS_HOURS, now=ref_now
                        ),
                        unavailable_reason=f"Offer currency '{offer.currency}' differs from plan currency '{plan.currency}'.",
                    )
                )
                continue
            proposed = _q(offer.unit_price)
            changed = item.estimated_unit_price != proposed
            proposals.append(
                PriceRefreshProposal(
                    item_id=item.id,
                    item_name=item.item_name,
                    current_estimated_unit_price=item.estimated_unit_price,
                    proposed_estimated_unit_price=proposed,
                    price_changed=changed,
                    currency=plan.currency,
                    offer_freshness=classify_freshness(
                        offer.observed_at, max_age_hours=PRICE_FRESHNESS_HOURS, now=ref_now
                    ),
                    proposed_observed_at=offer.observed_at,
                )
            )
        return proposals


class RoomBudgetService:
    """In-memory transactional budget service (mirrors SQL OCC, RLS & FK constraints)."""

    def __init__(self) -> None:
        self._rooms: dict[tuple[UUID, UUID], RoomContextRecord] = {}
        self._categories: dict[UUID, str] = {}
        self._offers: dict[UUID, CatalogueOfferLookup] = {}
        self._plans: dict[UUID, BudgetPlanResponse] = {}
        self._allocations: dict[UUID, list[BudgetAllocationResponse]] = {}
        self._items: dict[UUID, list[BudgetItemResponse]] = {}

    def register_room(self, ctx: RoomContextRecord) -> None:
        self._rooms[(ctx.project_id, ctx.room_id)] = ctx

    def register_category(self, category_id: UUID, name: str) -> None:
        self._categories[category_id] = name

    def register_offer(self, offer: CatalogueOfferLookup) -> None:
        self._offers[offer.offer_id] = offer

    def _get_room_for_user(self, *, user_id: UUID, project_id: UUID, room_id: UUID) -> RoomContextRecord:
        room = self._rooms.get((project_id, room_id))
        if room is None or room.user_id != user_id:
            raise AppError(
                status_code=status.HTTP_404_NOT_FOUND,
                code="ROOM_NOT_FOUND",
                message="Room not found.",
                headers=_headers(),
            )
        return room

    def _get_plan_for_user(self, *, user_id: UUID, budget_id: UUID) -> BudgetPlanResponse:
        plan = self._plans.get(budget_id)
        if plan is None or plan.user_id != user_id:
            raise AppError(
                status_code=status.HTTP_404_NOT_FOUND,
                code="BUDGET_PLAN_NOT_FOUND",
                message="Budget plan not found.",
                headers=_headers(),
            )
        return plan

    def _enrich_item(self, item: BudgetItemResponse, plan: BudgetPlanResponse) -> BudgetItemResponse:
        est_t, act_t = BudgetCalculationService.compute_line_totals(
            quantity=item.quantity,
            estimated_unit_price=item.estimated_unit_price,
            actual_unit_price=item.actual_unit_price,
        )
        freshness = (
            classify_freshness(item.price_observed_at, max_age_hours=PRICE_FRESHNESS_HOURS)
            if item.price_source == "catalogue_offer"
            else "unknown"
        )
        outdated = bool(
            item.source_design_revision_id is not None
            and plan.design_revision_id is not None
            and item.source_design_revision_id != plan.design_revision_id
        )
        return item.model_copy(
            update={
                "estimated_line_total": est_t,
                "actual_line_total": act_t,
                "price_freshness": freshness,
                "outdated_design_association": outdated,
            }
        )

    def create_plan(
        self,
        *,
        user_id: UUID,
        project_id: UUID,
        room_id: UUID,
        payload: CreateBudgetPlanRequest,
    ) -> BudgetPlanResponse:
        room = self._get_room_for_user(user_id=user_id, project_id=project_id, room_id=room_id)
        BudgetValidationService.ensure_contingency_within_total(
            payload.total_budget, payload.contingency_amount
        )
        now = datetime.now(UTC)
        plan = BudgetPlanResponse(
            id=uuid4(),
            user_id=user_id,
            project_id=project_id,
            room_id=room_id,
            design_revision_id=payload.design_revision_id,
            name=payload.name,
            total_budget=payload.total_budget,
            currency=payload.currency or room.preferred_currency,
            contingency_amount=payload.contingency_amount,
            status="active",
            version=1,
            created_at=now,
            updated_at=now,
        )
        self._plans[plan.id] = plan
        self._allocations[plan.id] = []
        self._items[plan.id] = []
        return plan

    def list_room_plans(
        self, *, user_id: UUID, project_id: UUID, room_id: UUID
    ) -> list[BudgetPlanResponse]:
        self._get_room_for_user(user_id=user_id, project_id=project_id, room_id=room_id)
        return sorted(
            (p for p in self._plans.values() if p.project_id == project_id and p.room_id == room_id and p.user_id == user_id),
            key=lambda p: p.updated_at,
            reverse=True,
        )

    def get_plan(self, *, user_id: UUID, budget_id: UUID) -> BudgetPlanResponse:
        return self._get_plan_for_user(user_id=user_id, budget_id=budget_id)

    def update_plan(
        self, *, user_id: UUID, budget_id: UUID, payload: UpdateBudgetPlanRequest
    ) -> BudgetPlanResponse:
        plan = self._get_plan_for_user(user_id=user_id, budget_id=budget_id)
        BudgetValidationService.ensure_active(plan)
        BudgetValidationService.ensure_version(plan, payload.expected_version)
        new_total = payload.total_budget if payload.total_budget is not None else plan.total_budget
        new_cont = (
            payload.contingency_amount
            if payload.contingency_amount is not None
            else plan.contingency_amount
        )
        BudgetValidationService.ensure_contingency_within_total(new_total, new_cont)
        allocated_sum = sum((a.allocated_amount for a in self._allocations.get(budget_id, [])), ZERO)
        if allocated_sum + new_cont > new_total:
            raise AppError(
                status_code=status.HTTP_400_BAD_REQUEST,
                code="ALLOCATION_EXCEEDS_BUDGET",
                message="Existing category allocations plus contingency exceed the reduced total budget.",
                headers=_headers(),
            )
        updated = plan.model_copy(
            update={
                "name": payload.name if payload.name is not None else plan.name,
                "total_budget": new_total,
                "contingency_amount": new_cont,
                "design_revision_id": (
                    payload.design_revision_id
                    if payload.design_revision_id is not None
                    else plan.design_revision_id
                ),
                "version": plan.version + 1,
                "updated_at": datetime.now(UTC),
            }
        )
        self._plans[budget_id] = updated
        return updated

    def archive_plan(self, *, user_id: UUID, budget_id: UUID, expected_version: int) -> BudgetPlanResponse:
        plan = self._get_plan_for_user(user_id=user_id, budget_id=budget_id)
        BudgetValidationService.ensure_version(plan, expected_version)
        if plan.status == "archived":
            return plan
        archived = plan.model_copy(
            update={"status": "archived", "version": plan.version + 1, "updated_at": datetime.now(UTC)}
        )
        self._plans[budget_id] = archived
        return archived

    def get_allocations(self, *, user_id: UUID, budget_id: UUID) -> list[BudgetAllocationResponse]:
        self._get_plan_for_user(user_id=user_id, budget_id=budget_id)
        return list(self._allocations.get(budget_id, []))

    def replace_allocations(
        self,
        *,
        user_id: UUID,
        budget_id: UUID,
        expected_version: int,
        allocations: list[BudgetAllocationInput],
    ) -> list[BudgetAllocationResponse]:
        plan = self._get_plan_for_user(user_id=user_id, budget_id=budget_id)
        BudgetValidationService.ensure_active(plan)
        BudgetValidationService.ensure_version(plan, expected_version)
        BudgetValidationService.ensure_allocations_within_total(
            total_budget=plan.total_budget,
            contingency_amount=plan.contingency_amount,
            allocations=allocations,
        )
        now = datetime.now(UTC)
        new_rows: list[BudgetAllocationResponse] = []
        for row in allocations:
            cname = self._categories.get(row.category_id)
            if cname is None:
                raise AppError(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    code="UNKNOWN_CATEGORY",
                    message="Category does not exist in the furniture catalogue.",
                    headers=_headers(),
                )
            new_rows.append(
                BudgetAllocationResponse(
                    id=uuid4(),
                    budget_plan_id=budget_id,
                    category_id=row.category_id,
                    category_name=cname,
                    allocated_amount=row.allocated_amount,
                    created_at=now,
                    updated_at=now,
                )
            )
        self._allocations[budget_id] = new_rows
        self._plans[budget_id] = plan.model_copy(update={"version": plan.version + 1, "updated_at": now})
        return new_rows

    def list_items(
        self, *, user_id: UUID, budget_id: UUID, offset: int = 0, limit: int = 50
    ) -> PaginatedBudgetItemsResponse:
        plan = self._get_plan_for_user(user_id=user_id, budget_id=budget_id)
        if offset < 0 or not (1 <= limit <= 50):
            raise AppError(
                status_code=status.HTTP_400_BAD_REQUEST,
                code="INVALID_PAGINATION",
                message="Pagination requires offset >= 0 and 1 <= limit <= 50.",
                headers=_headers(),
            )
        enriched = [self._enrich_item(i, plan) for i in self._items.get(budget_id, [])]
        page = enriched[offset : offset + limit]
        return PaginatedBudgetItemsResponse(
            budget_plan_id=plan.id,
            session_version=plan.version,
            total_count=len(enriched),
            offset=offset,
            limit=limit,
            has_more=(offset + len(page)) < len(enriched),
            items=page,
        )

    def add_item(
        self, *, user_id: UUID, budget_id: UUID, payload: CreateBudgetItemRequest
    ) -> BudgetItemResponse:
        plan = self._get_plan_for_user(user_id=user_id, budget_id=budget_id)
        BudgetValidationService.ensure_active(plan)
        BudgetValidationService.ensure_version(plan, payload.expected_version)
        cname = self._categories.get(payload.category_id)
        if cname is None:
            raise AppError(
                status_code=status.HTTP_400_BAD_REQUEST,
                code="UNKNOWN_CATEGORY",
                message="Category does not exist in the furniture catalogue.",
                headers=_headers(),
            )
        offer = self._offers.get(payload.retailer_offer_id) if payload.retailer_offer_id else None
        BudgetValidationService.validate_offer_matches_plan(plan=plan, req=payload, offer=offer)

        # Prevent accidental duplicate catalogue-linked entries unless explicitly allowed.
        if payload.retailer_offer_id is not None and not payload.allow_duplicate_catalogue_item:
            if any(i.retailer_offer_id == payload.retailer_offer_id for i in self._items.get(budget_id, [])):
                raise AppError(
                    status_code=status.HTTP_409_CONFLICT,
                    code="DUPLICATE_CATALOGUE_ITEM",
                    message=(
                        "This retailer offer is already in the budget plan. "
                        "Increase quantity or set allow_duplicate_catalogue_item=true."
                    ),
                    headers=_headers(),
                )

        # Authoritative server-side offer price resolution (never trust client catalogue prices).
        now = datetime.now(UTC)
        est_price = payload.estimated_unit_price
        observed_at: datetime | None = None
        price_source: PriceSource = "unknown"
        if offer is not None:
            est_price = _q(offer.unit_price)
            observed_at = offer.observed_at
            price_source = "catalogue_offer"
        elif payload.actual_unit_price is not None and est_price is None:
            price_source = "user_actual"
        elif est_price is not None:
            price_source = "user_estimate"

        item = BudgetItemResponse(
            id=uuid4(),
            budget_plan_id=budget_id,
            category_id=payload.category_id,
            category_name=cname,
            product_id=payload.product_id,
            variant_id=payload.variant_id,
            retailer_offer_id=payload.retailer_offer_id,
            recognized_object_id=payload.recognized_object_id,
            source_design_revision_id=payload.source_design_revision_id or plan.design_revision_id,
            item_name=payload.item_name,
            quantity=payload.quantity,
            estimated_unit_price=est_price,
            actual_unit_price=payload.actual_unit_price,
            price_observed_at=observed_at,
            price_source=price_source,
            expense_status=payload.expense_status,
            created_at=now,
            updated_at=now,
        )
        enriched = self._enrich_item(item, plan)
        self._items.setdefault(budget_id, []).append(enriched)
        self._plans[budget_id] = plan.model_copy(update={"version": plan.version + 1, "updated_at": now})
        return enriched

    def update_item(
        self,
        *,
        user_id: UUID,
        budget_id: UUID,
        item_id: UUID,
        payload: UpdateBudgetItemRequest,
    ) -> BudgetItemResponse:
        plan = self._get_plan_for_user(user_id=user_id, budget_id=budget_id)
        BudgetValidationService.ensure_active(plan)
        BudgetValidationService.ensure_version(plan, payload.expected_version)
        items = self._items.get(budget_id, [])
        idx = next((i for i, row in enumerate(items) if row.id == item_id), None)
        if idx is None:
            raise AppError(
                status_code=status.HTTP_404_NOT_FOUND,
                code="BUDGET_ITEM_NOT_FOUND",
                message="Budget item not found in this plan.",
                headers=_headers(),
            )
        cur = items[idx]
        new_cat_id = payload.category_id if payload.category_id is not None else cur.category_id
        new_cat_name = self._categories.get(new_cat_id)
        if new_cat_name is None:
            raise AppError(
                status_code=status.HTTP_400_BAD_REQUEST,
                code="UNKNOWN_CATEGORY",
                message="Category does not exist in the furniture catalogue.",
                headers=_headers(),
            )
        new_est = (
            None
            if payload.clear_estimated_price
            else (payload.estimated_unit_price if payload.estimated_unit_price is not None else cur.estimated_unit_price)
        )
        new_act = (
            None
            if payload.clear_actual_price
            else (payload.actual_unit_price if payload.actual_unit_price is not None else cur.actual_unit_price)
        )
        new_source = cur.price_source
        if payload.clear_estimated_price or payload.estimated_unit_price is not None:
            new_source = "user_estimate" if new_est is not None else ("user_actual" if new_act is not None else "unknown")

        now = datetime.now(UTC)
        updated = self._enrich_item(
            cur.model_copy(
                update={
                    "item_name": payload.item_name if payload.item_name is not None else cur.item_name,
                    "category_id": new_cat_id,
                    "category_name": new_cat_name,
                    "quantity": payload.quantity if payload.quantity is not None else cur.quantity,
                    "estimated_unit_price": new_est,
                    "actual_unit_price": new_act,
                    "price_source": new_source,
                    "expense_status": payload.expense_status if payload.expense_status is not None else cur.expense_status,
                    "is_locked": payload.is_locked if payload.is_locked is not None else cur.is_locked,
                    "updated_at": now,
                }
            ),
            plan,
        )
        items[idx] = updated
        self._plans[budget_id] = plan.model_copy(update={"version": plan.version + 1, "updated_at": now})
        return updated

    def delete_item(
        self, *, user_id: UUID, budget_id: UUID, item_id: UUID, expected_version: int
    ) -> None:
        plan = self._get_plan_for_user(user_id=user_id, budget_id=budget_id)
        BudgetValidationService.ensure_active(plan)
        BudgetValidationService.ensure_version(plan, expected_version)
        items = self._items.get(budget_id, [])
        before = len(items)
        self._items[budget_id] = [i for i in items if i.id != item_id]
        if len(self._items[budget_id]) == before:
            raise AppError(
                status_code=status.HTTP_404_NOT_FOUND,
                code="BUDGET_ITEM_NOT_FOUND",
                message="Budget item not found in this plan.",
                headers=_headers(),
            )
        self._plans[budget_id] = plan.model_copy(
            update={"version": plan.version + 1, "updated_at": datetime.now(UTC)}
        )

    def get_summary(self, *, user_id: UUID, budget_id: UUID) -> BudgetSummaryResponse:
        plan = self._get_plan_for_user(user_id=user_id, budget_id=budget_id)
        items = [self._enrich_item(i, plan) for i in self._items.get(budget_id, [])]
        return BudgetSummaryService.build_summary(
            plan=plan,
            allocations=self._allocations.get(budget_id, []),
            items=items,
            category_names=self._categories,
        )

    def refresh_prices(
        self,
        *,
        user_id: UUID,
        budget_id: UUID,
        apply: bool,
        expected_version: int | None,
        item_ids: list[UUID],
    ) -> PriceRefreshResponse:
        plan = self._get_plan_for_user(user_id=user_id, budget_id=budget_id)
        items = [self._enrich_item(i, plan) for i in self._items.get(budget_id, [])]
        proposals = BudgetPriceRefreshService.build_proposals(
            plan=plan, items=items, offers_by_id=self._offers
        )
        if not apply:
            return PriceRefreshResponse(
                budget_plan_id=plan.id,
                applied=False,
                session_version=plan.version,
                proposals=proposals,
            )

        BudgetValidationService.ensure_active(plan)
        if expected_version is None:
            raise AppError(
                status_code=status.HTTP_400_BAD_REQUEST,
                code="EXPECTED_VERSION_REQUIRED",
                message="expected_version is required to apply confirmed price refreshes.",
                headers=_headers(),
            )
        BudgetValidationService.ensure_version(plan, expected_version)
        selected = set(item_ids)
        prop_by_item = {p.item_id: p for p in proposals if p.proposed_estimated_unit_price is not None}
        now = datetime.now(UTC)
        applied_ids: list[UUID] = []
        raw_items = self._items.get(budget_id, [])
        for idx, row in enumerate(raw_items):
            if row.id in selected and row.id in prop_by_item:
                p = prop_by_item[row.id]
                raw_items[idx] = self._enrich_item(
                    row.model_copy(
                        update={
                            "estimated_unit_price": p.proposed_estimated_unit_price,
                            "price_observed_at": p.proposed_observed_at or now,
                            "price_source": "catalogue_offer",
                            "updated_at": now,
                        }
                    ),
                    plan,
                )
                applied_ids.append(row.id)
        if applied_ids:
            plan = plan.model_copy(update={"version": plan.version + 1, "updated_at": now})
            self._plans[budget_id] = plan
        return PriceRefreshResponse(
            budget_plan_id=plan.id,
            applied=True,
            session_version=plan.version,
            applied_item_ids=applied_ids,
            proposals=proposals,
        )

    def get_plan_snapshot_for_user(
        self, *, user_id: UUID, budget_id: UUID
    ) -> tuple[
        BudgetPlanResponse,
        list[BudgetAllocationResponse],
        list[BudgetItemResponse],
        dict[UUID, str],
        RoomContextRecord | None,
    ]:
        plan = self._get_plan_for_user(user_id=user_id, budget_id=budget_id)
        allocations = list(self._allocations.get(budget_id, []))
        items = [self._enrich_item(i, plan) for i in self._items.get(budget_id, [])]
        room = self._rooms.get((plan.project_id, plan.room_id))
        return plan, allocations, items, dict(self._categories), room

    def apply_substitutions_atomic(
        self,
        *,
        user_id: UUID,
        budget_id: UUID,
        expected_version: int,
        replacements: list[tuple[UUID, CatalogueOfferLookup]],
    ) -> tuple[BudgetPlanResponse, list[tuple[BudgetItemResponse, BudgetItemResponse]], BudgetSummaryResponse]:
        """Atomically applies one or more server-validated offer substitutions under OCC.

        Preserves `source_design_revision_id` and never mutates AI-generated room designs.
        Rolls back conceptually on any failure because mutations occur only after every
        item and offer passes validation.
        """
        plan = self._get_plan_for_user(user_id=user_id, budget_id=budget_id)
        BudgetValidationService.ensure_active(plan)
        BudgetValidationService.ensure_version(plan, expected_version)
        if not replacements:
            raise AppError(
                status_code=status.HTTP_400_BAD_REQUEST,
                code="EMPTY_SUBSTITUTIONS",
                message="At least one substitution is required.",
                headers=_headers(),
            )
        seen_items: set[UUID] = set()
        raw_items = self._items.get(budget_id, [])
        idx_by_id = {row.id: idx for idx, row in enumerate(raw_items)}
        staged: list[tuple[int, BudgetItemResponse, BudgetItemResponse]] = []
        now = datetime.now(UTC)

        for item_id, offer in replacements:
            if item_id in seen_items:
                raise AppError(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    code="DUPLICATE_SUBSTITUTION_ITEM",
                    message="Each budget item may be substituted at most once per request.",
                    headers=_headers(),
                )
            seen_items.add(item_id)
            idx = idx_by_id.get(item_id)
            if idx is None:
                raise AppError(
                    status_code=status.HTTP_404_NOT_FOUND,
                    code="BUDGET_ITEM_NOT_FOUND",
                    message="Budget item not found in this plan.",
                    headers=_headers(),
                )
            cur = self._enrich_item(raw_items[idx], plan)
            if cur.expense_status == "purchased":
                raise AppError(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    code="PURCHASED_ITEM_PROTECTED",
                    message="Purchased budget items cannot be replaced by automatic substitution.",
                    headers=_headers(),
                )
            if cur.expense_status == "excluded":
                raise AppError(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    code="EXCLUDED_ITEM_NOT_SUBSTITUTABLE",
                    message="Excluded budget items cannot be substituted while excluded.",
                    headers=_headers(),
                )
            if not offer.is_eligible:
                raise AppError(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    code="INELIGIBLE_RETAILER_OFFER",
                    message="Selected retailer offer is no longer active or eligible.",
                    headers=_headers(),
                )
            if offer.currency != plan.currency:
                raise AppError(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    code="CURRENCY_MISMATCH",
                    message=(
                        f"Offer currency '{offer.currency}' does not match budget currency "
                        f"'{plan.currency}'."
                    ),
                    headers=_headers(),
                )
            cat_name = self._categories.get(offer.category_id, cur.category_name)
            updated = self._enrich_item(
                cur.model_copy(
                    update={
                        "category_id": offer.category_id,
                        "category_name": cat_name,
                        "product_id": offer.product_id,
                        "variant_id": offer.variant_id,
                        "retailer_offer_id": offer.offer_id,
                        "item_name": offer.item_name[:160],
                        "estimated_unit_price": _q(offer.unit_price),
                        "price_observed_at": offer.observed_at or now,
                        "price_source": "catalogue_offer",
                        "updated_at": now,
                    }
                ),
                plan,
            )
            staged.append((idx, cur, updated))

        # Commit all staged updates together under a single version increment.
        for idx, _prev, updated in staged:
            raw_items[idx] = updated
        new_plan = plan.model_copy(update={"version": plan.version + 1, "updated_at": now})
        self._plans[budget_id] = new_plan
        pairs = [(prev, upd) for _idx, prev, upd in staged]
        summary = BudgetSummaryService.build_summary(
            plan=new_plan,
            allocations=self._allocations.get(budget_id, []),
            items=[self._enrich_item(i, new_plan) for i in raw_items],
            category_names=self._categories,
        )
        return new_plan, pairs, summary

    def sync_linked_item_atomic(
        self,
        *,
        user_id: UUID,
        budget_id: UUID,
        budget_item_id: UUID,
        expected_version: int,
        quantity: int,
        purchased_quantity: int,
        confirmed_actual_total: Decimal | None,
        estimated_unit_price: Decimal | None,
        expense_status: str,
    ) -> tuple[BudgetPlanResponse, BudgetItemResponse, BudgetSummaryResponse]:
        """Transactionally synchronizes a shopping-list-linked budget item (single source of truth)."""
        plan = self._get_plan_for_user(user_id=user_id, budget_id=budget_id)
        BudgetValidationService.ensure_active(plan)
        BudgetValidationService.ensure_version(plan, expected_version)
        raw_items = self._items.get(budget_id, [])
        idx = next((i for i, r in enumerate(raw_items) if r.id == budget_item_id), None)
        if idx is None:
            raise AppError(
                status_code=status.HTTP_404_NOT_FOUND,
                code="BUDGET_ITEM_NOT_FOUND",
                message="Linked budget item not found.",
                headers=_headers(),
            )
        cur = raw_items[idx]
        now = datetime.now(UTC)
        upd = self._enrich_item(
            cur.model_copy(
                update={
                    "quantity": quantity,
                    "purchased_quantity": purchased_quantity,
                    "confirmed_actual_total": _q(confirmed_actual_total) if confirmed_actual_total is not None else None,
                    "estimated_unit_price": _q(estimated_unit_price) if estimated_unit_price is not None else cur.estimated_unit_price,
                    "expense_status": expense_status,
                    "updated_at": now,
                }
            ),
            plan,
        )
        raw_items[idx] = upd
        new_plan = plan.model_copy(update={"version": plan.version + 1, "updated_at": now})
        self._plans[budget_id] = new_plan
        summary = BudgetSummaryService.build_summary(
            plan=new_plan,
            allocations=self._allocations.get(budget_id, []),
            items=[self._enrich_item(i, new_plan) for i in raw_items],
            category_names=self._categories,
        )
        return new_plan, upd, summary
