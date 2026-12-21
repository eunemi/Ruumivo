"use client";

import { ShoppingBudgetSummary } from "@/components/shopping-list/shopping-budget-summary";
import { ShoppingProgressIndicator } from "@/components/shopping-list/shopping-progress-indicator";
import type { ShoppingListSummaryResponse } from "@/types/shopping-list";

export interface ShoppingListOverviewProps {
  readonly summary: ShoppingListSummaryResponse;
}

export function ShoppingListOverview({ summary }: ShoppingListOverviewProps) {
  return (
    <div className="space-y-3">
      <ShoppingBudgetSummary summary={summary} />
      <div className="rounded-2xl border border-border bg-surface p-4">
        <ShoppingProgressIndicator
          purchasedQuantity={summary.total_purchased_quantity}
          totalQuantity={summary.total_requested_quantity}
          percentage={summary.purchase_completion_percentage}
        />
      </div>
      {summary.warnings.length > 0 ? (
        <ul
          aria-label="Shopping list warnings"
          className="space-y-1 rounded-xl border border-warning/40 bg-warning-surface p-3 text-xs text-warning"
        >
          {summary.warnings.map((w, i) => (
            <li key={i}>• {w}</li>
          ))}
        </ul>
      ) : null}
    </div>
  );
}
