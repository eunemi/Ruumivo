"use client";

import { useState } from "react";
import { Button } from "@/components/ui";
import {
  formatBudgetMoney,
  type BudgetAllocationResponse,
  type BudgetCurrency,
} from "@/types/budget";

export interface BudgetAllocationEditorProps {
  readonly allocations: ReadonlyArray<BudgetAllocationResponse>;
  readonly currency: BudgetCurrency;
  readonly archived: boolean;
  readonly busy: boolean;
  readonly onSave: (rows: ReadonlyArray<{ category_id: string; allocated_amount: string }>) => void;
}

export function BudgetAllocationEditor({
  allocations,
  currency,
  archived,
  busy,
  onSave,
}: BudgetAllocationEditorProps) {
  const [drafts, setDrafts] = useState<Record<string, string>>(() =>
    Object.fromEntries(allocations.map((a) => [a.category_id, a.allocated_amount])),
  );

  if (allocations.length === 0) {
    return (
      <div className="rounded-xl border border-dashed border-border bg-background/50 p-4 text-xs text-muted-foreground">
        No category allocations configured yet. Create allocations via the connected backend using real catalogue category IDs.
      </div>
    );
  }

  return (
    <section aria-labelledby="alloc-editor-heading" className="space-y-3 rounded-xl border border-border bg-surface p-4">
      <div className="space-y-0.5">
        <h3 id="alloc-editor-heading" className="type-label text-foreground">
          Category Allocations ({currency})
        </h3>
        <p className="type-caption text-muted-foreground">
          Server enforces allocations + contingency &le; total budget. Editable planning suggestions never initiate AI calls.
        </p>
      </div>
      <div className="space-y-2">
        {allocations.map((row) => (
          <label
            key={row.category_id}
            className="flex flex-col justify-between gap-2 rounded-lg border border-border bg-background/60 p-2.5 text-xs sm:flex-row sm:items-center"
          >
            <span className="font-medium text-foreground">{row.category_name}</span>
            <div className="flex items-center gap-2">
              <span className="text-muted-foreground tabular-nums">
                Saved: {formatBudgetMoney(row.allocated_amount, currency)}
              </span>
              <input
                type="text"
                inputMode="decimal"
                disabled={archived || busy}
                value={drafts[row.category_id] ?? row.allocated_amount}
                onChange={(e) =>
                  setDrafts((prev) => ({ ...prev, [row.category_id]: e.target.value }))
                }
                aria-label={`Allocation for ${row.category_name}`}
                className="w-32 rounded-[4px] border border-border bg-surface px-2 py-1 text-right text-xs tabular-nums text-foreground focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring"
              />
            </div>
          </label>
        ))}
      </div>
      <div className="flex justify-end">
        <Button
          variant="primary"
          size="sm"
          disabled={archived || busy}
          onClick={() =>
            onSave(
              allocations.map((a) => ({
                category_id: a.category_id,
                allocated_amount: (drafts[a.category_id] ?? a.allocated_amount).trim(),
              })),
            )
          }
          className="rounded-[4px]"
        >
          {busy ? "Saving…" : "Save Allocations"}
        </Button>
      </div>
    </section>
  );
}
