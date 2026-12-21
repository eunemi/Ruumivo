"use client";

import { useEffect, useRef, useState } from "react";
import { Badge, Button, buttonVariants } from "@/components/ui";
import type {
  AppearanceEditEstimateResponse,
  AppearanceOperationType,
} from "@/types/appearance";

export interface AppearanceEditConfirmationDialogProps {
  readonly open: boolean;
  readonly operationType: AppearanceOperationType;
  readonly targetLabel: string;
  readonly selectedValueLabel: string;
  readonly estimate: AppearanceEditEstimateResponse | null;
  readonly submitting: boolean;
  readonly onConfirm: (consentAccepted: boolean) => void;
  readonly onClose: () => void;
}

/**
 * Accessible confirmation modal for Color, Material, Texture & Finish edits (PART 14.5).
 * Discloses rectangular mask limits, illustrative swatches, and non-guaranteed color fidelity.
 */
export function AppearanceEditConfirmationDialog({
  open,
  operationType,
  targetLabel,
  selectedValueLabel,
  estimate,
  submitting,
  onConfirm,
  onClose,
}: AppearanceEditConfirmationDialogProps) {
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
    consent && estimate?.operation_enabled && estimate.provider_ready && !submitting,
  );
  const titleLabel = operationType.replace(/_/g, " ");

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
        aria-labelledby="app-edit-confirm-title"
        className="w-full max-w-lg space-y-4 rounded-2xl border border-border bg-surface p-5 shadow-[var(--shadow-elevated)] sm:p-6"
      >
        <div className="flex items-start justify-between gap-3 border-b border-border pb-3">
          <div>
            <p className="type-caption text-primary">Confirm Appearance Edit</p>
            <h3 id="app-edit-confirm-title" className="type-h4 capitalize text-foreground">
              {titleLabel}: {targetLabel}
            </h3>
          </div>
          <button
            ref={closeRef}
            type="button"
            onClick={onClose}
            className={buttonVariants({
              variant: "outline",
              size: "sm",
              className: "rounded-[4px]",
            })}
          >
            Cancel
          </button>
        </div>

        <div className="space-y-2 text-sm text-foreground">
          <p>
            Selected illustrative target: <strong>{selectedValueLabel}</strong>
          </p>
          <p className="type-caption text-muted-foreground">
            Edit region uses a rectangular mask only (not pixel-accurate segmentation).
            Visual appearance edits do not represent physical furniture modification.
            {estimate?.color_disclaimer ? ` ${estimate.color_disclaimer}` : ""}
          </p>
        </div>

        <div className="space-y-1.5 rounded-lg border border-border bg-secondary/35 p-3 text-xs">
          <div className="flex flex-wrap items-center gap-2">
            <span className="font-semibold text-foreground">Usage Estimate</span>
            <Badge variant={estimate?.credit_cost === null ? "warning" : "neutral"}>
              {estimate?.credit_cost !== null && estimate?.credit_cost !== undefined
                ? `${estimate.credit_cost} credits`
                : "Pricing pending provider approval"}
            </Badge>
          </div>
          <p className="text-muted-foreground">
            {estimate?.pricing_note ?? "No pricing estimate available."}
          </p>
          <p className="text-muted-foreground">
            {estimate?.estimated_duration_note ??
              "Processing time depends on approved provider latency; no SLA is promised."}
          </p>
        </div>

        <label className="flex items-start gap-2.5 text-xs text-foreground">
          <input
            type="checkbox"
            checked={consent}
            onChange={(e) => setConsent(e.target.checked)}
            className="mt-0.5 h-4 w-4 rounded border-border text-primary focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring"
          />
          <span>
            I authorize submitting this single appearance customization request and
            acknowledge that exact HEX/material fidelity is not guaranteed and uncertain
            timeouts will not be auto-retried.
          </span>
        </label>

        <div className="flex flex-wrap justify-end gap-2 border-t border-border pt-3">
          <Button variant="outline" size="sm" onClick={onClose} className="rounded-[4px]">
            Close
          </Button>
          <Button
            variant="primary"
            size="sm"
            disabled={!canSubmit}
            onClick={() => onConfirm(true)}
            className="rounded-[4px]"
          >
            {submitting ? "Submitting…" : "Confirm Appearance Edit"}
          </Button>
        </div>
      </div>
    </div>
  );
}
