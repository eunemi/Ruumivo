"""Strict Decimal Pydantic v2 schemas for the Intelligent Room Budget Planner (PART 14.7).

All monetary values use `Decimal` (`ROUND_HALF_UP`, 2 decimal places). Binary `float`
and `bool` inputs are explicitly rejected so authoritative calculations never drift.
"""

from __future__ import annotations

from datetime import datetime
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from typing import Annotated, Any, Literal
from uuid import UUID

from pydantic import BaseModel, BeforeValidator, ConfigDict, Field, field_validator

from app.schemas.rooms import SupportedCurrency

MAX_MONETARY_AMOUNT = Decimal("9999999999.99")
MONEY_QUANT = Decimal("0.01")

BudgetPlanStatus = Literal["active", "archived"]
ExpenseStatus = Literal["planned", "partially_purchased", "purchased", "excluded"]
PriceSource = Literal["catalogue_offer", "user_estimate", "user_actual", "unknown"]
PriceFreshness = Literal["fresh", "stale", "unknown"]
BudgetHealthStatus = Literal[
    "within_budget",
    "approaching_budget",
    "near_limit",
    "over_budget",
    "incomplete_pricing",
    "zero_budget",
]

APPROACHING_THRESHOLD_PCT = Decimal("75.00")
NEAR_LIMIT_THRESHOLD_PCT = Decimal("90.00")
OVER_BUDGET_THRESHOLD_PCT = Decimal("100.00")


def _parse_strict_money(value: Any, *, allow_none: bool) -> Decimal | None:
    if value is None:
        if allow_none:
            return None
        raise ValueError("Monetary amount is required.")
    if isinstance(value, (bool, float)):
        raise ValueError("Monetary amounts must be Decimal, int, or decimal string (never float or bool).")
    try:
        d = value if isinstance(value, Decimal) else Decimal(str(value).strip())
    except (InvalidOperation, ValueError) as exc:
        raise ValueError("Monetary amount must be a valid finite decimal.") from exc
    if not d.is_finite() or d < Decimal("0") or d > MAX_MONETARY_AMOUNT:
        raise ValueError("Monetary amount must be non-negative and within allowed bounds.")
    exp = d.as_tuple().exponent
    if isinstance(exp, int) and exp < -2:
        raise ValueError("Monetary amount supports at most 2 decimal places.")
    return d.quantize(MONEY_QUANT, rounding=ROUND_HALF_UP)


StrictMoney = Annotated[Decimal, BeforeValidator(lambda v: _parse_strict_money(v, allow_none=False))]
OptionalStrictMoney = Annotated[Decimal | None, BeforeValidator(lambda v: _parse_strict_money(v, allow_none=True))]


def _clean_text(value: str, *, max_len: int, field_name: str) -> str:
    if "\x00" in value:
        raise ValueError(f"{field_name} contains invalid control characters.")
    trimmed = value.strip()
    if not trimmed:
        raise ValueError(f"{field_name} must not be blank.")
    if len(trimmed) > max_len:
        raise ValueError(f"{field_name} must not exceed {max_len} characters.")
    return trimmed


class CreateBudgetPlanRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=120)
    total_budget: StrictMoney
    currency: SupportedCurrency | None = None
    contingency_amount: StrictMoney = Decimal("0.00")
    design_revision_id: UUID | None = None

    @field_validator("name")
    @classmethod
    def _v_name(cls, v: str) -> str:
        return _clean_text(v, max_len=120, field_name="Budget plan name")


class UpdateBudgetPlanRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expected_version: int = Field(ge=1)
    name: str | None = Field(default=None, min_length=1, max_length=120)
    total_budget: OptionalStrictMoney = None
    contingency_amount: OptionalStrictMoney = None
    design_revision_id: UUID | None = None

    @field_validator("name")
    @classmethod
    def _v_name(cls, v: str | None) -> str | None:
        return _clean_text(v, max_len=120, field_name="Budget plan name") if v is not None else None


class ArchiveBudgetPlanRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expected_version: int = Field(ge=1)


class BudgetAllocationInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    category_id: UUID
    allocated_amount: StrictMoney


class ReplaceBudgetAllocationsRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expected_version: int = Field(ge=1)
    allocations: list[BudgetAllocationInput] = Field(default_factory=list, max_length=50)


class CreateBudgetItemRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expected_version: int = Field(ge=1)
    category_id: UUID
    item_name: str = Field(min_length=1, max_length=160)
    quantity: int = Field(default=1, ge=1, le=999)
    product_id: UUID | None = None
    variant_id: UUID | None = None
    retailer_offer_id: UUID | None = None
    recognized_object_id: UUID | None = None
    source_design_revision_id: UUID | None = None
    estimated_unit_price: OptionalStrictMoney = None
    actual_unit_price: OptionalStrictMoney = None
    expense_status: ExpenseStatus = "planned"
    allow_duplicate_catalogue_item: bool = False

    @field_validator("item_name")
    @classmethod
    def _v_item_name(cls, v: str) -> str:
        return _clean_text(v, max_len=160, field_name="Item name")


class UpdateBudgetItemRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expected_version: int = Field(ge=1)
    item_name: str | None = Field(default=None, min_length=1, max_length=160)
    category_id: UUID | None = None
    quantity: int | None = Field(default=None, ge=1, le=999)
    estimated_unit_price: OptionalStrictMoney = None
    actual_unit_price: OptionalStrictMoney = None
    expense_status: ExpenseStatus | None = None
    is_locked: bool | None = None
    clear_estimated_price: bool = False
    clear_actual_price: bool = False

    @field_validator("item_name")
    @classmethod
    def _v_item_name(cls, v: str | None) -> str | None:
        return _clean_text(v, max_len=160, field_name="Item name") if v is not None else None


class PriceRefreshRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    apply: bool = False
    expected_version: int | None = Field(default=None, ge=1)
    item_ids: list[UUID] = Field(default_factory=list, max_length=200)


class BudgetPlanResponse(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    id: UUID
    user_id: UUID
    project_id: UUID
    room_id: UUID
    design_revision_id: UUID | None = None
    name: str
    total_budget: Decimal
    currency: SupportedCurrency
    contingency_amount: Decimal
    status: BudgetPlanStatus
    version: int = Field(ge=1)
    created_at: datetime
    updated_at: datetime


class BudgetAllocationResponse(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    id: UUID
    budget_plan_id: UUID
    category_id: UUID
    category_name: str
    allocated_amount: Decimal
    created_at: datetime
    updated_at: datetime


class BudgetItemResponse(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    id: UUID
    budget_plan_id: UUID
    category_id: UUID
    category_name: str
    product_id: UUID | None = None
    variant_id: UUID | None = None
    retailer_offer_id: UUID | None = None
    recognized_object_id: UUID | None = None
    source_design_revision_id: UUID | None = None
    outdated_design_association: bool = False
    item_name: str
    quantity: int
    purchased_quantity: int = 0
    estimated_unit_price: Decimal | None = None
    actual_unit_price: Decimal | None = None
    confirmed_actual_total: Decimal | None = None
    estimated_line_total: Decimal | None = None
    actual_line_total: Decimal | None = None
    price_observed_at: datetime | None = None
    price_freshness: PriceFreshness = "unknown"
    price_source: PriceSource
    expense_status: ExpenseStatus
    is_locked: bool = False
    created_at: datetime
    updated_at: datetime


class PaginatedBudgetItemsResponse(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    budget_plan_id: UUID
    session_version: int = Field(ge=1)
    total_count: int = Field(ge=0)
    offset: int = Field(ge=0)
    limit: int = Field(ge=1, le=50)
    has_more: bool
    items: list[BudgetItemResponse] = Field(default_factory=list)


class BudgetWarning(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    code: str
    severity: Literal["info", "warning", "error"]
    category_id: UUID | None = None
    item_id: UUID | None = None
    message: str


class CategoryBudgetSummary(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    category_id: UUID
    category_name: str
    allocated_amount: Decimal
    estimated_subtotal: Decimal
    confirmed_purchase_subtotal: Decimal
    remaining_planned_subtotal: Decimal
    projected_expenditure: Decimal
    remaining_allocation: Decimal
    utilization_percentage: Decimal | None = None
    status_indicator: BudgetHealthStatus
    unpriced_item_count: int = 0
    item_count: int = 0


class BudgetSummaryResponse(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    budget_plan_id: UUID
    version: int
    currency: SupportedCurrency
    total_budget: Decimal
    contingency_amount: Decimal
    total_allocated: Decimal
    unallocated_budget: Decimal
    estimated_item_subtotal: Decimal
    confirmed_purchase_subtotal: Decimal
    remaining_planned_expenditure: Decimal
    projected_total_expenditure: Decimal
    remaining_budget: Decimal
    remaining_spendable_after_contingency: Decimal
    over_budget_amount: Decimal
    potential_savings: Decimal
    budget_utilization_percentage: Decimal | None = None
    status_indicator: BudgetHealthStatus
    is_projection_complete: bool
    unpriced_item_count: int
    excluded_item_count: int
    stale_price_count: int
    categories: list[CategoryBudgetSummary] = Field(default_factory=list)
    warnings: list[BudgetWarning] = Field(default_factory=list)
    paid_ai_triggered: bool = False


class SuggestedAllocationItem(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    category_id: UUID
    category_name: str
    suggested_percentage: Decimal
    suggested_amount: Decimal


class SuggestedAllocationResponse(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    currency: SupportedCurrency
    total_budget: Decimal
    contingency_amount: Decimal
    items: list[SuggestedAllocationItem] = Field(default_factory=list)
    disclaimer: str = (
        "Editable deterministic planning suggestion based on room type — "
        "not market research or AI-generated financial advice."
    )
    paid_ai_triggered: bool = False


class PriceRefreshProposal(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    item_id: UUID
    item_name: str
    current_estimated_unit_price: Decimal | None = None
    proposed_estimated_unit_price: Decimal | None = None
    price_changed: bool
    currency: SupportedCurrency
    offer_freshness: PriceFreshness
    proposed_observed_at: datetime | None = None
    unavailable_reason: str | None = None


class PriceRefreshResponse(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    budget_plan_id: UUID
    applied: bool
    session_version: int
    applied_item_ids: list[UUID] = Field(default_factory=list)
    proposals: list[PriceRefreshProposal] = Field(default_factory=list)
    paid_ai_triggered: bool = False
