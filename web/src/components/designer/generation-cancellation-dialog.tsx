"use client";

import { useEffect, useRef, type RefObject } from "react";
import { Button, buttonVariants } from "@/components/ui";
import type { JobStatus } from "@/types/designer";

export interface GenerationCancellationDialogProps {
  readonly open: boolean;
  readonly jobStatus: JobStatus;
  readonly isCancelling: boolean;
  readonly returnFocusRef: RefObject<HTMLButtonElement | null>;
  readonly onClose: () => void;
  readonly onConfirmCancel: () => void;
}

/**
 * Accessible confirmation modal disclosing queued vs running cancellation behavior
 * without claiming guaranteed instant stops or refunds.
 */
export function GenerationCancellationDialog({
  open,
  jobStatus,
  isCancelling,
  returnFocusRef,
  onClose,
  onConfirmCancel,
}: GenerationCancellationDialogProps) {
  const keepRunningButtonRef = useRef<HTMLButtonElement>(null);

  useEffect(() => {
    if (!open) {
      return;
    }
    const triggerElement = returnFocusRef.current;
    keepRunningButtonRef.current?.focus();

    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape" && !isCancelling) {
        onClose();
        triggerElement?.focus();
      }
    };

    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, [isCancelling, onClose, open, returnFocusRef]);

  if (!open) {
    return null;
  }

  const isRunning = jobStatus === "running";

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-foreground/45 p-4"
      role="presentation"
    >
      <div
        role="alertdialog"
        aria-modal="true"
        aria-labelledby="cancel-generation-title"
        aria-describedby="cancel-generation-desc"
        className="w-full max-w-md space-y-5 rounded-2xl border border-border bg-surface p-6 shadow-[var(--shadow-elevated)]"
      >
        <div className="space-y-2">
          <h3 id="cancel-generation-title" className="type-h4 text-foreground">
            {isRunning ? "Request cancellation?" : "Cancel queued generation?"}
          </h3>
          <div
            id="cancel-generation-desc"
            className="space-y-2 text-sm text-muted-foreground"
          >
            <p>
              Queued processing can usually be stopped before work begins. If
              external AI processing has already started, it may not stop
              immediately.
            </p>
            <p>
              Any external provider operation already submitted may still incur
              charges; cancellation does not guarantee a refund or delete
              completed records.
            </p>
          </div>
        </div>

        <div className="flex flex-wrap justify-end gap-2.5">
          <button
            ref={keepRunningButtonRef}
            type="button"
            disabled={isCancelling}
            onClick={() => {
              onClose();
              returnFocusRef.current?.focus();
            }}
            className={buttonVariants({ variant: "outline", size: "sm" })}
          >
            Keep Running
          </button>
          <Button
            variant="primary"
            size="sm"
            disabled={isCancelling}
            onClick={onConfirmCancel}
            className="border-error bg-error text-primary-foreground hover:bg-error/90"
          >
            {isCancelling ? "Requesting..." : "Confirm Cancellation"}
          </Button>
        </div>
      </div>
    </div>
  );
}
