"use client";

import { BudgetOverviewCard } from "@/components/budget/budget-overview-card";
import { BudgetUtilizationChart } from "@/components/budget/budget-utilization-chart";
import { BudgetWarningPanel } from "@/components/budget/budget-warning-panel";
import { CategoryBudgetCard } from "@/components/budget/category-budget-card";
import type { BudgetSummaryResponse } from "@/types/budget";

export interface BudgetSummaryPanelProps {
  readonly summary: BudgetSummaryResponse;
}

export function BudgetSummaryPanel({ summary }: BudgetSummaryPanelProps) {
  return (
    <div className="space-y-4">
      <BudgetOverviewCard summary={summary} />
      <BudgetUtilizationChart summary={summary} />
      <BudgetWarningPanel warnings={summary.warnings} />
      {summary.categories.length > 0 ? (
        <section aria-labelledby="category-breakdown-heading" className="space-y-2.5">
          <h3 id="category-breakdown-heading" className="type-label text-foreground">
            Category Breakdown
          </h3>
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-3">
            {summary.categories.map((cat) => (
              <CategoryBudgetCard
                key={cat.category_id}
                category={cat}
                currency={summary.currency}
              />
            ))}
          </div>
        </section>
      ) : null}
    </div>
  );
}
