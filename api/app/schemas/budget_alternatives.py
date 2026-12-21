"""Strict Decimal Pydantic v2 contracts for Budget-Based Furniture Alternatives
and Room Budget Optimization (PART 14.8).

Zero binary `float` or `bool` monetary fields; zero uncalibrated AI confidence
or visual-similarity percentage claims; zero paid AI execution.
"""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.attributes_offers import AvailabilityStatus, FreshnessState
from app.schemas.budget import (
    BudgetItemResponse,
    BudgetSummaryResponse,
    OptionalStrictMoney,
    StrictMoney,
)
from app.schemas.public_catalogue import PublicBrandRef, PublicCategoryRef, PublicMediaAsset
from app.schemas.rooms import SupportedCurrency

BUDGET_ALTERNATIVE_POLICY_VERSION = "budget-alt-v1.0.0"
BUDGET_OPTIMIZATION_POLICY_VERSION = "budget-opt-v1.0.0"

MAX_CANDIDATES_PER_ITEM = 100
DEFAULT_ALTERNATIVES_LIMIT = 10
MAX_ALTERNATIVES_LIMIT = 25
MAX_OPTIMIZATION_ITEMS = 50

# Proposed engineering default weights (strictly summing to 1.00).
# Separate from evidence_coverage so missing attributes never boost scores.
DEFAULT_RANKING_WEIGHTS: dict[str, Decimal] = {
    "style": Decimal("0.25"),
    "material_finish": Decimal("0.20"),
    "color": Decimal("0.15"),
    "affordability": Decimal("0.25"),
    "dimensions": Decimal("0.10"),
    "availability_freshness": Decimal("0.05"),
}

SCORE_DISCLOSURE_NOTE = (
    "Scores are deterministic attribute- and price-weighted ranking indices "
    f"({BUDGET_ALTERNATIVE_POLICY_VERSION}) — not AI confidence or visual similarity percentages. "
    "Missing catalogue attributes remain unknown and reduce evidence coverage rather than "
    "improving rank. Physical room fit is not guaranteed."
)

OPTIMIZATION_ALGORITHM_NOTE = (
    "Deterministic greedy heuristic over unlocked planned items evaluated sequentially against "
    "a single authoritative budget snapshot. Results are practical savings proposals — not a "
    "mathematically proven global optimum. Previews are read-only and never alter AI-generated "
    "room images."
)

RecommendationMode = Literal[
    "best_overall",
    "lowest_price",
    "closest_style",
    "similar_material",
    "within_category_budget",
    "within_room_budget",
]

AlternativeKind = Literal["different_product", "alternative_variant"]

ExplanationFactor = Literal[
    "category",
    "style",
    "material_finish",
    "color",
    "dimensions",
    "affordability",
    "category_budget",
    "room_budget",
    "availability_freshness",
    "variant",
]


