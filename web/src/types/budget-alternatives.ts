/**
 * Strict readonly TypeScript contracts mirroring `api/app/schemas/budget_alternatives.py` (PART 14.8).
 * Monetary strings come directly from server-side Decimal/NUMERIC(14,2) outputs —
 * client code formats them safely and never fabricates prices, savings, or AI scores.
 */
import type {
  BudgetCurrency,
  BudgetItemResponse,
  BudgetSummaryResponse,
  PriceFreshness,
} from "@/types/budget";

export type RecommendationMode =
  | "best_overall"
  | "lowest_price"
  | "closest_style"
  | "similar_material"
  | "within_category_budget"
  | "within_room_budget";

export type AlternativeKind = "different_product" | "alternative_variant";

export type AvailabilityStatus =
  | "in_stock"
  | "out_of_stock"
  | "preorder"
  | "discontinued"
  | "unknown";

export interface AlternativeExplanation {
  readonly factor: string;
  readonly status: "matched" | "partial" | "missing" | "warning";
  readonly detail: string;
}

export interface AlternativeBudgetImpact {
  readonly quantity: number;
  readonly current_unit_price: string | null;
  readonly current_line_estimate: string | null;
  readonly alternative_unit_price: string;
  readonly alternative_line_estimate: string;
  readonly potential_savings: string | null;
  readonly potential_savings_percentage: string | null;
  readonly savings_kind: "potential_savings";
  readonly current_projected_expenditure: string;
  readonly projected_expenditure_after_replacement: string;
  readonly projected_remaining_budget: string;
  readonly projected_remaining_after_contingency: string;
  readonly current_category_projected: string;
  readonly projected_category_expenditure: string;
  readonly category_allocation: string;
  readonly projected_category_remaining: string;
  readonly fits_category_allocation: boolean | null;
  readonly fits_room_budget: boolean;
  readonly fits_spendable_after_contingency: boolean;
  readonly is_projection_complete: boolean;
  readonly completeness_note: string | null;
}

export interface AlternativeMediaAsset {
  readonly alt_text: string;
  readonly thumbnail_url?: string | null;
  readonly card_url?: string | null;
  readonly full_url: string;
}

export interface BudgetAlternativeCandidate {
  readonly product_id: string;
  readonly product_slug: string;
  readonly product_name: string;
  readonly category: { readonly id: string; readonly slug: string; readonly name: string };
  readonly brand: { readonly id: string; readonly slug: string; readonly name: string } | null;
  readonly variant_id: string;
  readonly variant_name: string;
  readonly color_name: string | null;
  readonly width_mm: number | null;
  readonly depth_mm: number | null;
  readonly height_mm: number | null;
  readonly retailer_offer_id: string;
  readonly retailer_name: string;
  readonly retailer_url_verified: boolean;
  readonly product_url: string;
  readonly image: AlternativeMediaAsset | null;
  readonly alternative_kind: AlternativeKind;
  readonly currency: BudgetCurrency;
  readonly unit_price: string;
  readonly price_observed_at: string | null;
  readonly price_freshness: PriceFreshness;
  readonly availability_status: AvailabilityStatus;
  readonly availability_freshness: PriceFreshness;
  readonly ranking_policy_version: string;
  readonly base_matching_policy_version: string;
  readonly compatibility_score: string;
  readonly evidence_coverage: string;
  readonly affordability_score: string;
  readonly rank_score: string;
  readonly explanations: ReadonlyArray<AlternativeExplanation>;
  readonly budget_impact: AlternativeBudgetImpact;
  readonly rank: number;
  readonly requires_dimension_verification: boolean;
  readonly requires_price_confirmation: boolean;
  readonly disclaimers: ReadonlyArray<string>;
}

export interface BudgetAlternativesResponse {
  readonly budget_plan_id: string;
  readonly budget_item_id: string;
  readonly session_version: number;
  readonly currency: BudgetCurrency;
  readonly mode: RecommendationMode;
  readonly ranking_policy_version: string;
  readonly total_candidates_evaluated: number;
  readonly eligible_alternative_count: number;
  readonly offset: number;
  readonly limit: number;
  readonly has_more: boolean;
  readonly is_projection_complete: boolean;
  readonly current_item: BudgetItemResponse;
  readonly items: ReadonlyArray<BudgetAlternativeCandidate>;
  readonly no_match_reason: string | null;
  readonly score_note: string;
  readonly paid_ai_triggered: boolean;
  readonly visual_design_modified: boolean;
}

