"""Strict Decimal Pydantic v2 contracts for Smart Retailer Price Comparison (PART 14.11).

Separates exact-variant retailer offer comparisons from similar-product alternatives (PART 14.8).
Never fabricates discounts, shipping, taxes, ratings, or historical price points.
Zero paid AI requests.
"""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.attributes_offers import AvailabilityStatus, FreshnessState
from app.schemas.budget import BudgetItemResponse, BudgetSummaryResponse
from app.schemas.rooms import SupportedCurrency
from app.schemas.shopping_lists import ShoppingListItemResponse

ProductCondition = Literal["new", "open_box", "refurbished", "floor_model", "used"]
PricingBasis = Literal["unit", "set", "pair", "bundle"]
RetailerComparisonSort = Literal[
    "lowest_recorded_price",
    "lowest_delivered_total",
    "most_recently_observed",
    "fresh_in_stock",
    "retailer_name",
]


class OfferCommercialTerms(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    package_quantity: int | None = Field(default=None, ge=1)
    product_condition: ProductCondition | None = None
    pricing_basis: PricingBasis | None = None
    tax_included: bool | None = None
    delivery_included: bool | None = None
    installation_included: bool | None = None
    shipping_charge: Decimal | None = None
    mandatory_additional_charge: Decimal | None = None


class ComparedRetailerOffer(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    offer_id: UUID
    product_id: UUID
    variant_id: UUID
    retailer_id: UUID
    retailer_name: str
    retailer_logo_url: str | None = None
    product_url: str
    retailer_url_verified: bool = True
    currency: SupportedCurrency
    recorded_unit_price: Decimal
    reference_price: Decimal | None = None
    requested_quantity: int = Field(ge=1)
    known_offer_subtotal: Decimal
    known_additional_charges: Decimal | None = None
    comparable_delivered_total: Decimal | None = None
    delivered_total_unavailable_reason: str | None = None
    availability_status: AvailabilityStatus
    price_freshness: FreshnessState
    availability_freshness: FreshnessState
    price_observed_at: datetime | None = None
    availability_observed_at: datetime | None = None
    commercial_terms: OfferCommercialTerms
    is_comparable_to_baseline: bool = True
    incomparability_reasons: list[str] = Field(default_factory=list)
    has_unknown_commercial_terms: bool = False
    is_lowest_recorded_price: bool = False
    potential_savings_vs_baseline: Decimal | None = None
    potential_savings_percentage: Decimal | None = None
    savings_basis: Literal["delivered_total", "product_subtotal", "unavailable"] = "unavailable"
    warnings: list[str] = Field(default_factory=list)


class VariantPriceComparisonResponse(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    product_id: UUID
    product_slug: str
    product_name: str
    variant_id: UUID
    variant_name: str
    currency: SupportedCurrency
    requested_quantity: int = Field(ge=1)
    sort_by: RetailerComparisonSort
    baseline_offer_id: UUID | None = None
    eligible_offer_count: int = Field(ge=0)
    comparable_offer_count: int = Field(ge=0)
    lowest_fresh_recorded_price: Decimal | None = None
    lowest_known_delivered_total: Decimal | None = None
    offers: list[ComparedRetailerOffer] = Field(default_factory=list)
    excluded_incomparable_count: int = Field(ge=0)
    scope_disclosure: str = (
        "Compares eligible verified-domain offers recorded in Ruumivo for this exact variant "
        "and currency — not an internet-wide lowest-price claim or live retailer checkout price."
    )
    paid_ai_triggered: bool = False


class OfferPriceHistoryPoint(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    observation_id: UUID
    observed_at: datetime
    recorded_price: Decimal | None = None
    observed_reference_price: Decimal | None = None
    currency: SupportedCurrency
    availability_status: AvailabilityStatus


class OfferPriceHistoryResponse(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    offer_id: UUID
    retailer_name: str
    currency: SupportedCurrency
    current_recorded_price: Decimal | None = None
    historical_lowest_recorded_price: Decimal | None = None
    historical_highest_recorded_price: Decimal | None = None
    observation_count: int = Field(ge=0)
    has_sufficient_history: bool
    unavailable_reason: str | None = None
    points: list[OfferPriceHistoryPoint] = Field(default_factory=list)
    disclosure: str = (
        "Displays only real stored observations for this exact retailer offer and currency — "
        "missing dates are never interpolated. Historical lowest differs from current lowest."
    )
    paid_ai_triggered: bool = False


class OfferChangePreviewRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    new_retailer_offer_id: UUID


class OfferChangeConfirmRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expected_version: int = Field(ge=1)
    new_retailer_offer_id: UUID
    confirm_change: Literal[True]


class OfferChangePreviewResponse(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    target_kind: Literal["shopping_list_item", "budget_item"]
    target_container_id: UUID
    target_item_id: UUID
    session_version: int = Field(ge=1)
    product_id: UUID
    variant_id: UUID
    currency: SupportedCurrency
    remaining_quantity: int = Field(ge=0)
    current_offer_id: UUID | None = None
    current_retailer_name: str | None = None
    current_unit_price: Decimal | None = None
    current_remaining_subtotal: Decimal | None = None
    proposed_offer_id: UUID
    proposed_retailer_name: str
    proposed_unit_price: Decimal
    proposed_remaining_subtotal: Decimal
    potential_savings: Decimal | None = None
    potential_savings_percentage: Decimal | None = None
    projected_budget_before: Decimal | None = None
    projected_budget_after: Decimal | None = None
    projected_remaining_budget_after: Decimal | None = None
    projected_category_after: Decimal | None = None
    is_comparable: bool
    warnings: list[str] = Field(default_factory=list)
    paid_ai_triggered: bool = False
    visual_design_modified: bool = False


class ShoppingOfferChangeConfirmResponse(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    shopping_list_id: UUID
    session_version: int = Field(ge=1)
    updated_item: ShoppingListItemResponse
    potential_savings: Decimal | None = None
    notice: str = (
        "Updated retailer offer for remaining planned quantity only. "
        "Historical purchase records and AI-generated room designs were not modified."
    )
    paid_ai_triggered: bool = False
    visual_design_modified: bool = False


class BudgetOfferChangeConfirmResponse(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    budget_plan_id: UUID
    session_version: int = Field(ge=1)
    updated_item: BudgetItemResponse
    summary: BudgetSummaryResponse
    potential_savings: Decimal | None = None
    notice: str = (
        "Updated retailer offer using server-verified pricing. "
        "Historical purchases and AI-generated room designs were not modified."
    )
    paid_ai_triggered: bool = False
    visual_design_modified: bool = False
