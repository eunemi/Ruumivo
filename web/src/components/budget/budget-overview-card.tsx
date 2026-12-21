"use client";

import { Badge } from "@/components/ui";
import {
  formatBudgetMoney,
  getHealthBadgeVariant,
  getHealthStatusLabel,
  type BudgetSummaryResponse,
} from "@/types/budget";

export interface BudgetOverviewCardProps {
  readonly summary: BudgetSummaryResponse;
}

/**
 * Editorial KPI summary displaying authoritative server-calculated Decimal totals (PART 14.7).
 * Never treats incomplete pricing as "Within budget".
 */
export function BudgetOverviewCard({ summary }: BudgetOverviewCardProps) {
  const { currency } = summary;
  const stats = [
    { label: "Total Budget", value: formatBudgetMoney(summary.total_budget, currency) },
    {
      label: summary.is_projection_complete
        ? "Projected Expenditure"
        : "Known Projected Subtotal (Incomplete)",
      value: formatBudgetMoney(summary.projected_total_expenditure, currency),
    },
    { label: "Confirmed Purchases", value: formatBudgetMoney(summary.confirmed_purchase_subtotal, currency) },
    { label: "Remaining Budget", value: formatBudgetMoney(summary.remaining_budget, currency) },
    { label: "Contingency Reserve", value: formatBudgetMoney(summary.contingency_amount, currency) },
    {
      label: "Budget Utilization",
      value:
        summary.budget_utilization_percentage !== null
          ? `${summary.budget_utilization_percentage}%`
          : "N/A (zero budget)",
    },
  ];

  return (
    <section
      aria-labelledby="budget-overview-heading"
      className="space-y-4 rounded-2xl border border-border bg-surface p-5"
    >
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-border pb-3">
        <div>
          <p className="type-caption text-primary">Server-Calculated Totals ({currency})</p>
          <h2 id="budget-overview-heading" className="type-h4 text-foreground">
            Budget Overview
          </h2>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <Badge variant={getHealthBadgeVariant(summary.status_indicator)}>
            {getHealthStatusLabel(summary.status_indicator)}
          </Badge>
          <Badge variant="neutral">v{summary.version}</Badge>
        </div>
      </div>

      <dl className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-3">
        {stats.map((s) => (
          <div key={s.label} className="rounded-xl border border-border bg-background/60 p-3.5">
            <dt className="type-caption text-muted-foreground">{s.label}</dt>
            <dd className="mt-1 font-sans text-lg font-semibold tabular-nums text-foreground">
              {s.value}
            </dd>
          </div>
        ))}
      </dl>

      {!summary.is_projection_complete ? (
        <p className="type-caption text-warning">
          {summary.unpriced_item_count} active item(s) lack a price. Totals reflect
          the known subtotal only — do not treat this furnishing plan as within budget
          until all active items are priced.
        </p>
      ) : null}
    </section>
  );
}
