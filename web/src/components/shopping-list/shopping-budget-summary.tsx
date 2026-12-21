"use client";

import { formatBudgetMoney } from "@/types/budget";
import type { ShoppingListSummaryResponse } from "@/types/shopping-list";

export interface ShoppingBudgetSummaryProps {
  readonly summary: ShoppingListSummaryResponse;
}

export function ShoppingBudgetSummary({ summary }: ShoppingBudgetSummaryProps) {
  const c = summary.currency;
  return (
    <section
      aria-label="Shopping expenditure and room budget summary"
      className="grid gap-3 rounded-2xl border border-border bg-surface p-4 text-xs sm:grid-cols-2 lg:grid-cols-4"
    >
      <div>
        <p className="text-muted-foreground">Confirmed purchases</p>
        <p className="mt-0.5 tabular-nums text-base font-semibold text-foreground">
          {formatBudgetMoney(summary.confirmed_purchase_expenditure, c)}
        </p>
      </div>
      <div>
        <p className="text-muted-foreground">Estimated remaining</p>
        <p className="mt-0.5 tabular-nums text-base font-semibold text-foreground">
          {formatBudgetMoney(summary.estimated_remaining_expenditure, c)}
          {!summary.is_projection_complete ? " *" : ""}
        </p>
      </div>
      <div>
        <p className="text-muted-foreground">Projected total spend</p>
        <p className="mt-0.5 tabular-nums text-base font-semibold text-foreground">
          {formatBudgetMoney(summary.projected_total_expenditure, c)}
        </p>
      </div>
      <div>
        <p className="text-muted-foreground">Remaining room budget</p>
        <p className="mt-0.5 tabular-nums text-base font-semibold text-foreground">
          {summary.remaining_room_budget !== null
            ? formatBudgetMoney(summary.remaining_room_budget, c)
            : "Not linked"}
        </p>
      </div>
    </section>
  );
}
