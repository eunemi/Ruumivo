"use client";

import { useEffect, useRef, useState } from "react";
import { Badge, Button, buttonVariants } from "@/components/ui";
import type { FurnitureReplacementEstimateResponse } from "@/types/replacement";

export interface ReplacementConfirmationDialogProps {
  readonly open: boolean;
  readonly estimate: FurnitureReplacementEstimateResponse | null;
  readonly productName: string;
  readonly targetLabel: string;
  readonly submitting: boolean;
  readonly onConfirm: (consentAccepted: boolean) => void;
  readonly onClose: () => void;
}

/**
 * Accessible confirmation modal requiring explicit AI-processing consent before
 * any replacement job submission. Never fabricates credit costs or completion ETAs.
 */
export function ReplacementConfirmationDialog({
  open,
  estimate,
  productName,
  targetLabel,
  submitting,
  onConfirm,
  onClose,
}: ReplacementConfirmationDialogProps) {
  const [consent, setConsent] = useState(false);
  const dialogRef = useRef<HTMLDivElement>(null);
  const closeRef = useRef<HTMLButtonElement>(null);

  useEffect(() => {
    if (!open) return;
    closeRef.current?.focus();
    const prevOverflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";

    const onKey = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        event.preventDefault();
        onClose();
        return;
      }
      if (event.key === "Tab" && dialogRef.current) {
        const nodes = Array.from(
          dialogRef.current.querySelectorAll<HTMLElement>(
            'button:not([disabled]), input:not([disabled]), [tabindex]:not([tabindex="-1"])',
          ),
        );
        if (nodes.length === 0) return;
        const first = nodes[0]!;
        const last = nodes[nodes.length - 1]!;
        if (event.shiftKey && document.activeElement === first) {
          event.preventDefault();
          last.focus();
        } else if (!event.shiftKey && document.activeElement === last) {
          event.preventDefault();
          first.focus();
        }
      }
    };
    window.addEventListener("keydown", onKey);
    return () => {
      document.body.style.overflow = prevOverflow;
      window.removeEventListener("keydown", onKey);
    };
  }, [onClose, open]);

  if (!open) return null;

  const canSubmit = Boolean(
    consent && estimate?.replacement_enabled && estimate.provider_ready && !submitting,
  );

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-foreground/60 p-4 backdrop-blur-[2px]"
      onClick={(e) => {
        if (e.target === e.currentTarget) onClose();
      }}
    >
      <div
        ref={dialogRef}
        role="dialog"
        aria-modal="true"
        aria-labelledby="repl-confirm-title"
        className="w-full max-w-lg space-y-4 rounded-2xl border border-border bg-surface p-5 shadow-[var(--shadow-elevated)] sm:p-6"
      >
        <div className="flex items-start justify-between gap-3 border-b border-border pb-3">
          <div>
            <p className="type-caption text-primary">Confirm AI Replacement</p>
            <h3 id="repl-confirm-title" className="type-h4 text-foreground">
              Replace {targetLabel}
            </h3>
          </div>
          <button
            ref={closeRef}
            type="button"
            onClick={onClose}
            className={buttonVariants({ variant: "outline", size: "sm", className: "rounded-[4px]" })}
          >
            Cancel
          </button>
        </div>

        <div className="space-y-2 text-sm text-foreground">
          <p>
            Reference product: <strong>{productName}</strong>
          </p>
          <p className="type-caption text-muted-foreground">
            Edit region uses a rectangular mask only (not pixel-accurate segmentation).
            Exact commercial product reproduction and physical room fit are not guaranteed.
          </p>
        </div>

        <div className="space-y-1.5 rounded-lg border border-border bg-secondary/35 p-3 text-xs">
          <div className="flex flex-wrap items-center gap-2">
            <span className="font-semibold text-foreground">Usage Estimate</span>
            <Badge variant={estimate?.replacement_enabled ? "neutral" : "warning"}>
              {estimate?.replacement_enabled ? "Enabled" : "Disabled"}
            </Badge>
          </div>
          <p className="text-muted-foreground">
            {estimate?.credit_cost !== null && estimate?.credit_cost !== undefined
              ? `${estimate.credit_cost} credit(s)`
              : estimate?.pricing_note ?? "No verified cost estimate available."}
          </p>
          <p className="text-muted-foreground">
            {estimate?.estimated_duration_note ?? "Completion time depends on provider latency."}
          </p>
        </div>

        <label className="flex items-start gap-2.5 text-sm text-foreground">
          <input
            type="checkbox"
            checked={consent}
            onChange={(e) => setConsent(e.target.checked)}
            className="mt-1 h-4 w-4 accent-primary focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring"
          />
          <span>
            I consent to sending the selected design region and authorized product
            reference to an approved AI editing provider to create a new revision.
          </span>
        </label>

        <div className="flex justify-end gap-2">
          <Button variant="outline" size="sm" onClick={onClose} className="rounded-[4px]">
            Close
          </Button>
          <Button
            variant="primary"
            size="sm"
            disabled={!canSubmit}
            onClick={() => onConfirm(consent)}
            className="rounded-[4px]"
          >
            {submitting ? "Submitting…" : "Confirm Replacement"}
          </Button>
        </div>
      </div>
    </div>
  );
}
