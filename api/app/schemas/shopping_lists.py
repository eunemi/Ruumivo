"""Strict Decimal Pydantic v2 contracts for the Room-Based Shopping List System (PART 14.10).

All monetary math uses `Decimal` (`ROUND_HALF_UP`, `0.01`). Purchase status and
`purchased_quantity` are derived strictly server-side from authoritative purchase records.
Zero paid AI execution; zero arbitrary client redirect destinations.
"""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.schemas.attributes_offers import AvailabilityStatus, FreshnessState
from app.schemas.budget import OptionalStrictMoney
from app.schemas.public_catalogue import PublicMediaAsset
from app.schemas.rooms import SupportedCurrency

ShoppingListStatus = Literal["active", "completed", "archived"]
PurchaseStatus = Literal["planned", "partially_purchased", "purchased", "excluded"]
ShoppingPriority = Literal["normal", "high", "low"]
ShoppingGroupBy = Literal["category", "retailer", "status", "priority", "room"]


def _clean_req(value: str, *, max_len: int, name: str) -> str:
    if "\x00" in value:
        raise ValueError(f"{name} contains invalid control characters.")
    trimmed = value.strip()
    if not trimmed:
        raise ValueError(f"{name} must not be blank.")
    if len(trimmed) > max_len:
        raise ValueError(f"{name} must not exceed {max_len} characters.")
    return trimmed


def _clean_opt(value: str | None, *, max_len: int, name: str) -> str | None:
    if value is None:
        return None
    if "\x00" in value:
        raise ValueError(f"{name} contains invalid control characters.")
    trimmed = value.strip()
    if not trimmed:
        return None
    if len(trimmed) > max_len:
        raise ValueError(f"{name} must not exceed {max_len} characters.")
    return trimmed


class CreateShoppingListRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=120)
    description: str | None = Field(default=None, max_length=500)
    design_revision_id: UUID | None = None
    budget_plan_id: UUID | None = None
    currency: SupportedCurrency | None = None

    @field_validator("name")
    @classmethod
    def _v_name(cls, v: str) -> str:
        return _clean_req(v, max_len=120, name="Shopping list name")

    @field_validator("description")
    @classmethod
    def _v_desc(cls, v: str | None) -> str | None:
        return _clean_opt(v, max_len=500, name="Description")


class UpdateShoppingListRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expected_version: int = Field(ge=1)
    name: str | None = Field(default=None, min_length=1, max_length=120)
    description: str | None = Field(default=None, max_length=500)
    status: Literal["active", "completed"] | None = None
    budget_plan_id: UUID | None = None
    clear_description: bool = False

    @field_validator("name")
    @classmethod
    def _v_name(cls, v: str | None) -> str | None:
        return _clean_req(v, max_len=120, name="Shopping list name") if v is not None else None

    @field_validator("description")
    @classmethod
    def _v_desc(cls, v: str | None) -> str | None:
        return _clean_opt(v, max_len=500, name="Description")


class ArchiveShoppingListRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expected_version: int = Field(ge=1)


class CreateShoppingListItemRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expected_version: int = Field(ge=1)
    item_name: str = Field(min_length=1, max_length=160)
    quantity: int = Field(default=1, ge=1, le=999)
    product_id: UUID | None = None
    variant_id: UUID | None = None
    retailer_offer_id: UUID | None = None
    budget_item_id: UUID | None = None
    recognized_object_id: UUID | None = None
    source_design_revision_id: UUID | None = None
    category_id: UUID | None = None
    estimated_unit_price: OptionalStrictMoney = None
    priority: ShoppingPriority = "normal"
    notes: str | None = Field(default=None, max_length=1000)
    allow_duplicate: bool = False

    @field_validator("item_name")
    @classmethod
    def _v_item_name(cls, v: str) -> str:
        return _clean_req(v, max_len=160, name="Item name")

    @field_validator("notes")
    @classmethod
    def _v_notes(cls, v: str | None) -> str | None:
        return _clean_opt(v, max_len=1000, name="Notes")


class UpdateShoppingListItemRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expected_version: int = Field(ge=1)
    item_name: str | None = Field(default=None, min_length=1, max_length=160)
    quantity: int | None = Field(default=None, ge=1, le=999)
    estimated_unit_price: OptionalStrictMoney = None
    priority: ShoppingPriority | None = None
    excluded: bool | None = None
    notes: str | None = Field(default=None, max_length=1000)
    clear_notes: bool = False

    @field_validator("item_name")
    @classmethod
    def _v_item_name(cls, v: str | None) -> str | None:
        return _clean_req(v, max_len=160, name="Item name") if v is not None else None

    @field_validator("notes")
    @classmethod
    def _v_notes(cls, v: str | None) -> str | None:
        return _clean_opt(v, max_len=1000, name="Notes")


class RecordPurchaseRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expected_version: int = Field(ge=1)
    quantity: int = Field(ge=1, le=999)
    actual_unit_price: OptionalStrictMoney = None
    additional_cost: OptionalStrictMoney = None
    purchased_at: datetime | None = None
    idempotency_key: str | None = Field(default=None, min_length=8, max_length=128)
    notes: str | None = Field(default=None, max_length=500)

    @field_validator("notes")
    @classmethod
    def _v_notes(cls, v: str | None) -> str | None:
        return _clean_opt(v, max_len=500, name="Purchase notes")


class CorrectPurchaseRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expected_version: int = Field(ge=1)
    quantity: int | None = Field(default=None, ge=1, le=999)
    actual_unit_price: OptionalStrictMoney = None
    additional_cost: OptionalStrictMoney = None
    clear_actual_unit_price: bool = False
    clear_additional_cost: bool = False
    notes: str | None = Field(default=None, max_length=500)
    clear_notes: bool = False

    @field_validator("notes")
    @classmethod
    def _v_notes(cls, v: str | None) -> str | None:
        return _clean_opt(v, max_len=500, name="Purchase notes")


class PurchaseRecordResponse(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    id: UUID
    shopping_list_item_id: UUID
    quantity: int = Field(ge=1)
    actual_unit_price: Decimal | None = None
    additional_cost: Decimal | None = None
    recorded_total_cost: Decimal | None = None
    purchased_at: datetime
    notes: str | None = None
    created_at: datetime
    updated_at: datetime


class ShoppingListResponse(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    id: UUID
    user_id: UUID
    room_id: UUID
    room_name: str
    design_revision_id: UUID | None = None
    budget_plan_id: UUID | None = None
    name: str
    description: str | None = None
    currency: SupportedCurrency
    status: ShoppingListStatus
    version: int = Field(ge=1)
    created_at: datetime
    updated_at: datetime
    archived_at: datetime | None = None


class ShoppingListItemResponse(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    id: UUID
    shopping_list_id: UUID
    product_id: UUID | None = None
    product_slug: str | None = None
    variant_id: UUID | None = None
    variant_name: str | None = None
    retailer_offer_id: UUID | None = None
    retailer_name: str | None = None
    retailer_url: str | None = None
    retailer_url_verified: bool = False
    budget_item_id: UUID | None = None
    recognized_object_id: UUID | None = None
    source_design_revision_id: UUID | None = None
    category_id: UUID | None = None
    category_name: str | None = None
    item_name: str
    is_available_in_catalogue: bool = True
    unavailable_reason: str | None = None
    image: PublicMediaAsset | None = None
    quantity: int = Field(ge=1)
    purchased_quantity: int = Field(ge=0)
    remaining_quantity: int = Field(ge=0)
    estimated_unit_price: Decimal | None = None
    latest_catalogue_price: Decimal | None = None
    estimated_line_total: Decimal | None = None
    estimated_remaining_expenditure: Decimal | None = None
    confirmed_purchase_expenditure: Decimal
    has_unknown_purchase_cost: bool = False
    price_observed_at: datetime | None = None
    price_freshness: FreshnessState = "unknown"
    availability_status: AvailabilityStatus = "unknown"
    priority: ShoppingPriority
    purchase_status: PurchaseStatus
    notes: str | None = None
    purchase_records: list[PurchaseRecordResponse] = Field(default_factory=list)
    created_at: datetime
    updated_at: datetime


class PaginatedShoppingListItemsResponse(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    shopping_list: ShoppingListResponse
    total_count: int = Field(ge=0)
    offset: int = Field(ge=0)
    limit: int = Field(ge=1, le=50)
    has_more: bool
    items: list[ShoppingListItemResponse] = Field(default_factory=list)
    paid_ai_triggered: bool = False


class RetailerGroupSummary(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    retailer_name: str
    item_count: int
    estimated_remaining_subtotal: Decimal | None = None
    currency: SupportedCurrency
    has_unpriced_items: bool = False


class ShoppingListSummaryResponse(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    shopping_list_id: UUID
    version: int
    currency: SupportedCurrency
    total_items: int
    total_requested_quantity: int
    total_purchased_quantity: int
    total_remaining_quantity: int
    completion_basis: Literal["quantity"] = "quantity"
    purchase_completion_percentage: Decimal | None = None
    estimated_remaining_expenditure: Decimal
    confirmed_purchase_expenditure: Decimal
    projected_total_expenditure: Decimal
    is_projection_complete: bool
    unpriced_remaining_item_count: int
    unknown_purchase_cost_count: int
    stale_price_count: int
    linked_budget_plan_id: UUID | None = None
    remaining_room_budget: Decimal | None = None
    retailer_groups: list[RetailerGroupSummary] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    paid_ai_triggered: bool = False


class ImportItemCandidate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    source_kind: Literal["wishlist", "budget_plan", "catalogue"]
    source_id: UUID
    product_id: UUID | None = None
    variant_id: UUID | None = None
    retailer_offer_id: UUID | None = None
    budget_item_id: UUID | None = None
    item_name: str
    quantity: int = Field(default=1, ge=1, le=999)


class ShoppingListImportPreviewRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    source_kind: Literal["wishlist", "budget_plan", "catalogue"]
    wishlist_id: UUID | None = None
    budget_plan_id: UUID | None = None
    items: list[ImportItemCandidate] = Field(default_factory=list, max_length=100)


class ShoppingListImportPreviewRow(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    source_kind: Literal["wishlist", "budget_plan", "catalogue"]
    source_id: UUID
    product_id: UUID | None = None
    variant_id: UUID | None = None
    retailer_offer_id: UUID | None = None
    budget_item_id: UUID | None = None
    item_name: str
    quantity: int
    estimated_unit_price: Decimal | None = None
    eligible: bool
    skip_reason: str | None = None


class ShoppingListImportPreviewResponse(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    shopping_list_id: UUID
    session_version: int
    currency: SupportedCurrency
    rows: list[ShoppingListImportPreviewRow] = Field(default_factory=list)
    paid_ai_triggered: bool = False


class ShoppingListImportConfirmRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expected_version: int = Field(ge=1)
    items: list[ImportItemCandidate] = Field(min_length=1, max_length=100)
    confirm_import: Literal[True]


class ShoppingListImportConfirmResponse(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    shopping_list_id: UUID
    session_version: int
    imported_count: int
    skipped_count: int
    imported_item_ids: list[UUID] = Field(default_factory=list)
    paid_ai_triggered: bool = False


class ShoppingPriceRefreshRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    apply: bool = False
    expected_version: int | None = Field(default=None, ge=1)
    item_ids: list[UUID] = Field(default_factory=list, max_length=200)


class ShoppingPriceRefreshProposal(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    item_id: UUID
    item_name: str
    current_estimated_unit_price: Decimal | None = None
    proposed_estimated_unit_price: Decimal | None = None
    price_changed: bool
    price_freshness: FreshnessState
    unavailable_reason: str | None = None


class ShoppingPriceRefreshResponse(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    shopping_list_id: UUID
    applied: bool
    session_version: int
    applied_item_ids: list[UUID] = Field(default_factory=list)
    proposals: list[ShoppingPriceRefreshProposal] = Field(default_factory=list)
    paid_ai_triggered: bool = False


class BudgetSyncPreviewRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    budget_plan_id: UUID


class BudgetSyncRow(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    shopping_list_item_id: UUID
    budget_item_id: UUID | None = None
    action: Literal["create_budget_item", "sync_linked_item", "skip_unavailable"]
    item_name: str
    quantity: int
    purchased_quantity: int
    purchase_status: PurchaseStatus
    confirmed_actual_total: Decimal | None = None
    estimated_unit_price: Decimal | None = None
    detail: str


class BudgetSyncPreviewResponse(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    shopping_list_id: UUID
    budget_plan_id: UUID
    shopping_list_version: int
    budget_plan_version: int
    currency: SupportedCurrency
    rows: list[BudgetSyncRow] = Field(default_factory=list)
    paid_ai_triggered: bool = False
    visual_design_modified: bool = False


class BudgetSyncConfirmRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    budget_plan_id: UUID
    expected_list_version: int = Field(ge=1)
    expected_budget_version: int = Field(ge=1)
    item_ids: list[UUID] = Field(min_length=1, max_length=100)
    confirm_sync: Literal[True]


class BudgetSyncConfirmResponse(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    shopping_list_id: UUID
    budget_plan_id: UUID
    shopping_list_version: int
    budget_plan_version: int
    synced_item_count: int
    created_budget_item_count: int
    updated_budget_item_count: int
    paid_ai_triggered: bool = False
    visual_design_modified: bool = False
