/**
 * Strict TypeScript contracts mirroring `api/app/schemas/budget.py` (PART 14.7).
 * Monetary strings come directly from server-side Decimal/NUMERIC(14,2) outputs —
 * client code formats them safely and NEVER replaces authoritative server totals.
 */
export type BudgetCurrency = "INR" | "USD" | "EUR" | "GBP" | "AED" | "SGD";
export type BudgetPlanStatus = "active" | "archived";
export type ExpenseStatus = "planned" | "partially_purchased" | "purchased" | "excluded";
export type PriceSource = "catalogue_offer" | "user_estimate" | "user_actual" | "unknown";
export type PriceFreshness = "fresh" | "stale" | "unknown";
export type BudgetHealthStatus =
  | "within_budget"
  | "approaching_budget"
  | "near_limit"
  | "over_budget"
  | "incomplete_pricing"
  | "zero_budget";

export interface BudgetPlanResponse {
  readonly id: string;
  readonly user_id: string;
  readonly project_id: string;
  readonly room_id: string;
  readonly design_revision_id: string | null;
  readonly name: string;
  readonly total_budget: string;
  readonly currency: BudgetCurrency;
  readonly contingency_amount: string;
  readonly status: BudgetPlanStatus;
  readonly version: number;
  readonly created_at: string;
  readonly updated_at: string;
}

export interface BudgetAllocationResponse {
  readonly id: string;
  readonly budget_plan_id: string;
  readonly category_id: string;
  readonly category_name: string;
  readonly allocated_amount: string;
  readonly created_at: string;
  readonly updated_at: string;
}

export interface BudgetItemResponse {
  readonly id: string;
  readonly budget_plan_id: string;
  readonly category_id: string;
  readonly category_name: string;
  readonly product_id: string | null;
  readonly variant_id: string | null;
  readonly retailer_offer_id: string | null;
  readonly recognized_object_id: string | null;
  readonly source_design_revision_id: string | null;
  readonly outdated_design_association: boolean;
  readonly item_name: string;
  readonly quantity: number;
  readonly purchased_quantity?: number;
  readonly estimated_unit_price: string | null;
  readonly actual_unit_price: string | null;
  readonly confirmed_actual_total?: string | null;
  readonly estimated_line_total: string | null;
  readonly actual_line_total: string | null;
  readonly price_observed_at: string | null;
  readonly price_freshness: PriceFreshness;
  readonly price_source: PriceSource;
  readonly expense_status: ExpenseStatus;
  readonly is_locked: boolean;
  readonly created_at: string;
  readonly updated_at: string;
}

export interface PaginatedBudgetItemsResponse {
  readonly budget_plan_id: string;
  readonly session_version: number;
  readonly total_count: number;
  readonly offset: number;
  readonly limit: number;
  readonly has_more: boolean;
  readonly items: ReadonlyArray<BudgetItemResponse>;
}

export interface BudgetWarning {
  readonly code: string;
  readonly severity: "info" | "warning" | "error";
  readonly category_id: string | null;
  readonly item_id: string | null;
  readonly message: string;
}

export interface CategoryBudgetSummary {
  readonly category_id: string;
  readonly category_name: string;
  readonly allocated_amount: string;
  readonly estimated_subtotal: string;
  readonly confirmed_purchase_subtotal: string;
  readonly remaining_planned_subtotal: string;
  readonly projected_expenditure: string;
  readonly remaining_allocation: string;
  readonly utilization_percentage: string | null;
  readonly status_indicator: BudgetHealthStatus;
  readonly unpriced_item_count: number;
  readonly item_count: number;
}

export interface BudgetSummaryResponse {
  readonly budget_plan_id: string;
  readonly version: number;
  readonly currency: BudgetCurrency;
  readonly total_budget: string;
  readonly contingency_amount: string;
  readonly total_allocated: string;
  readonly unallocated_budget: string;
  readonly estimated_item_subtotal: string;
  readonly confirmed_purchase_subtotal: string;
  readonly remaining_planned_expenditure: string;
  readonly projected_total_expenditure: string;
  readonly remaining_budget: string;
  readonly remaining_spendable_after_contingency: string;
  readonly over_budget_amount: string;
  readonly potential_savings: string;
  readonly budget_utilization_percentage: string | null;
  readonly status_indicator: BudgetHealthStatus;
  readonly is_projection_complete: boolean;
  readonly unpriced_item_count: number;
  readonly excluded_item_count: number;
  readonly stale_price_count: number;
  readonly categories: ReadonlyArray<CategoryBudgetSummary>;
  readonly warnings: ReadonlyArray<BudgetWarning>;
  readonly paid_ai_triggered: boolean;
}

export interface PriceRefreshProposal {
  readonly item_id: string;
  readonly item_name: string;
  readonly current_estimated_unit_price: string | null;
  readonly proposed_estimated_unit_price: string | null;
  readonly price_changed: boolean;
  readonly currency: BudgetCurrency;
  readonly offer_freshness: PriceFreshness;
  readonly proposed_observed_at: string | null;
  readonly unavailable_reason: string | null;
}

export interface PriceRefreshResponse {
  readonly budget_plan_id: string;
  readonly applied: boolean;
  readonly session_version: number;
  readonly applied_item_ids: ReadonlyArray<string>;
  readonly proposals: ReadonlyArray<PriceRefreshProposal>;
  readonly paid_ai_triggered: boolean;
}

export function formatBudgetMoney(amount: string | null, currency: BudgetCurrency): string {
  if (amount === null || amount === undefined || amount.trim() === "") {
    return "Price unavailable";
  }
  const num = Number(amount);
  if (!Number.isFinite(num)) {
    return "Price unavailable";
  }
  const locale = currency === "INR" ? "en-IN" : "en-US";
  return new Intl.NumberFormat(locale, {
    style: "currency",
    currency,
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  }).format(num);
}

export function getHealthStatusLabel(status: BudgetHealthStatus): string {
  switch (status) {
    case "within_budget":
      return "Within budget";
    case "approaching_budget":
      return "Approaching budget";
    case "near_limit":
      return "Near budget limit";
    case "over_budget":
      return "Over budget";
    case "incomplete_pricing":
      return "Incomplete pricing";
    case "zero_budget":
      return "Zero budget";
  }
}

export function getHealthBadgeVariant(
  status: BudgetHealthStatus,
): "success" | "warning" | "neutral" {
  switch (status) {
    case "within_budget":
      return "success";
    case "approaching_budget":
    case "near_limit":
    case "over_budget":
    case "incomplete_pricing":
      return "warning";
    case "zero_budget":
      return "neutral";
  }
}
