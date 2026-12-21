"use client";

import { useEffect } from "react";
import { Badge, buttonVariants } from "@/components/ui";
import { PotentialSavingsIndicator } from "@/components/budget/potential-savings-indicator";
import { formatBudgetMoney, type BudgetItemResponse } from "@/types/budget";
import type { BudgetAlternativeCandidate } from "@/types/budget-alternatives";

export interface FurnitureAlternativeComparisonProps {
  readonly open: boolean;
  readonly currentItem: BudgetItemResponse | null;
  readonly candidate: BudgetAlternativeCandidate | null;
  readonly onClose: () => void;
}

/**
 * Side-by-side comparison modal between current budget item and an eligible catalogue alternative.
 * Explicitly discloses missing attributes, price freshness, and non-guaranteed physical fit.
 */
export function FurnitureAlternativeComparison({
  open,
  currentItem,
  candidate,
  onClose,
}: FurnitureAlternativeComparisonProps) {
  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose, open]);

  if (!open || !currentItem || !candidate) return null;

  const impact = candidate.budget_impact;
  const currency = candidate.currency;

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-foreground/60 p-4 backdrop-blur-[2px]"
      onClick={(e) => {
        if (e.target === e.currentTarget) onClose();
      }}
    >
      <div
        role="dialog"
        aria-modal="true"
        aria-labelledby="compare-alt-title"
        className="max-h-[90vh] w-full max-w-2xl space-y-4 overflow-y-auto rounded-2xl border border-border bg-surface p-5 shadow-[var(--shadow-elevated)]"
      >
        <div className="flex items-start justify-between gap-2 border-b border-border pb-3">
          <div>
            <p className="type-caption text-primary">Side-by-Side Comparison</p>
            <h3 id="compare-alt-title" className="type-h4 text-foreground">
              Compare Current Item vs. Alternative
            </h3>
          </div>
          <button
            type="button"
            onClick={onClose}
            className={buttonVariants({ variant: "outline", size: "sm", className: "rounded-[4px]" })}
          >
            Close
          </button>
        </div>

        <div className="grid gap-3 sm:grid-cols-2">
          <section className="space-y-1.5 rounded-xl border border-border bg-background/60 p-3 text-xs">
            <Badge variant="neutral">Current selection</Badge>
            <p className="font-semibold text-foreground">{currentItem.item_name}</p>
            <p className="text-muted-foreground">Category: {currentItem.category_name}</p>
            <p className="tabular-nums text-foreground">
              Unit: {formatBudgetMoney(currentItem.estimated_unit_price, currency)}
            </p>
            <p className="tabular-nums text-foreground">
              Line (×{currentItem.quantity}): {formatBudgetMoney(impact.current_line_estimate, currency)}
            </p>
            <p className="text-muted-foreground">
              Freshness: {currentItem.price_freshness} · Source: {currentItem.price_source.replace(/_/g, " ")}
            </p>
          </section>

          <section className="space-y-1.5 rounded-xl border border-primary/40 bg-background/60 p-3 text-xs">
            <Badge variant="neutral">
              {candidate.alternative_kind === "alternative_variant" ? "Same product variant" : "Catalogue alternative"}
            </Badge>
            <p className="font-semibold text-foreground">{candidate.product_name}</p>
            <p className="text-muted-foreground">
              Variant: {candidate.variant_name}
              {candidate.color_name ? ` · ${candidate.color_name}` : ""}
            </p>
            <p className="tabular-nums text-foreground">
              Unit: {formatBudgetMoney(candidate.unit_price, currency)}
            </p>
            <p className="tabular-nums text-foreground">
              Line (×{impact.quantity}): {formatBudgetMoney(impact.alternative_line_estimate, currency)}
            </p>
            <p className="text-muted-foreground">
              Retailer: {candidate.retailer_name} · {candidate.availability_status.replace(/_/g, " ")} ({candidate.price_freshness})
            </p>
          </section>
        </div>

        <div className="space-y-2 rounded-xl border border-border bg-secondary/30 p-3 text-xs">
          <PotentialSavingsIndicator
            currency={currency}
            potentialSavings={impact.potential_savings}
            savingsPercentage={impact.potential_savings_percentage}
            isProjectionComplete={impact.is_projection_complete}
          />
          <dl className="grid grid-cols-2 gap-2 pt-1 tabular-nums sm:grid-cols-4">
            <div>
              <dt className="text-muted-foreground">Projected room spend</dt>
              <dd className="font-semibold text-foreground">
                {formatBudgetMoney(impact.projected_expenditure_after_replacement, currency)}
              </dd>
            </div>
            <div>
              <dt className="text-muted-foreground">Remaining budget</dt>
              <dd className="font-semibold text-foreground">
                {formatBudgetMoney(impact.projected_remaining_budget, currency)}
              </dd>
            </div>
            <div>
              <dt className="text-muted-foreground">Category spend</dt>
              <dd className="font-semibold text-foreground">
                {formatBudgetMoney(impact.projected_category_expenditure, currency)}
              </dd>
            </div>
            <div>
              <dt className="text-muted-foreground">Category remaining</dt>
              <dd className="font-semibold text-foreground">
                {formatBudgetMoney(impact.projected_category_remaining, currency)}
              </dd>
            </div>
          </dl>
          {impact.completeness_note ? (
            <p className="text-warning">{impact.completeness_note}</p>
          ) : null}
        </div>

        <ul className="space-y-1 text-xs text-muted-foreground">
          {candidate.explanations.map((exp, idx) => (
            <li key={`${exp.factor}-${idx}`}>
              <span className="font-semibold text-foreground capitalize">
                {exp.factor.replace(/_/g, " ")}:
              </span>{" "}
              {exp.detail}
            </li>
          ))}
        </ul>

        <p className="text-[11px] text-muted-foreground">
          Physical room fit is not guaranteed. Replacing a budget item updates your budget plan only
          and does not automatically modify your AI-generated room image.
        </p>
      </div>
    </div>
  );
}
