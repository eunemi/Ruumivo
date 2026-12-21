"use client";

import { Badge } from "@/components/ui";
import type { BudgetWarning } from "@/types/budget";

export interface BudgetWarningPanelProps {
  readonly warnings: ReadonlyArray<BudgetWarning>;
}

export function BudgetWarningPanel({ warnings }: BudgetWarningPanelProps) {
  if (warnings.length === 0) {
    return (
      <div className="rounded-xl border border-border bg-background/60 p-4 text-xs text-muted-foreground">
        No active budget warnings.
      </div>
    );
  }

  return (
    <section aria-labelledby="budget-warnings-heading" className="space-y-2 rounded-xl border border-border bg-surface p-4">
      <h3 id="budget-warnings-heading" className="type-label text-foreground">
        Budget Insights &amp; Warnings ({warnings.length})
      </h3>
      <ul className="space-y-2">
        {warnings.map((w, idx) => (
          <li
            key={`${w.code}-${w.item_id ?? w.category_id ?? idx}`}
            className="flex flex-wrap items-start gap-2 rounded-lg border border-border bg-background/60 p-2.5 text-xs"
          >
            <Badge
              variant={
                w.severity === "error" || w.severity === "warning" ? "warning" : "neutral"
              }
            >
              {w.severity.toUpperCase()}
            </Badge>
            <span className="flex-1 text-foreground">{w.message}</span>
          </li>
        ))}
      </ul>
    </section>
  );
}
