"use client";

import { PotentialSavingsIndicator } from "@/components/budget/potential-savings-indicator";
import { formatBudgetMoney } from "@/types/budget";
import type { OfferChangePreviewResponse } from "@/types/retailer-comparison";

export interface BudgetImpactPreviewProps {
  readonly preview: OfferChangePreviewResponse;
}

export function BudgetImpactPreview({ preview }: BudgetImpactPreviewProps) {
  const c = preview.currency;
  return (
    <div className="space-y-2 rounded-xl border border-border bg-background/60 p-3 text-xs tabular-nums">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <span className="font-semibold text-foreground">
          {preview.proposed_retailer_name} — remaining qty {preview.remaining_quantity}
        </span>
        <PotentialSavingsIndicator
          currency={c}
          potentialSavings={preview.potential_savings}
          savingsPercentage={preview.potential_savings_percentage}
        />
      </div>
      <dl className="grid grid-cols-2 gap-2 sm:grid-cols-3">
        <div>
          <dt className="text-muted-foreground">Current remaining</dt>
          <dd className="font-medium text-foreground">
            {formatBudgetMoney(preview.current_remaining_subtotal, c)}
          </dd>
        </div>
        <div>
          <dt className="text-muted-foreground">Proposed remaining</dt>
          <dd className="font-medium text-foreground">
            {formatBudgetMoney(preview.proposed_remaining_subtotal, c)}
          </dd>
        </div>
        {preview.projected_remaining_budget_after !== null ? (
          <div>
            <dt className="text-muted-foreground">Room budget left</dt>
            <dd className="font-medium text-foreground">
              {formatBudgetMoney(preview.projected_remaining_budget_after, c)}
            </dd>
          </div>
        ) : null}
      </dl>
      {preview.warnings.length > 0 ? (
        <ul className="space-y-0.5 text-[11px] text-warning">
          {preview.warnings.map((w, i) => (
            <li key={i}>• {w}</li>
          ))}
        </ul>
      ) : null}
    </div>
  );
}
