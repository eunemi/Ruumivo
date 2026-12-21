/**
 * Strict readonly TypeScript contracts mirroring `api/app/schemas/wishlists.py` (PART 14.9).
 * Monetary strings come directly from server-side Decimal/NUMERIC(14,2) outputs —
 * never fabricated or stored in browser storage.
 */
import type { BudgetCurrency, BudgetItemResponse, BudgetSummaryResponse, PriceFreshness } from "@/types/budget";
import type { AvailabilityStatus } from "@/types/budget-alternatives";

export type WishlistItemPriority = "normal" | "high" | "low";
export type WishlistPriceStatus =
  | "decreased"
  | "increased"
  | "unchanged"
  | "comparison_unavailable"
  | "confirmation_required";
export type WishlistComparisonBasis =
  | "retailer_offer"
  | "lowest_eligible_catalogue"
  | "unavailable";
export type WishlistSort =
  | "recently_saved"
  | "oldest_saved"
  | "product_name"
  | "price_asc"
  | "price_desc";

export interface WishlistResponse {
  readonly id: string;
  readonly user_id: string;
  readonly name: string;
  readonly description: string | null;
  readonly room_id: string | null;
  readonly room_name: string | null;
  readonly is_default: boolean;
  readonly item_count: number;
  readonly created_at: string;
  readonly updated_at: string;
}

export interface WishlistPriceComparison {
  readonly saved_price: string | null;
  readonly saved_currency: BudgetCurrency | null;
  readonly saved_observed_at: string | null;
  readonly current_price: string | null;
  readonly current_currency: BudgetCurrency | null;
  readonly current_observed_at: string | null;
  readonly price_freshness: PriceFreshness;
  readonly comparison_basis: WishlistComparisonBasis;
  readonly price_status: WishlistPriceStatus;
  readonly price_delta: string | null;
  readonly price_delta_percentage: string | null;
  readonly explanation: string;
}

export interface WishlistItemMedia {
  readonly alt_text: string;
  readonly thumbnail_url?: string | null;
  readonly card_url?: string | null;
  readonly full_url: string;
}

export interface WishlistItemResponse {
  readonly id: string;
  readonly wishlist_id: string;
  readonly product_id: string;
  readonly variant_id: string | null;
  readonly preferred_retailer_offer_id: string | null;
  readonly source_design_revision_id: string | null;
  readonly priority: WishlistItemPriority;
  readonly notes: string | null;
  readonly is_available_in_catalogue: boolean;
  readonly unavailable_reason: string | null;
  readonly product_slug: string | null;
  readonly product_name: string;
  readonly variant_name: string | null;
  readonly brand_name: string | null;
  readonly category_id: string | null;
  readonly category_name: string | null;
  readonly retailer_name: string | null;
  readonly image: WishlistItemMedia | null;
  readonly availability_status: AvailabilityStatus;
  readonly availability_freshness: PriceFreshness;
  readonly price_comparison: WishlistPriceComparison;
  readonly created_at: string;
  readonly updated_at: string;
}

export interface PaginatedWishlistItemsResponse {
  readonly wishlist: WishlistResponse;
  readonly total_count: number;
  readonly offset: number;
  readonly limit: number;
  readonly has_more: boolean;
  readonly items: ReadonlyArray<WishlistItemResponse>;
  readonly paid_ai_triggered: boolean;
}

export interface WishlistMembershipEntry {
  readonly product_id: string;
  readonly variant_id: string | null;
  readonly is_saved: boolean;
  readonly is_in_favorites: boolean;
  readonly wishlist_ids: ReadonlyArray<string>;
  readonly favorite_item_id: string | null;
}

export interface WishlistMembershipBatchResponse {
  readonly default_wishlist_id: string;
  readonly entries: ReadonlyArray<WishlistMembershipEntry>;
  readonly paid_ai_triggered: boolean;
}

export interface WishlistBudgetPreviewResponse {
  readonly wishlist_item_id: string;
  readonly budget_plan_id: string;
  readonly session_version: number;
  readonly product_id: string;
  readonly variant_id: string;
  readonly retailer_offer_id: string;
  readonly item_name: string;
  readonly quantity: number;
  readonly currency: BudgetCurrency;
  readonly unit_price: string;
  readonly estimated_line_cost: string;
  readonly current_projected_expenditure: string;
  readonly projected_expenditure_after_add: string;
  readonly projected_remaining_budget: string;
  readonly projected_category_expenditure: string;
  readonly category_allocation: string;
  readonly projected_category_remaining: string;
  readonly exceeds_category_allocation: boolean;
  readonly exceeds_room_budget: boolean;
  readonly is_projection_complete: boolean;
  readonly already_in_budget: boolean;
  readonly warnings: ReadonlyArray<string>;
  readonly paid_ai_triggered: boolean;
  readonly visual_design_modified: boolean;
}

export interface WishlistAddToBudgetResponse {
  readonly wishlist_item_id: string;
  readonly budget_plan_id: string;
  readonly session_version: number;
  readonly added_item: BudgetItemResponse;
  readonly summary: BudgetSummaryResponse;
  readonly paid_ai_triggered: boolean;
  readonly visual_design_modified: boolean;
  readonly notice: string;
}

export function buildWishlistMembershipKey(
  productId: string,
  variantId?: string | null,
): string {
  return `${productId}:${variantId ?? "none"}`;
}
