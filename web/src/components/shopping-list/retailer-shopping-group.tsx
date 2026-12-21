"use client";

import { formatBudgetMoney } from "@/types/budget";
import type { RetailerGroupSummary } from "@/types/shopping-list";

export interface RetailerShoppingGroupProps {
  readonly groups: ReadonlyArray<RetailerGroupSummary>;
}

export function RetailerShoppingGroup({ groups }: RetailerShoppingGroupProps) {
  if (groups.length === 0) return null;

  return (
    <section
      aria-label="Retailer subtotals"
      className="space-y-2 rounded-2xl border border-border bg-surface p-4 text-xs"
    >
      <h2 className="type-label text-muted-foreground">Retailer Subtotals (Remaining Planned)</h2>
      <ul className="divide-y divide-border">
        {groups.map((g) => (
          <li key={g.retailer_name} className="flex flex-wrap items-center justify-between gap-2 py-2">
            <span className="font-medium text-foreground">
              {g.retailer_name} ({g.item_count})
            </span>
            <span className="tabular-nums text-foreground">
              {g.has_unpriced_items
                ? "Incomplete pricing"
                : formatBudgetMoney(g.estimated_remaining_subtotal, g.currency)}
            </span>
          </li>
        ))}
      </ul>
      <p className="text-[11px] text-muted-foreground">
        Purchases happen directly on verified external retailer websites — Ruumivo does not process orders or payments.
      </p>
    </section>
  );
}
