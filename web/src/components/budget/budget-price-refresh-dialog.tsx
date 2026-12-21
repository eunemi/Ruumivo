"use client";

import { useEffect, useState } from "react";
import { Badge, Button, buttonVariants } from "@/components/ui";
import {
  formatBudgetMoney,
  type PriceRefreshProposal,
} from "@/types/budget";

export interface BudgetPriceRefreshDialogProps {
  readonly open: boolean;
  readonly proposals: ReadonlyArray<PriceRefreshProposal>;
  readonly applying: boolean;
  readonly onApply: (selectedItemIds: ReadonlyArray<string>) => void;
  readonly onClose: () => void;
}

/**
 * Two-step explicit confirmation dialog for replacing saved estimates with refreshed
 * catalogue offer prices (never overwrites actual paid amounts or historical snapshots silently).
 */
export function BudgetPriceRefreshDialog({
  open,
  proposals,
  applying,
  onApply,
  onClose,
}: BudgetPriceRefreshDialogProps) {
  const [selected, setSelected] = useState<Set<string>>(() =>
    new Set(proposals.filter((p) => p.price_changed && p.proposed_estimated_unit_price !== null).map((p) => p.item_id)),
  );

  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose, open]);

  if (!open) return null;

  const toggle = (id: string) => {
    setSelected((prev) => {
      const next = new Set(prev);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });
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
        aria-labelledby="price-refresh-title"
        className="w-full max-w-lg space-y-4 rounded-2xl border border-border bg-surface p-5 shadow-[var(--shadow-elevated)]"
      >
        <div className="flex items-start justify-between gap-2 border-b border-border pb-3">
          <div>
            <p className="type-caption text-primary">Explicit Confirmation Required</p>
            <h3 id="price-refresh-title" className="type-h4 text-foreground">
              Review Refreshed Offer Prices
            </h3>
          </div>
          <button
            type="button"
            onClick={onClose}
            className={buttonVariants({ variant: "outline", size: "sm", className: "rounded-[4px]" })}
          >
            Cancel
          </button>
        </div>

        {proposals.length === 0 ? (
          <p className="type-body-sm text-muted-foreground">
            No catalogue-linked items available to refresh.
          </p>
        ) : (
          <ul className="max-h-72 space-y-2 overflow-y-auto">
            {proposals.map((p) => {
              const eligible = p.proposed_estimated_unit_price !== null;
              return (
                <li
                  key={p.item_id}
                  className="flex items-start gap-2.5 rounded-lg border border-border bg-background/60 p-2.5 text-xs"
                >
                  <input
                    type="checkbox"
                    disabled={!eligible}
                    checked={selected.has(p.item_id)}
                    onChange={() => toggle(p.item_id)}
                    className="mt-0.5 h-4 w-4 rounded border-border"
                  />
                  <div className="flex-1 space-y-1">
                    <div className="flex flex-wrap items-center gap-1.5">
                      <span className="font-semibold text-foreground">{p.item_name}</span>
                      <Badge variant={p.offer_freshness === "fresh" ? "success" : "warning"}>
                        {p.offer_freshness}
                      </Badge>
                    </div>
                    {p.unavailable_reason ? (
                      <p className="text-warning">{p.unavailable_reason}</p>
                    ) : (
                      <p className="tabular-nums text-muted-foreground">
                        {formatBudgetMoney(p.current_estimated_unit_price, p.currency)} &rarr;{" "}
                        {formatBudgetMoney(p.proposed_estimated_unit_price, p.currency)}
                      </p>
                    )}
                  </div>
                </li>
              );
            })}
          </ul>
        )}

        <div className="flex justify-end gap-2 border-t border-border pt-3">
          <Button variant="outline" size="sm" onClick={onClose} className="rounded-[4px]">
            Close
          </Button>
          <Button
            variant="primary"
            size="sm"
            disabled={selected.size === 0 || applying}
            onClick={() => onApply(Array.from(selected))}
            className="rounded-[4px]"
          >
            {applying ? "Applying…" : `Apply Selected (${selected.size})`}
          </Button>
        </div>
      </div>
    </div>
  );
}
