"use client";

import {
  formatBudgetMoney,
  getHealthStatusLabel,
  type BudgetSummaryResponse,
} from "@/types/budget";

export interface BudgetUtilizationChartProps {
  readonly summary: BudgetSummaryResponse;
}

/**
 * Pure HTML/CSS accessible meter chart (zero third-party chart libraries).
 */
export function BudgetUtilizationChart({ summary }: BudgetUtilizationChartProps) {
  const rawPct =
    summary.budget_utilization_percentage !== null
      ? Number(summary.budget_utilization_percentage)
      : 0;
  const clamped = Number.isFinite(rawPct) ? Math.max(0, Math.min(rawPct, 100)) : 0;
  const isOver = summary.status_indicator === "over_budget";
  const isWarn =
    summary.status_indicator === "approaching_budget" ||
    summary.status_indicator === "near_limit" ||
    summary.status_indicator === "incomplete_pricing";

  return (
    <div className="space-y-2 rounded-xl border border-border bg-surface p-4">
      <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
        <span className="font-semibold text-foreground">Overall Utilization</span>
        <span className="tabular-nums text-muted-foreground">
          {summary.budget_utilization_percentage !== null
            ? `${summary.budget_utilization_percentage}% · ${getHealthStatusLabel(summary.status_indicator)}`
            : "Undefined (total budget is 0.00)"}
        </span>
      </div>

      <div
        role="progressbar"
        aria-label="Room budget utilization"
        aria-valuemin={0}
        aria-valuemax={100}
        aria-valuenow={Math.round(clamped)}
        aria-valuetext={
          summary.budget_utilization_percentage !== null
            ? `${summary.budget_utilization_percentage}% — ${getHealthStatusLabel(summary.status_indicator)}`
            : "Zero budget"
        }
        className="h-3 w-full overflow-hidden rounded-full border border-border bg-secondary/50"
      >
        <div
          style={{ width: `${clamped}%` }}
          className={`h-full transition-all ${
            isOver ? "bg-error" : isWarn ? "bg-warning" : "bg-primary"
          }`}
        />
      </div>

      <div className="flex flex-wrap justify-between gap-2 text-[11px] text-muted-foreground tabular-nums">
        <span>
          Allocated: {formatBudgetMoney(summary.total_allocated, summary.currency)}
        </span>
        <span>
          Unallocated: {formatBudgetMoney(summary.unallocated_budget, summary.currency)}
        </span>
        <span>
          Spendable after contingency:{" "}
          {formatBudgetMoney(summary.remaining_spendable_after_contingency, summary.currency)}
        </span>
      </div>
    </div>
  );
}
