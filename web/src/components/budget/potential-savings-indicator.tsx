"use client";

import { Badge } from "@/components/ui";
import { formatBudgetMoney, type BudgetCurrency } from "@/types/budget";

export interface PotentialSavingsIndicatorProps {
  readonly currency: BudgetCurrency;
  readonly potentialSavings: string | null;
  readonly savingsPercentage?: string | null;
  readonly isProjectionComplete?: boolean;
}

/**
 * Displays potential (unconfirmed) savings strictly from server-side Decimal outputs.
 * Never labels unconfirmed estimates as confirmed purchase savings or invents % when baseline is zero/unknown.
 */
export function PotentialSavingsIndicator({
  currency,
  potentialSavings,
  savingsPercentage = null,
  isProjectionComplete = true,
}: PotentialSavingsIndicatorProps) {
  if (potentialSavings === null) {
    return (
      <Badge variant="neutral">Baseline price unknown — savings unavailable</Badge>
    );
  }
  const num = Number(potentialSavings);
  if (!Number.isFinite(num)) {
    return <Badge variant="neutral">Savings unavailable</Badge>;
  }
  if (num > 0) {
    return (
      <div className="flex flex-wrap items-center gap-1.5">
        <Badge variant="success" className="tabular-nums">
          Potential savings: {formatBudgetMoney(potentialSavings, currency)}
          {savingsPercentage ? ` (${savingsPercentage}%)` : ""}
        </Badge>
        {!isProjectionComplete ? (
          <Badge variant="warning">Incomplete baseline</Badge>
        ) : null}
      </div>
    );
  }
  if (num === 0) {
    return <Badge variant="neutral">Same recorded price</Badge>;
  }
  return (
    <Badge variant="warning" className="tabular-nums">
      +{formatBudgetMoney(String(Math.abs(num).toFixed(2)), currency)} higher estimate
    </Badge>
  );
}
