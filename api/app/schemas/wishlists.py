"""Strict Decimal Pydantic v2 contracts for Furniture Wishlist & Favorites (PART 14.9).

All monetary values use `Decimal` (`ROUND_HALF_UP`, `0.01`). Zero paid AI execution.
Private wishlist data (`notes`, `saved_price`, collection names, room links) is strictly
authenticated-only and never exposed through public catalogue endpoints.
"""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.schemas.attributes_offers import AvailabilityStatus, FreshnessState
from app.schemas.budget import BudgetItemResponse, BudgetSummaryResponse
from app.schemas.public_catalogue import PublicMediaAsset
from app.schemas.rooms import SupportedCurrency

MAX_WISHLISTS_PER_USER = 30
MAX_ITEMS_PER_WISHLIST = 500
MAX_WISHLIST_NAME_LENGTH = 100
MAX_WISHLIST_DESC_LENGTH = 500
MAX_ITEM_NOTES_LENGTH = 1000
MAX_MEMBERSHIP_BATCH = 100
DEFAULT_FAVORITES_NAME = "Favorites"

WishlistItemPriority = Literal["normal", "high", "low"]
WishlistPriceStatus = Literal[
    "decreased",
    "increased",
    "unchanged",
    "comparison_unavailable",
    "confirmation_required",
]
WishlistComparisonBasis = Literal[
    "retailer_offer",
    "lowest_eligible_catalogue",
    "unavailable",
]
WishlistSort = Literal[
    "recently_saved",
    "oldest_saved",
    "product_name",
    "price_asc",
    "price_desc",
]


def _clean_required(value: str, *, max_len: int, field_name: str) -> str:
    if "\x00" in value:
        raise ValueError(f"{field_name} contains invalid control characters.")
    trimmed = value.strip()
    if not trimmed:
        raise ValueError(f"{field_name} must not be blank.")
    if len(trimmed) > max_len:
        raise ValueError(f"{field_name} must not exceed {max_len} characters.")
    return trimmed


def _clean_optional(value: str | None, *, max_len: int, field_name: str) -> str | None:
    if value is None:
        return None
    if "\x00" in value:
        raise ValueError(f"{field_name} contains invalid control characters.")
    trimmed = value.strip()
    if not trimmed:
        return None
    if len(trimmed) > max_len:
        raise ValueError(f"{field_name} must not exceed {max_len} characters.")
    return trimmed


class CreateWishlistRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=MAX_WISHLIST_NAME_LENGTH)
    description: str | None = Field(default=None, max_length=MAX_WISHLIST_DESC_LENGTH)
    room_id: UUID | None = None

    @field_validator("name")
    @classmethod
    def _v_name(cls, v: str) -> str:
        return _clean_required(v, max_len=MAX_WISHLIST_NAME_LENGTH, field_name="Collection name")

    @field_validator("description")
    @classmethod
    def _v_desc(cls, v: str | None) -> str | None:
        return _clean_optional(v, max_len=MAX_WISHLIST_DESC_LENGTH, field_name="Description")


class UpdateWishlistRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str | None = Field(default=None, min_length=1, max_length=MAX_WISHLIST_NAME_LENGTH)
    description: str | None = Field(default=None, max_length=MAX_WISHLIST_DESC_LENGTH)
    room_id: UUID | None = None
    clear_description: bool = False
    clear_room_id: bool = False

    @field_validator("name")
    @classmethod
    def _v_name(cls, v: str | None) -> str | None:
        return (
            _clean_required(v, max_len=MAX_WISHLIST_NAME_LENGTH, field_name="Collection name")
            if v is not None
            else None
        )

    @field_validator("description")
    @classmethod
    def _v_desc(cls, v: str | None) -> str | None:
        return _clean_optional(v, max_len=MAX_WISHLIST_DESC_LENGTH, field_name="Description")


class SaveWishlistItemRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    product_id: UUID
    variant_id: UUID | None = None
    preferred_retailer_offer_id: UUID | None = None
    source_design_revision_id: UUID | None = None
    priority: WishlistItemPriority = "normal"
    notes: str | None = Field(default=None, max_length=MAX_ITEM_NOTES_LENGTH)

    @field_validator("notes")
    @classmethod
    def _v_notes(cls, v: str | None) -> str | None:
        return _clean_optional(v, max_len=MAX_ITEM_NOTES_LENGTH, field_name="Notes")


class UpdateWishlistItemRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    priority: WishlistItemPriority | None = None
    notes: str | None = Field(default=None, max_length=MAX_ITEM_NOTES_LENGTH)
    clear_notes: bool = False

    @field_validator("notes")
    @classmethod
    def _v_notes(cls, v: str | None) -> str | None:
        return _clean_optional(v, max_len=MAX_ITEM_NOTES_LENGTH, field_name="Notes")


class MoveOrCopyWishlistItemRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    destination_wishlist_id: UUID


class WishlistMembershipKey(BaseModel):
    model_config = ConfigDict(extra="forbid")

    product_id: UUID
    variant_id: UUID | None = None


class WishlistMembershipBatchRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    items: list[WishlistMembershipKey] = Field(default_factory=list, max_length=MAX_MEMBERSHIP_BATCH)


class WishlistMembershipEntry(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    product_id: UUID
    variant_id: UUID | None = None
    is_saved: bool
    is_in_favorites: bool
    wishlist_ids: list[UUID] = Field(default_factory=list)
    favorite_item_id: UUID | None = None


class WishlistMembershipBatchResponse(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    default_wishlist_id: UUID
    entries: list[WishlistMembershipEntry] = Field(default_factory=list)
    paid_ai_triggered: bool = False


class WishlistResponse(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    id: UUID
    user_id: UUID
    name: str
    description: str | None = None
    room_id: UUID | None = None
    room_name: str | None = None
    is_default: bool
    item_count: int = Field(ge=0)
    created_at: datetime
    updated_at: datetime


class WishlistPriceComparison(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    saved_price: Decimal | None = None
    saved_currency: SupportedCurrency | None = None
    saved_observed_at: datetime | None = None
    current_price: Decimal | None = None
    current_currency: SupportedCurrency | None = None
    current_observed_at: datetime | None = None
    price_freshness: FreshnessState = "unknown"
    comparison_basis: WishlistComparisonBasis = "unavailable"
    price_status: WishlistPriceStatus = "comparison_unavailable"
    price_delta: Decimal | None = None
    price_delta_percentage: Decimal | None = None
    explanation: str


class WishlistItemResponse(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    id: UUID
    wishlist_id: UUID
    product_id: UUID
    variant_id: UUID | None = None
    preferred_retailer_offer_id: UUID | None = None
    source_design_revision_id: UUID | None = None
    priority: WishlistItemPriority
    notes: str | None = None
    is_available_in_catalogue: bool
    unavailable_reason: str | None = None
    product_slug: str | None = None
    product_name: str
    variant_name: str | None = None
    brand_name: str | None = None
    category_id: UUID | None = None
    category_name: str | None = None
    retailer_name: str | None = None
    image: PublicMediaAsset | None = None
    availability_status: AvailabilityStatus = "unknown"
    availability_freshness: FreshnessState = "unknown"
    price_comparison: WishlistPriceComparison
    created_at: datetime
    updated_at: datetime


class PaginatedWishlistItemsResponse(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    wishlist: WishlistResponse
    total_count: int = Field(ge=0)
    offset: int = Field(ge=0)
    limit: int = Field(ge=1, le=50)
    has_more: bool
    items: list[WishlistItemResponse] = Field(default_factory=list)
    paid_ai_triggered: bool = False


class WishlistBudgetPreviewRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    budget_plan_id: UUID
    variant_id: UUID | None = None
    retailer_offer_id: UUID | None = None
    quantity: int = Field(default=1, ge=1, le=999)


class WishlistBudgetPreviewResponse(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    wishlist_item_id: UUID
    budget_plan_id: UUID
    session_version: int = Field(ge=1)
    product_id: UUID
    variant_id: UUID
    retailer_offer_id: UUID
    item_name: str
    quantity: int
    currency: SupportedCurrency
    unit_price: Decimal
    estimated_line_cost: Decimal
    current_projected_expenditure: Decimal
    projected_expenditure_after_add: Decimal
    projected_remaining_budget: Decimal
    projected_category_expenditure: Decimal
    category_allocation: Decimal
    projected_category_remaining: Decimal
    exceeds_category_allocation: bool
    exceeds_room_budget: bool
    is_projection_complete: bool
    already_in_budget: bool
    warnings: list[str] = Field(default_factory=list)
    paid_ai_triggered: bool = False
    visual_design_modified: bool = False


class WishlistAddToBudgetRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    budget_plan_id: UUID
    expected_version: int = Field(ge=1)
    variant_id: UUID | None = None
    retailer_offer_id: UUID | None = None
    quantity: int = Field(default=1, ge=1, le=999)
    allow_duplicate_catalogue_item: bool = False
    confirm_add: Literal[True]


class WishlistAddToBudgetResponse(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    wishlist_item_id: UUID
    budget_plan_id: UUID
    session_version: int = Field(ge=1)
    added_item: BudgetItemResponse
    summary: BudgetSummaryResponse
    paid_ai_triggered: bool = False
    visual_design_modified: bool = False
    notice: str = (
        "Added to room budget plan using server-verified offer pricing. "
        "Removing it from your wishlist will not remove it from the budget, "
        "and your AI-generated room image was not modified."
    )
