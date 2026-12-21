"use client";

import { useEffect, useState } from "react";
import { Badge, Button, buttonVariants } from "@/components/ui";
import { PotentialSavingsIndicator } from "@/components/budget/potential-savings-indicator";
import { formatBudgetMoney } from "@/types/budget";
import type { OptimizationPreviewResponse } from "@/types/budget-alternatives";

export interface OptimizationPreviewDialogProps {
  readonly open: boolean;
  readonly preview: OptimizationPreviewResponse | null;
  readonly applying: boolean;
  readonly archived: boolean;
  readonly onApply: (
    selected: ReadonlyArray<{
      readonly item_id: string;
      readonly product_id: string;
      readonly variant_id: string;
      readonly retailer_offer_id: string;
    }>,
  ) => void;
  readonly onClose: () => void;
}

/**
 * Read-only optimization preview modal requiring explicit checkbox selection & user confirmation
 * before applying transactional budget substitutions.
 */
export function OptimizationPreviewDialog({
  open,
  preview,
  applying,
  archived,
  onApply,
  onClose,
}: OptimizationPreviewDialogProps) {
  const [selectedIds, setSelectedIds] = useState<Set<string>>(() =>
    new Set(preview ? preview.substitutions.map((s) => s.item_id) : []),
  );

  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose, open]);

  if (!open || !preview) return null;

  const toggle = (itemId: string) => {
    setSelectedIds((prev) => {
      const next = new Set(prev);
      if (next.has(itemId)) next.delete(itemId);
      else next.add(itemId);
      return next;
    });
  };

  const handleConfirm = () => {
    const chosen = preview.substitutions
      .filter((s) => selectedIds.has(s.item_id))
      .map((s) => ({
        item_id: s.item_id,
        product_id: s.proposed_product_id,
        variant_id: s.proposed_variant_id,
        retailer_offer_id: s.proposed_offer_id,
      }));
    if (chosen.length > 0) onApply(chosen);
  };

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
        aria-labelledby="opt-preview-title"
        className="max-h-[90vh] w-full max-w-2xl space-y-4 overflow-y-auto rounded-2xl border border-border bg-surface p-5 shadow-[var(--shadow-elevated)]"
      >
        <div className="flex items-start justify-between gap-2 border-b border-border pb-3">
          <div>
            <p className="type-caption text-primary">Read-Only Preview · Explicit Confirmation Required</p>
            <h3 id="opt-preview-title" className="type-h4 text-foreground">
              Room Budget Optimization Proposal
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

        <div className="grid grid-cols-2 gap-3 rounded-xl border border-border bg-background/60 p-3 text-xs tabular-nums sm:grid-cols-4">
          <div>
            <p className="text-muted-foreground">Current projected</p>
            <p className="font-semibold text-foreground">
              {formatBudgetMoney(preview.current_projected_expenditure, preview.currency)}
            </p>
          </div>
          <div>
            <p className="text-muted-foreground">Proposed projected</p>
            <p className="font-semibold text-foreground">
              {formatBudgetMoney(preview.proposed_projected_expenditure, preview.currency)}
            </p>
          </div>
          <div>
            <p className="text-muted-foreground">Potential total savings</p>
            <p className="font-semibold text-success">
              {formatBudgetMoney(preview.potential_total_savings, preview.currency)}
            </p>
          </div>
          <div>
            <p className="text-muted-foreground">Proposed remaining</p>
            <p className="font-semibold text-foreground">
              {formatBudgetMoney(preview.proposed_remaining_budget, preview.currency)}
            </p>
          </div>
        </div>

        <p className="text-[11px] text-muted-foreground">
          Locked skipped: {preview.locked_item_skipped_count} · Purchased skipped:{" "}
          {preview.purchased_item_skipped_count} · Unpriced active: {preview.unpriced_item_count}.{" "}
          {preview.algorithm_note}
        </p>

        {preview.missing_price_warnings.length > 0 ? (
          <ul className="space-y-1 rounded-lg border border-warning/40 bg-warning-surface p-2.5 text-[11px] text-warning">
            {preview.missing_price_warnings.map((w, i) => (
              <li key={i}>{w}</li>
            ))}
          </ul>
        ) : null}

        {preview.substitutions.length === 0 ? (
          <p className="rounded-xl border border-dashed border-border p-4 text-center text-xs text-muted-foreground">
            No lower-priced eligible substitutions found for unlocked planned items.
          </p>
        ) : (
          <ul className="space-y-2">
            {preview.substitutions.map((sub) => (
              <li
                key={sub.item_id}
                className="flex items-start gap-2.5 rounded-xl border border-border bg-background/60 p-3 text-xs"
              >
                <input
                  type="checkbox"
                  id={`opt-sub-${sub.item_id}`}
                  checked={selectedIds.has(sub.item_id)}
                  onChange={() => toggle(sub.item_id)}
                  disabled={archived || applying}
                  className="mt-0.5 h-4 w-4 rounded border-border"
                />
                <label htmlFor={`opt-sub-${sub.item_id}`} className="flex-1 space-y-1 cursor-pointer">
                  <div className="flex flex-wrap items-center gap-1.5">
                    <span className="font-semibold text-foreground">{sub.item_name}</span>
                    <span className="text-muted-foreground">&rarr;</span>
                    <span className="font-semibold text-foreground">
                      {sub.proposed_product_name} ({sub.proposed_variant_name})
                    </span>
                    <Badge variant={sub.price_freshness === "fresh" ? "success" : "warning"}>
                      {sub.price_freshness}
                    </Badge>
                  </div>
                  <p className="tabular-nums text-muted-foreground">
                    {formatBudgetMoney(sub.current_line_estimate, preview.currency)} &rarr;{" "}
                    {formatBudgetMoney(sub.proposed_line_estimate, preview.currency)} (qty {sub.quantity})
                  </p>
                  <PotentialSavingsIndicator
                    currency={preview.currency}
                    potentialSavings={sub.potential_savings}
                    savingsPercentage={sub.potential_savings_percentage}
                    isProjectionComplete={preview.is_projection_complete}
                  />
                  <p className="text-[11px] text-muted-foreground">{sub.reason_summary}</p>
                </label>
              </li>
            ))}
          </ul>
        )}

        {preview.compatibility_limitations.length > 0 ? (
          <ul className="space-y-0.5 border-t border-border pt-2 text-[11px] text-muted-foreground">
            {preview.compatibility_limitations.map((lim, i) => (
              <li key={i}>• {lim}</li>
            ))}
          </ul>
        ) : null}

        <div className="flex flex-wrap items-center justify-between gap-2 border-t border-border pt-3">
          <p className="text-[11px] text-muted-foreground">
            AI-generated room images will not be modified automatically.
          </p>
          <div className="flex gap-2">
            <Button variant="outline" size="sm" onClick={onClose} disabled={applying} className="rounded-[4px]">
              Cancel
            </Button>
            <Button
              variant="primary"
              size="sm"
              disabled={archived || applying || selectedIds.size === 0}
              onClick={handleConfirm}
              className="rounded-[4px]"
            >
              {applying ? "Applying..." : `Apply Selected (${selectedIds.size})`}
            </Button>
          </div>
        </div>
      </div>
    </div>
  );
}
