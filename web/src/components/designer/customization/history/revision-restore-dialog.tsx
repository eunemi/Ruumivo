"use client";

import { useEffect, useRef } from "react";
import { Button, buttonVariants } from "@/components/ui";
import type { RevisionHistoryItem } from "@/types/revision-history";

export interface RevisionRestoreDialogProps {
  readonly open: boolean;
  readonly targetRevision: RevisionHistoryItem | null;
  readonly restoring: boolean;
  readonly onConfirm: (revisionId: string) => void;
  readonly onClose: () => void;
}

/**
 * Accessible confirmation modal for restoring an earlier historical revision (PART 14.6).
 * Preserves all newer revisions and alternative branches; consumes zero AI credits.
 */
export function RevisionRestoreDialog({
  open,
  targetRevision,
  restoring,
  onConfirm,
  onClose,
}: RevisionRestoreDialogProps) {
  const dialogRef = useRef<HTMLDivElement>(null);
  const cancelRef = useRef<HTMLButtonElement>(null);

  useEffect(() => {
    if (!open) return;
    cancelRef.current?.focus();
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
            'button:not([disabled]), [tabindex]:not([tabindex="-1"])',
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

  if (!open || !targetRevision) return null;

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
        aria-labelledby="rev-restore-title"
        className="w-full max-w-md space-y-4 rounded-2xl border border-border bg-surface p-5 shadow-[var(--shadow-elevated)]"
      >
        <div className="flex items-start justify-between gap-3 border-b border-border pb-3">
          <div>
            <p className="type-caption text-primary">Restore Historical Revision</p>
            <h3 id="rev-restore-title" className="type-h4 text-foreground">
              Switch to Revision {targetRevision.revision_number}?
            </h3>
          </div>
          <button
            ref={cancelRef}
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

        <p className="type-body-sm text-muted-foreground">
          <strong>{targetRevision.operation_description}</strong> will become your
          active revision pointer. All newer revisions and alternative branches
          remain preserved — no files are duplicated, no AI credits are spent,
          and no previous credits are refunded.
        </p>

        <div className="flex flex-wrap justify-end gap-2 border-t border-border pt-3">
          <Button variant="outline" size="sm" onClick={onClose} className="rounded-[4px]">
            Keep Current
          </Button>
          <Button
            variant="primary"
            size="sm"
            disabled={restoring}
            onClick={() => onConfirm(targetRevision.id)}
            className="rounded-[4px]"
          >
            {restoring ? "Restoring…" : `Restore Revision ${targetRevision.revision_number}`}
          </Button>
        </div>
      </div>
    </div>
  );
}