export interface AlternativePreviewResponse {
  readonly budget_plan_id: string;
  readonly budget_item_id: string;
  readonly session_version: number;
  readonly currency: BudgetCurrency;
  readonly candidate: BudgetAlternativeCandidate;
  readonly warnings: ReadonlyArray<string>;
  readonly score_note: string;
  readonly paid_ai_triggered: boolean;
  readonly visual_design_modified: boolean;
}

export interface AlternativeApplyResponse {
  readonly budget_plan_id: string;
  readonly session_version: number;
  readonly replaced_item: BudgetItemResponse;
  readonly previous_unit_price: string | null;
  readonly new_unit_price: string;
  readonly potential_savings: string | null;
  readonly summary: BudgetSummaryResponse;
  readonly paid_ai_triggered: boolean;
  readonly visual_design_modified: boolean;
  readonly notice: string;
}

export interface OptimizationSubstitutionProposal {
  readonly item_id: string;
  readonly item_name: string;
  readonly category_id: string;
  readonly category_name: string;
  readonly quantity: number;
  readonly current_product_id: string | null;
  readonly current_variant_id: string | null;
  readonly current_unit_price: string;
  readonly current_line_estimate: string;
  readonly proposed_product_id: string;
  readonly proposed_product_slug: string;
  readonly proposed_product_name: string;
  readonly proposed_variant_id: string;
  readonly proposed_variant_name: string;
  readonly proposed_offer_id: string;
  readonly proposed_retailer_name: string;
  readonly proposed_unit_price: string;
  readonly proposed_line_estimate: string;
  readonly potential_savings: string;
  readonly potential_savings_percentage: string | null;
  readonly alternative_kind: AlternativeKind;
  readonly price_freshness: PriceFreshness;
  readonly availability_status: AvailabilityStatus;
  readonly availability_freshness: PriceFreshness;
  readonly compatibility_score: string;
  readonly evidence_coverage: string;
  readonly explanations: ReadonlyArray<AlternativeExplanation>;
  readonly reason_summary: string;
  readonly image: AlternativeMediaAsset | null;
  readonly requires_dimension_verification: boolean;
  readonly requires_price_confirmation: boolean;
}

export interface OptimizationCategoryImpact {
  readonly category_id: string;
  readonly category_name: string;
  readonly allocated_amount: string;
  readonly current_projected_expenditure: string;
  readonly proposed_projected_expenditure: string;
  readonly potential_savings: string;
  readonly current_over_allocation: string;
  readonly proposed_over_allocation: string;
  readonly remaining_after_optimization: string;
}

export interface OptimizationPreviewResponse {
  readonly budget_plan_id: string;
  readonly session_version: number;
  readonly currency: BudgetCurrency;
  readonly policy_version: string;
  readonly optimizable_item_count: number;
  readonly locked_item_skipped_count: number;
  readonly purchased_item_skipped_count: number;
  readonly unpriced_item_count: number;
  readonly is_projection_complete: boolean;
  readonly current_projected_expenditure: string;
  readonly proposed_projected_expenditure: string;
  readonly potential_total_savings: string;
  readonly current_remaining_budget: string;
  readonly proposed_remaining_budget: string;
  readonly current_remaining_after_contingency: string;
  readonly proposed_remaining_after_contingency: string;
  readonly high_expenditure_items: ReadonlyArray<string>;
  readonly over_allocated_categories: ReadonlyArray<string>;
  readonly substitutions: ReadonlyArray<OptimizationSubstitutionProposal>;
  readonly category_impacts: ReadonlyArray<OptimizationCategoryImpact>;
  readonly missing_price_warnings: ReadonlyArray<string>;
  readonly compatibility_limitations: ReadonlyArray<string>;
  readonly algorithm_note: string;
  readonly read_only: boolean;
  readonly paid_ai_triggered: boolean;
  readonly visual_design_modified: boolean;
}

export const RECOMMENDATION_MODE_OPTIONS: ReadonlyArray<{
  readonly value: RecommendationMode;
  readonly label: string;
}> = [
  { value: "best_overall", label: "Best overall alternative" },
  { value: "lowest_price", label: "Lowest eligible price" },
  { value: "closest_style", label: "Closest supported style" },
  { value: "similar_material", label: "Similar material" },
  { value: "within_category_budget", label: "Within category budget" },
  { value: "within_room_budget", label: "Within overall room budget" },
];
