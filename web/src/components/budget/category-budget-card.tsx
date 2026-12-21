"use client";

import { Badge } from "@/components/ui";
import {
  formatBudgetMoney,
  getHealthBadgeVariant,
  getHealthStatusLabel,
  type BudgetCurrency,
  type CategoryBudgetSummary,
} from "@/types/budget";

export interface CategoryBudgetCardProps {
  readonly category: CategoryBudgetSummary;
  readonly currency: BudgetCurrency;
}

export function CategoryBudgetCard({ category, currency }: CategoryBudgetCardProps) {
  return (
    <article className="space-y-2 rounded-xl border border-border bg-surface p-3.5">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h4 className="font-sans text-sm font-semibold text-foreground">
          {category.category_name}
        </h4>
        <Badge variant={getHealthBadgeVariant(category.status_indicator)}>
          {getHealthStatusLabel(category.status_indicator)}
        </Badge>
      </div>
      <dl className="grid grid-cols-2 gap-2 text-xs tabular-nums">
        <div>
          <dt className="text-muted-foreground">Allocated</dt>
          <dd className="font-medium text-foreground">
            {formatBudgetMoney(category.allocated_amount, currency)}
          </dd>
        </div>
        <div>
          <dt className="text-muted-foreground">Projected</dt>
          <dd className="font-medium text-foreground">
            {formatBudgetMoney(category.projected_expenditure, currency)}
          </dd>
        </div>
        <div>
          <dt className="text-muted-foreground">Remaining</dt>
          <dd className="font-medium text-foreground">
            {formatBudgetMoney(category.remaining_allocation, currency)}
          </dd>
        </div>
        <div>
          <dt className="text-muted-foreground">Items / Unpriced</dt>
          <dd className="font-medium text-foreground">
            {category.item_count} / {category.unpriced_item_count}
          </dd>
        </div>
      </dl>
    </article>
  );
}
