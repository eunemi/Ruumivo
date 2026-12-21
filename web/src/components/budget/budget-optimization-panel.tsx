"use client";

import { useState } from "react";
import { Button } from "@/components/ui";
import type { BudgetCurrency } from "@/types/budget";
import type { RecommendationMode } from "@/types/budget-alternatives";
import { RECOMMENDATION_MODE_OPTIONS } from "@/types/budget-alternatives";

export interface BudgetOptimizationPanelProps {
  readonly currency: BudgetCurrency;
  readonly lockedCount: number;
  readonly purchasedCount: number;
  readonly archived: boolean;
  readonly busy: boolean;
  readonly onOptimize: (opts: {
    readonly targetBudget: string | null;
    readonly desiredTotalSavings: string | null;
    readonly mode: RecommendationMode;
  }) => void;
}

/**
 * Trigger panel for generating a read-only room budget optimization preview.
 * Preserves locked and purchased items; never mutates data until confirmed in preview dialog.
 */
export function BudgetOptimizationPanel({
  currency,
  lockedCount,
  purchasedCount,
  archived,
  busy,
  onOptimize,
}: BudgetOptimizationPanelProps) {
  const [targetBudget, setTargetBudget] = useState("");
  const [desiredSavings, setDesiredSavings] = useState("");
  const [mode, setMode] = useState<RecommendationMode>("best_overall");

  return (
    <section
      aria-label="Room budget optimization controls"
      className="space-y-3 rounded-2xl border border-border bg-surface p-4"
    >
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div>
          <p className="type-caption text-primary">Deterministic Heuristic · Read-Only Preview</p>
          <h2 className="type-h3 text-foreground">Optimize Room Budget</h2>
          <p className="mt-0.5 text-xs text-muted-foreground">
            Evaluates unlocked planned items against one authoritative budget snapshot. Preserves{" "}
            {lockedCount} locked and {purchasedCount} purchased item(s). Zero paid AI requests.
          </p>
        </div>
      </div>

      <div className="flex flex-wrap items-end gap-2 text-xs">
        <label className="space-y-1">
          <span className="block font-medium text-muted-foreground">
            Target budget ({currency}, optional)
          </span>
          <input
            type="text"
            inputMode="decimal"
            placeholder="e.g. 90000.00"
            value={targetBudget}
            onChange={(e) => setTargetBudget(e.target.value)}
            className="w-36 rounded-[4px] border border-border bg-background px-2 py-1.5 text-xs text-foreground"
          />
        </label>

        <label className="space-y-1">
          <span className="block font-medium text-muted-foreground">
            Desired savings ({currency}, optional)
          </span>
          <input
            type="text"
            inputMode="decimal"
            placeholder="e.g. 15000.00"
            value={desiredSavings}
            onChange={(e) => setDesiredSavings(e.target.value)}
            className="w-36 rounded-[4px] border border-border bg-background px-2 py-1.5 text-xs text-foreground"
          />
        </label>

        <label className="space-y-1">
          <span className="block font-medium text-muted-foreground">Preference</span>
          <select
            value={mode}
            disabled={busy}
            onChange={(e) => setMode(e.target.value as RecommendationMode)}
            className="rounded-[4px] border border-border bg-background px-2.5 py-1.5 text-xs text-foreground focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring"
          >
            {RECOMMENDATION_MODE_OPTIONS.map((opt) => (
              <option key={opt.value} value={opt.value}>
                {opt.label}
              </option>
            ))}
          </select>
        </label>

        <Button
          variant="primary"
          size="sm"
          disabled={archived || busy}
          onClick={() =>
            onOptimize({
              targetBudget: targetBudget.trim() || null,
              desiredTotalSavings: desiredSavings.trim() || null,
              mode,
            })
          }
          className="rounded-[4px]"
        >
          {busy ? "Analyzing..." : "Optimize room budget"}
        </Button>
      </div>
    </section>
  );
}
