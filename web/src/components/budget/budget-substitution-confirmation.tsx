"use client";

import { useEffect } from "react";
import { Button, buttonVariants } from "@/components/ui";
import { PotentialSavingsIndicator } from "@/components/budget/potential-savings-indicator";
import { formatBudgetMoney } from "@/types/budget";
import type { BudgetAlternativeCandidate } from "@/types/budget-alternatives";

export interface BudgetSubstitutionConfirmationProps {
  readonly open: boolean;
  readonly currentItemName: string;
  readonly candidate: BudgetAlternativeCandidate | null;
  readonly applying: boolean;
  readonly onConfirm: (candidate: BudgetAlternativeCandidate) => void;
  readonly onClose: () => void;
}

/**
 * Explicit user-confirmation dialog before replacing a budget item with a verified offer.
 * Discloses that the AI-generated room image is NOT modified automatically.
 */
export function BudgetSubstitutionConfirmation({
  open,
  currentItemName,
  candidate,
  applying,
  onConfirm,
  onClose,
}: BudgetSubstitutionConfirmationProps) {
  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose, open]);

  if (!open || !candidate) return null;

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
        aria-labelledby="sub-confirm-title"
        className="w-full max-w-md space-y-4 rounded-2xl border border-border bg-surface p-5 shadow-[var(--shadow-elevated)]"
      >
        <div className="flex items-start justify-between gap-2 border-b border-border pb-3">
          <div>
            <p className="type-caption text-primary">Explicit Confirmation Required</p>
            <h3 id="sub-confirm-title" className="type-h4 text-foreground">
              Confirm Budget Item Replacement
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

        <div className="space-y-2 text-xs text-muted-foreground">
          <p>
            Replace <strong className="text-foreground">{currentItemName}</strong> with{" "}
            <strong className="text-foreground">
              {candidate.product_name} ({candidate.variant_name})
            </strong>{" "}
            at server-verified price{" "}
            <strong className="tabular-nums text-foreground">
              {formatBudgetMoney(candidate.unit_price, candidate.currency)}
            </strong>{" "}
            per unit from {candidate.retailer_name}.
          </p>
          <PotentialSavingsIndicator
            currency={candidate.currency}
            potentialSavings={candidate.budget_impact.potential_savings}
            savingsPercentage={candidate.budget_impact.potential_savings_percentage}
            isProjectionComplete={candidate.budget_impact.is_projection_complete}
          />
          <p className="rounded-lg border border-border bg-background/60 p-2.5 text-[11px]">
            This updates your budget plan only. Your AI-generated room image will{" "}
            <strong>not</strong> be modified automatically.
          </p>
        </div>

        <div className="flex justify-end gap-2">
          <Button variant="outline" size="sm" onClick={onClose} disabled={applying} className="rounded-[4px]">
            Cancel
          </Button>
          <Button
            variant="primary"
            size="sm"
            disabled={applying}
            onClick={() => onConfirm(candidate)}
            className="rounded-[4px]"
          >
            {applying ? "Replacing..." : "Confirm Replacement"}
          </Button>
        </div>
      </div>
    </div>
  );
}
