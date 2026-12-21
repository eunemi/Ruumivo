/**
 * Strict readonly TypeScript contracts mirroring `api/app/schemas/retailer_comparison.py` (PART 14.11).
 * Never fabricates retailers, prices, shipping charges, or historical price observations.
 */
import type { BudgetCurrency, PriceFreshness } from "@/types/budget";
import type { AvailabilityStatus } from "@/types/budget-alternatives";

export type ProductCondition = "new" | "open_box" | "refurbished" | "floor_model" | "used";
export type PricingBasis = "unit" | "set" | "pair" | "bundle";
export type RetailerComparisonSort =
  | "lowest_recorded_price"
  | "lowest_delivered_total"
  | "most_recently_observed"
  | "fresh_in_stock"
  | "retailer_name";

export interface OfferCommercialTerms {
  readonly package_quantity: number | null;
  readonly product_condition: ProductCondition | null;
  readonly pricing_basis: PricingBasis | null;
  readonly tax_included: boolean | null;
  readonly delivery_included: boolean | null;
  readonly installation_included: boolean | null;
  readonly shipping_charge: string | null;
  readonly mandatory_additional_charge: string | null;
}

export interface ComparedRetailerOffer {
  readonly offer_id: string;
  readonly product_id: string;
  readonly variant_id: string;
  readonly retailer_id: string;
  readonly retailer_name: string;
  readonly retailer_logo_url: string | null;
  readonly product_url: string;
  readonly retailer_url_verified: boolean;
  readonly currency: BudgetCurrency;
  readonly recorded_unit_price: string;
  readonly reference_price: string | null;
  readonly requested_quantity: number;
  readonly known_offer_subtotal: string;
  readonly known_additional_charges: string | null;
  readonly comparable_delivered_total: string | null;
  readonly delivered_total_unavailable_reason: string | null;
  readonly availability_status: AvailabilityStatus;
  readonly price_freshness: PriceFreshness;
  readonly availability_freshness: PriceFreshness;
  readonly price_observed_at: string | null;
  readonly availability_observed_at: string | null;
  readonly commercial_terms: OfferCommercialTerms;
  readonly is_comparable_to_baseline: boolean;
  readonly incomparability_reasons: ReadonlyArray<string>;
  readonly has_unknown_commercial_terms: boolean;
  readonly is_lowest_recorded_price: boolean;
  readonly potential_savings_vs_baseline: string | null;
  readonly potential_savings_percentage: string | null;
  readonly savings_basis: "delivered_total" | "product_subtotal" | "unavailable";
  readonly warnings: ReadonlyArray<string>;
}

export interface VariantPriceComparisonResponse {
  readonly product_id: string;
  readonly product_slug: string;
  readonly product_name: string;
  readonly variant_id: string;
  readonly variant_name: string;
  readonly currency: BudgetCurrency;
  readonly requested_quantity: number;
  readonly sort_by: RetailerComparisonSort;
  readonly baseline_offer_id: string | null;
  readonly eligible_offer_count: number;
  readonly comparable_offer_count: number;
  readonly lowest_fresh_recorded_price: string | null;
  readonly lowest_known_delivered_total: string | null;
  readonly offers: ReadonlyArray<ComparedRetailerOffer>;
  readonly excluded_incomparable_count: number;
  readonly scope_disclosure: string;
  readonly paid_ai_triggered: boolean;
}

export interface OfferPriceHistoryPoint {
  readonly observation_id: string;
  readonly observed_at: string;
  readonly recorded_price: string | null;
  readonly observed_reference_price: string | null;
  readonly currency: BudgetCurrency;
  readonly availability_status: AvailabilityStatus;
}

export interface OfferPriceHistoryResponse {
  readonly offer_id: string;
  readonly retailer_name: string;
  readonly currency: BudgetCurrency;
  readonly current_recorded_price: string | null;
  readonly historical_lowest_recorded_price: string | null;
  readonly historical_highest_recorded_price: string | null;
  readonly observation_count: number;
  readonly has_sufficient_history: boolean;
  readonly unavailable_reason: string | null;
  readonly points: ReadonlyArray<OfferPriceHistoryPoint>;
  readonly disclosure: string;
  readonly paid_ai_triggered: boolean;
}

export interface OfferChangePreviewResponse {
  readonly target_kind: "shopping_list_item" | "budget_item";
  readonly target_container_id: string;
  readonly target_item_id: string;
  readonly session_version: number;
  readonly product_id: string;
  readonly variant_id: string;
  readonly currency: BudgetCurrency;
  readonly remaining_quantity: number;
  readonly current_offer_id: string | null;
  readonly current_retailer_name: string | null;
  readonly current_unit_price: string | null;
  readonly current_remaining_subtotal: string | null;
  readonly proposed_offer_id: string;
  readonly proposed_retailer_name: string;
  readonly proposed_unit_price: string;
  readonly proposed_remaining_subtotal: string;
  readonly potential_savings: string | null;
  readonly potential_savings_percentage: string | null;
  readonly projected_budget_before: string | null;
  readonly projected_budget_after: string | null;
  readonly projected_remaining_budget_after: string | null;
  readonly projected_category_after: string | null;
  readonly is_comparable: boolean;
  readonly warnings: ReadonlyArray<string>;
  readonly paid_ai_triggered: boolean;
  readonly visual_design_modified: boolean;
}
