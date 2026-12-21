/**
 * Strict readonly TypeScript contracts mirroring `api/app/schemas/shopping_lists.py` (PART 14.10).
 * Purchase status and purchased_quantity are derived strictly server-side from authoritative records.
 */
import type { BudgetCurrency, PriceFreshness } from "@/types/budget";
import type { AvailabilityStatus } from "@/types/budget-alternatives";

export type ShoppingListStatus = "active" | "completed" | "archived";
export type PurchaseStatus = "planned" | "partially_purchased" | "purchased" | "excluded";
export type ShoppingPriority = "normal" | "high" | "low";

export interface PurchaseRecordResponse {
  readonly id: string;
  readonly shopping_list_item_id: string;
  readonly quantity: number;
  readonly actual_unit_price: string | null;
  readonly additional_cost: string | null;
  readonly recorded_total_cost: string | null;
  readonly purchased_at: string;
  readonly notes: string | null;
  readonly created_at: string;
  readonly updated_at: string;
}

export interface ShoppingListResponse {
  readonly id: string;
  readonly user_id: string;
  readonly room_id: string;
  readonly room_name: string;
  readonly design_revision_id: string | null;
  readonly budget_plan_id: string | null;
  readonly name: string;
  readonly description: string | null;
  readonly currency: BudgetCurrency;
  readonly status: ShoppingListStatus;
  readonly version: number;
  readonly created_at: string;
  readonly updated_at: string;
  readonly archived_at: string | null;
}

export interface ShoppingListItemMedia {
  readonly alt_text: string;
  readonly thumbnail_url?: string | null;
  readonly card_url?: string | null;
  readonly full_url: string;
}

export interface ShoppingListItemResponse {
  readonly id: string;
  readonly shopping_list_id: string;
  readonly product_id: string | null;
  readonly product_slug: string | null;
  readonly variant_id: string | null;
  readonly variant_name: string | null;
  readonly retailer_offer_id: string | null;
  readonly retailer_name: string | null;
  readonly retailer_url: string | null;
  readonly retailer_url_verified: boolean;
  readonly budget_item_id: string | null;
  readonly recognized_object_id: string | null;
  readonly source_design_revision_id: string | null;
  readonly category_id: string | null;
  readonly category_name: string | null;
  readonly item_name: string;
  readonly is_available_in_catalogue: boolean;
  readonly unavailable_reason: string | null;
  readonly image: ShoppingListItemMedia | null;
  readonly quantity: number;
  readonly purchased_quantity: number;
  readonly remaining_quantity: number;
  readonly estimated_unit_price: string | null;
  readonly latest_catalogue_price: string | null;
  readonly estimated_line_total: string | null;
  readonly estimated_remaining_expenditure: string | null;
  readonly confirmed_purchase_expenditure: string;
  readonly has_unknown_purchase_cost: boolean;
  readonly price_observed_at: string | null;
  readonly price_freshness: PriceFreshness;
  readonly availability_status: AvailabilityStatus;
  readonly priority: ShoppingPriority;
  readonly purchase_status: PurchaseStatus;
  readonly notes: string | null;
  readonly purchase_records: ReadonlyArray<PurchaseRecordResponse>;
  readonly created_at: string;
  readonly updated_at: string;
}

export interface PaginatedShoppingListItemsResponse {
  readonly shopping_list: ShoppingListResponse;
  readonly total_count: number;
  readonly offset: number;
  readonly limit: number;
  readonly has_more: boolean;
  readonly items: ReadonlyArray<ShoppingListItemResponse>;
  readonly paid_ai_triggered: boolean;
}

export interface RetailerGroupSummary {
  readonly retailer_name: string;
  readonly item_count: number;
  readonly estimated_remaining_subtotal: string | null;
  readonly currency: BudgetCurrency;
  readonly has_unpriced_items: boolean;
}

export interface ShoppingListSummaryResponse {
  readonly shopping_list_id: string;
  readonly version: number;
  readonly currency: BudgetCurrency;
  readonly total_items: number;
  readonly total_requested_quantity: number;
  readonly total_purchased_quantity: number;
  readonly total_remaining_quantity: number;
  readonly completion_basis: "quantity";
  readonly purchase_completion_percentage: string | null;
  readonly estimated_remaining_expenditure: string;
  readonly confirmed_purchase_expenditure: string;
  readonly projected_total_expenditure: string;
  readonly is_projection_complete: boolean;
  readonly unpriced_remaining_item_count: number;
  readonly unknown_purchase_cost_count: number;
  readonly stale_price_count: number;
  readonly linked_budget_plan_id: string | null;
  readonly remaining_room_budget: string | null;
  readonly retailer_groups: ReadonlyArray<RetailerGroupSummary>;
  readonly warnings: ReadonlyArray<string>;
  readonly paid_ai_triggered: boolean;
}

export interface ShoppingListImportPreviewRow {
  readonly source_kind: "wishlist" | "budget_plan" | "catalogue";
  readonly source_id: string;
  readonly product_id: string | null;
  readonly variant_id: string | null;
  readonly retailer_offer_id: string | null;
  readonly budget_item_id: string | null;
  readonly item_name: string;
  readonly quantity: number;
  readonly estimated_unit_price: string | null;
  readonly eligible: boolean;
  readonly skip_reason: string | null;
}

export interface ShoppingListImportPreviewResponse {
  readonly shopping_list_id: string;
  readonly session_version: number;
  readonly currency: BudgetCurrency;
  readonly rows: ReadonlyArray<ShoppingListImportPreviewRow>;
  readonly paid_ai_triggered: boolean;
}

export function getPurchaseStatusLabel(status: PurchaseStatus): string {
  switch (status) {
    case "planned":
      return "Planned";
    case "partially_purchased":
      return "Partially purchased";
    case "purchased":
      return "Purchased";
    case "excluded":
      return "Excluded";
  }
}