class AlternativeExplanation(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    factor: ExplanationFactor
    status: Literal["matched", "partial", "missing", "warning"]
    detail: str


class AlternativeBudgetImpact(BaseModel):
    """Exact Decimal replacement impact (replaces current item line instead of double-counting)."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    quantity: int = Field(ge=1)
    current_unit_price: Decimal | None = None
    current_line_estimate: Decimal | None = None
    alternative_unit_price: Decimal
    alternative_line_estimate: Decimal
    potential_savings: Decimal | None = None
    potential_savings_percentage: Decimal | None = None
    savings_kind: Literal["potential_savings"] = "potential_savings"
    current_projected_expenditure: Decimal
    projected_expenditure_after_replacement: Decimal
    projected_remaining_budget: Decimal
    projected_remaining_after_contingency: Decimal
    current_category_projected: Decimal
    projected_category_expenditure: Decimal
    category_allocation: Decimal
    projected_category_remaining: Decimal
    fits_category_allocation: bool | None = None
    fits_room_budget: bool
    fits_spendable_after_contingency: bool
    is_projection_complete: bool
    completeness_note: str | None = None


class BudgetAlternativeCandidate(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    product_id: UUID
    product_slug: str
    product_name: str
    category: PublicCategoryRef
    brand: PublicBrandRef | None = None
    variant_id: UUID
    variant_name: str
    color_name: str | None = None
    width_mm: int | None = None
    depth_mm: int | None = None
    height_mm: int | None = None
    retailer_offer_id: UUID
    retailer_name: str
    retailer_url_verified: bool = True
    product_url: str
    image: PublicMediaAsset | None = None
    alternative_kind: AlternativeKind
    currency: SupportedCurrency
    unit_price: Decimal
    price_observed_at: datetime | None = None
    price_freshness: FreshnessState
    availability_status: AvailabilityStatus
    availability_freshness: FreshnessState
    ranking_policy_version: str = BUDGET_ALTERNATIVE_POLICY_VERSION
    base_matching_policy_version: str
    compatibility_score: Decimal = Field(ge=Decimal("0"), le=Decimal("1"))
    evidence_coverage: Decimal = Field(ge=Decimal("0"), le=Decimal("1"))
    affordability_score: Decimal = Field(ge=Decimal("0"), le=Decimal("1"))
    rank_score: Decimal = Field(ge=Decimal("0"), le=Decimal("1"))
    explanations: list[AlternativeExplanation] = Field(default_factory=list)
    budget_impact: AlternativeBudgetImpact
    rank: int = Field(ge=1)
    requires_dimension_verification: bool = True
    requires_price_confirmation: bool = False
    disclaimers: list[str] = Field(default_factory=list)


class BudgetAlternativesResponse(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    budget_plan_id: UUID
    budget_item_id: UUID
    session_version: int = Field(ge=1)
    currency: SupportedCurrency
    mode: RecommendationMode
    ranking_policy_version: str = BUDGET_ALTERNATIVE_POLICY_VERSION
    total_candidates_evaluated: int = Field(ge=0)
    eligible_alternative_count: int = Field(ge=0)
    offset: int = Field(ge=0)
    limit: int = Field(ge=1, le=MAX_ALTERNATIVES_LIMIT)
    has_more: bool
    is_projection_complete: bool
    current_item: BudgetItemResponse
    items: list[BudgetAlternativeCandidate] = Field(default_factory=list)
    no_match_reason: str | None = None
    score_note: str = SCORE_DISCLOSURE_NOTE
    paid_ai_triggered: bool = False
    visual_design_modified: bool = False


class AlternativePreviewRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    item_id: UUID
    product_id: UUID
    variant_id: UUID
    retailer_offer_id: UUID
    preferred_style_slugs: list[str] = Field(default_factory=list, max_length=8)


class AlternativePreviewResponse(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    budget_plan_id: UUID
    budget_item_id: UUID
    session_version: int = Field(ge=1)
    currency: SupportedCurrency
    candidate: BudgetAlternativeCandidate
    warnings: list[str] = Field(default_factory=list)
    score_note: str = SCORE_DISCLOSURE_NOTE
    paid_ai_triggered: bool = False
    visual_design_modified: bool = False


class AlternativeApplyRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expected_version: int = Field(ge=1)
    item_id: UUID
    product_id: UUID
    variant_id: UUID
    retailer_offer_id: UUID
    confirm_replacement: Literal[True]


class AlternativeApplyResponse(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    budget_plan_id: UUID
    session_version: int = Field(ge=1)
    replaced_item: BudgetItemResponse
    previous_unit_price: Decimal | None = None
    new_unit_price: Decimal
    potential_savings: Decimal | None = None
    summary: BudgetSummaryResponse
    paid_ai_triggered: bool = False
    visual_design_modified: bool = False
    notice: str = (
        "Budget item updated using verified catalogue offer pricing. "
        "Your AI-generated room image was not modified."
    )


class OptimizationPreviewRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    target_budget: OptionalStrictMoney = None
    desired_total_savings: OptionalStrictMoney = None
    max_items: int = Field(default=MAX_OPTIMIZATION_ITEMS, ge=1, le=MAX_OPTIMIZATION_ITEMS)
    preserve_locked: bool = True
    preferred_style_slugs: list[str] = Field(default_factory=list, max_length=8)
    mode: RecommendationMode = "best_overall"


class OptimizationSubstitutionProposal(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    item_id: UUID
    item_name: str
    category_id: UUID
    category_name: str
    quantity: int = Field(ge=1)
    current_product_id: UUID | None = None
    current_variant_id: UUID | None = None
    current_unit_price: Decimal
    current_line_estimate: Decimal
    proposed_product_id: UUID
    proposed_product_slug: str
    proposed_product_name: str
    proposed_variant_id: UUID
    proposed_variant_name: str
    proposed_offer_id: UUID
    proposed_retailer_name: str
    proposed_unit_price: Decimal
    proposed_line_estimate: Decimal
    potential_savings: Decimal
    potential_savings_percentage: Decimal | None = None
    alternative_kind: AlternativeKind
    price_freshness: FreshnessState
    availability_status: AvailabilityStatus
    availability_freshness: FreshnessState
    compatibility_score: Decimal = Field(ge=Decimal("0"), le=Decimal("1"))
    evidence_coverage: Decimal = Field(ge=Decimal("0"), le=Decimal("1"))
    explanations: list[AlternativeExplanation] = Field(default_factory=list)
    reason_summary: str
    image: PublicMediaAsset | None = None
    requires_dimension_verification: bool = True
    requires_price_confirmation: bool = False


class OptimizationCategoryImpact(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    category_id: UUID
    category_name: str
    allocated_amount: Decimal
    current_projected_expenditure: Decimal
    proposed_projected_expenditure: Decimal
    potential_savings: Decimal
    current_over_allocation: Decimal
    proposed_over_allocation: Decimal
    remaining_after_optimization: Decimal


class OptimizationPreviewResponse(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    budget_plan_id: UUID
    session_version: int = Field(ge=1)
    currency: SupportedCurrency
    policy_version: str = BUDGET_OPTIMIZATION_POLICY_VERSION
    optimizable_item_count: int = Field(ge=0)
    locked_item_skipped_count: int = Field(ge=0)
    purchased_item_skipped_count: int = Field(ge=0)
    unpriced_item_count: int = Field(ge=0)
    is_projection_complete: bool
    current_projected_expenditure: Decimal
    proposed_projected_expenditure: Decimal
    potential_total_savings: Decimal
    current_remaining_budget: Decimal
    proposed_remaining_budget: Decimal
    current_remaining_after_contingency: Decimal
    proposed_remaining_after_contingency: Decimal
    high_expenditure_items: list[UUID] = Field(default_factory=list)
    over_allocated_categories: list[UUID] = Field(default_factory=list)
    substitutions: list[OptimizationSubstitutionProposal] = Field(default_factory=list)
    category_impacts: list[OptimizationCategoryImpact] = Field(default_factory=list)
    missing_price_warnings: list[str] = Field(default_factory=list)
    compatibility_limitations: list[str] = Field(default_factory=list)
    algorithm_note: str = OPTIMIZATION_ALGORITHM_NOTE
    read_only: bool = True
    paid_ai_triggered: bool = False
    visual_design_modified: bool = False


class OptimizationApplySelection(BaseModel):
    model_config = ConfigDict(extra="forbid")

    item_id: UUID
    product_id: UUID
    variant_id: UUID
    retailer_offer_id: UUID


class OptimizationApplyRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expected_version: int = Field(ge=1)
    substitutions: list[OptimizationApplySelection] = Field(
        min_length=1, max_length=MAX_OPTIMIZATION_ITEMS
    )
    confirm_apply: Literal[True]


class OptimizationApplyResponse(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    budget_plan_id: UUID
    session_version: int = Field(ge=1)
    applied_count: int = Field(ge=0)
    applied_item_ids: list[UUID] = Field(default_factory=list)
    replaced_items: list[BudgetItemResponse] = Field(default_factory=list)
    potential_total_savings: Decimal
    summary: BudgetSummaryResponse
    paid_ai_triggered: bool = False
    visual_design_modified: bool = False
    notice: str = (
        "Confirmed budget substitutions applied atomically using verified catalogue offers. "
        "Your AI-generated room image was not modified."
    )


class AlternativeQueryFilters(BaseModel):
    model_config = ConfigDict(extra="forbid")

    mode: RecommendationMode = "best_overall"
    max_item_price: OptionalStrictMoney = None
    desired_savings: OptionalStrictMoney = None
    max_spending_limit: OptionalStrictMoney = None
    only_lower_price: bool = False
    include_same_product_variants: bool = True
    preferred_style_slugs: list[str] = Field(default_factory=list, max_length=8)
    offset: int = Field(default=0, ge=0)
    limit: int = Field(default=DEFAULT_ALTERNATIVES_LIMIT, ge=1, le=MAX_ALTERNATIVES_LIMIT)


__all__ = [
    "BUDGET_ALTERNATIVE_POLICY_VERSION",
    "BUDGET_OPTIMIZATION_POLICY_VERSION",
    "DEFAULT_ALTERNATIVES_LIMIT",
    "DEFAULT_RANKING_WEIGHTS",
    "MAX_ALTERNATIVES_LIMIT",
    "MAX_CANDIDATES_PER_ITEM",
    "MAX_OPTIMIZATION_ITEMS",
    "OPTIMIZATION_ALGORITHM_NOTE",
    "SCORE_DISCLOSURE_NOTE",
    "AlternativeApplyRequest",
    "AlternativeApplyResponse",
    "AlternativeBudgetImpact",
    "AlternativeExplanation",
    "AlternativeKind",
    "AlternativePreviewRequest",
    "AlternativePreviewResponse",
    "AlternativeQueryFilters",
    "BudgetAlternativeCandidate",
    "BudgetAlternativesResponse",
    "ExplanationFactor",
    "OptimizationApplyRequest",
    "OptimizationApplyResponse",
    "OptimizationApplySelection",
    "OptimizationCategoryImpact",
    "OptimizationPreviewRequest",
    "OptimizationPreviewResponse",
    "OptimizationSubstitutionProposal",
    "RecommendationMode",
    "StrictMoney",
]
