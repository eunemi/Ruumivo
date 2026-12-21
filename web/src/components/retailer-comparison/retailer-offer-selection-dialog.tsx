"use client";

import { useEffect } from "react";
import { Button, buttonVariants } from "@/components/ui";
import { BudgetImpactPreview } from "@/components/retailer-comparison/budget-impact-preview";
import type { OfferChangePreviewResponse } from "@/types/retailer-comparison";

export interface RetailerOfferSelectionDialogProps {
  readonly open: boolean;
  readonly preview: OfferChangePreviewResponse | null;
  readonly confirming: boolean;
  readonly onConfirm: (preview: OfferChangePreviewResponse) => void;
  readonly onClose: () => void;
}

export function RetailerOfferSelectionDialog({
  open,
  preview,
  confirming,
  onConfirm,
  onClose,
}: RetailerOfferSelectionDialogProps) {
  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose, open]);

  if (!open || !preview) return null;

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
        aria-labelledby="offer-switch-title"
        className="w-full max-w-lg space-y-4 rounded-2xl border border-border bg-surface p-5 shadow-[var(--shadow-elevated)]"
      >
        <div className="flex items-start justify-between gap-2 border-b border-border pb-3">
          <div>
            <p className="type-caption text-primary">Explicit Confirmation Required</p>
            <h3 id="offer-switch-title" className="type-h4 text-foreground">
              Confirm Retailer Offer Change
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

        <BudgetImpactPreview preview={preview} />

        <p className="text-[11px] text-muted-foreground">
          Switching retailer offers updates only the remaining unpurchased quantity while keeping
          the exact same product variant, historical purchase records, and AI-generated room design unchanged.
        </p>

        <div className="flex justify-end gap-2">
          <Button variant="outline" size="sm" onClick={onClose} disabled={confirming} className="rounded-[4px]">
            Cancel
          </Button>
          <Button
            variant="primary"
            size="sm"
            disabled={confirming}
            onClick={() => onConfirm(preview)}
            className="rounded-[4px]"
          >
            {confirming ? "Updating..." : "Confirm Offer Change"}
          </Button>
        </div>
      </div>
    </div>
  );
}
