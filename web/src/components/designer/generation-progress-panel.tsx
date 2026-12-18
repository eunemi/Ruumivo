"use client";

import { useRef } from "react";
import { FormError } from "@/components/auth/form-error";
import { FormStatus } from "@/components/auth/form-status";
import { GenerationCancellationDialog } from "@/components/designer/generation-cancellation-dialog";
import { Badge, Button, Card, buttonVariants } from "@/components/ui";
import {
  DESIGN_AVAILABILITY_META,
  getDesignerErrorPresentation,
  GROUP_STATUS_META,
  JOB_STATUS_META,
  WORKFLOW_STAGE_META,
  WORKFLOW_STAGE_ORDER,
} from "@/lib/designer/status-presentation";
import { isTerminalJobStatus } from "@/lib/designer/validation";
import { cn } from "@/lib/cn";
import type { GenerationStatusResponse } from "@/types/designer";

export interface GenerationProgressPanelProps {
  readonly status: GenerationStatusResponse;
  readonly isPolling: boolean;
  readonly pollError: string | null;
  readonly announcement: string;
  readonly isCancelling: boolean;
  readonly showCancelDialog: boolean;
  readonly cancelError: string | null;
  readonly dispatchNotice: string | null;
  readonly onOpenCancelDialog: () => void;
  readonly onCloseCancelDialog: () => void;
  readonly onConfirmCancel: () => void;
  readonly onRefresh: () => void;
  readonly onViewAvailableDesign: (designId: string) => void;
}

/**
 * Displays authoritative backend job status, workflow stage milestones, honest milestone progress
 * (never vendor percentages), cooperative cancellation controls, and safe terminal error guidance.
 */
export function GenerationProgressPanel({
  status,
  isPolling,
  pollError,
  announcement,
  isCancelling,
  showCancelDialog,
  cancelError,
  dispatchNotice,
  onOpenCancelDialog,
  onCloseCancelDialog,
  onConfirmCancel,
  onRefresh,
  onViewAvailableDesign,
}: GenerationProgressPanelProps) {
  const cancelTriggerRef = useRef<HTMLButtonElement>(null);

  const jobMeta = JOB_STATUS_META[status.status];
  const groupMeta = status.group_status
    ? GROUP_STATUS_META[status.group_status]
    : undefined;
  const stageMeta = WORKFLOW_STAGE_META[status.current_stage];
  const isMultiVariation =
    (status.requested_count ?? 1) > 1 ||
    (status.variations?.length ?? 0) > 1;
  const availabilityMeta = DESIGN_AVAILABILITY_META[status.design_availability];
  const terminal = isTerminalJobStatus(status.status);
  const canCancel = !terminal && !status.cancellation_requested;

  const hasEstimateProgress =
    status.progress !== null &&
    status.progress_type === "application_stage_estimate";

  const errorPresentation = status.error
    ? getDesignerErrorPresentation(status.error.code, status.error.message)
    : null;

  const primaryAvailableDesignId = status.available_design_ids[0] ?? null;

  return (
    <Card padding="md" elevation="sm" className="space-y-5 bg-surface">
      {/* Screen-reader live region announces ONLY stage transitions and terminal outcomes */}
      <p role="status" aria-live="polite" className="sr-only">
        {announcement}
      </p>

      <div className="flex flex-col justify-between gap-3 sm:flex-row sm:items-start">
        <div className="space-y-1">
          <div className="flex flex-wrap items-center gap-2">
            <h2 className="type-h3 text-foreground">Generation Status</h2>
            <Badge variant={jobMeta.variant}>{jobMeta.label}</Badge>
            {groupMeta && isMultiVariation ? (
              <Badge variant={groupMeta.variant}>{groupMeta.label}</Badge>
            ) : null}
            {status.cancellation_requested && !terminal ? (
              <Badge variant="warning">Cancellation Requested</Badge>
            ) : null}
          </div>
          <p className="type-body-sm text-muted-foreground">
            {stageMeta.label} — {stageMeta.description}
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <Button variant="ghost" size="sm" onClick={onRefresh}>
            Refresh Status
          </Button>
          {canCancel ? (
            <button
              ref={cancelTriggerRef}
              type="button"
              disabled={isCancelling}
              onClick={onOpenCancelDialog}
              className={cn(
                buttonVariants({ variant: "outline", size: "sm" }),
                "text-error hover:bg-error-surface hover:text-error",
              )}
            >
              Cancel Generation
            </button>
          ) : null}
        </div>
      </div>

      {dispatchNotice ? (
        <FormStatus tone="warning" message={dispatchNotice} />
      ) : null}

      {status.cancellation_requested && !terminal ? (
        <FormStatus
          tone="warning"
          title="Cancellation requested"
          message="Cancellation has been recorded. Running external AI steps cannot always be halted immediately and will stop safely at the next stage boundary."
        />
      ) : null}

      <div className="space-y-2">
        <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-muted-foreground">
          <span>
            {hasEstimateProgress
              ? "Workflow milestone estimate (not provider progress)"
              : terminal
                ? "Workflow finished"
                : isPolling
                  ? "Checking status..."
                  : "Awaiting worker update"}
          </span>
          {hasEstimateProgress ? (
            <span className="tabular-nums font-medium text-foreground">
              {status.progress}%
            </span>
          ) : null}
        </div>

        <div
          role="progressbar"
          aria-label={
            hasEstimateProgress
              ? "Workflow milestone estimate"
              : "Generation processing status"
          }
          aria-valuemin={0}
          aria-valuemax={100}
          aria-valuenow={hasEstimateProgress ? (status.progress ?? undefined) : undefined}
          className="h-2.5 w-full overflow-hidden rounded-full bg-secondary"
        >
          <div
            className={cn(
              "h-full rounded-full transition-[width] duration-300",
              status.status === "failed"
                ? "bg-error"
                : status.status === "cancelled"
                  ? "bg-border-strong"
                  : "bg-primary",
              !hasEstimateProgress && !terminal && "w-1/3 animate-pulse",
            )}
            style={
              hasEstimateProgress
                ? { width: `${status.progress}%` }
                : terminal && status.status === "succeeded"
                  ? { width: "100%" }
                  : undefined
            }
          />
        </div>
      </div>

      <ol
        aria-label="Workflow stages"
        className="grid gap-2 sm:grid-cols-2 lg:grid-cols-5"
      >
        {WORKFLOW_STAGE_ORDER.map((stageKey) => {
          const item = WORKFLOW_STAGE_META[stageKey];
          const isCompleted =
            item.order < stageMeta.order ||
            (status.status === "succeeded" && stageKey === "completed");
          const isCurrent = item.order === stageMeta.order && !terminal;

          return (
            <li
              key={stageKey}
              className={cn(
                "rounded-lg border px-2.5 py-2 text-xs",
                isCurrent
                  ? "border-primary bg-secondary font-semibold text-foreground"
                  : isCompleted
                    ? "border-success-border bg-success-surface text-success-foreground"
                    : "border-border bg-background text-muted-foreground",
              )}
            >
              <span className="block truncate">
                {isCompleted ? "✓ " : isCurrent ? "• " : ""}
                {item.label}
              </span>
            </li>
          );
        })}
      </ol>

      {status.counts && isMultiVariation ? (
        <dl
          aria-label="Variation group progress summary"
          className="grid grid-cols-2 gap-2.5 rounded-xl border border-border bg-secondary/35 p-3 text-xs sm:grid-cols-4"
        >
          <div>
            <dt className="text-muted-foreground">Requested</dt>
            <dd className="font-semibold tabular-nums text-foreground">
              {status.counts.requested_count}
            </dd>
          </div>
          <div>
            <dt className="text-muted-foreground">Available</dt>
            <dd className="font-semibold tabular-nums text-foreground">
              {status.counts.available_design_count}
            </dd>
          </div>
          <div>
            <dt className="text-muted-foreground">Completed / Failed</dt>
            <dd className="font-semibold tabular-nums text-foreground">
              {status.counts.terminal_count} / {status.counts.failed_count}
            </dd>
          </div>
          <div>
            <dt className="text-muted-foreground">Unresolved</dt>
            <dd className="font-semibold tabular-nums text-foreground">
              {status.counts.unresolved_count}
            </dd>
          </div>
        </dl>
      ) : null}

      {status.outcome_uncertain ? (
        <FormStatus
          tone="warning"
          title="Outcome uncertain — reconciliation required"
          message="The external AI provider did not confirm whether this request completed. Do not automatically resubmit to avoid duplicate charges."
        />
      ) : null}

      {errorPresentation ? (
        <FormError
          title={errorPresentation.title}
          message={errorPresentation.message}
        />
      ) : null}

      {cancelError ? <FormError message={cancelError} /> : null}
      {pollError ? <FormStatus tone="warning" message={pollError} /> : null}

      {terminal && status.status === "succeeded" ? (
        <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-border bg-secondary/45 px-4 py-3">
          <div className="space-y-0.5">
            <div className="flex flex-wrap items-center gap-2">
              <span className="type-body-sm font-semibold text-foreground">
                Design availability:
              </span>
              <Badge variant={availabilityMeta.variant}>
                {availabilityMeta.label}
              </Badge>
            </div>
            <p className="type-caption text-muted-foreground">
              {availabilityMeta.description}
            </p>
          </div>
          {status.design_availability === "available" &&
          primaryAvailableDesignId ? (
            <Button
              variant="primary"
              size="sm"
              onClick={() => onViewAvailableDesign(primaryAvailableDesignId)}
            >
              View Generated Design
            </Button>
          ) : null}
        </div>
      ) : null}

      <p className="type-caption text-muted-foreground tabular-nums">
        Generation ID: <code className="text-foreground">{status.generation_id}</code>
      </p>

      <GenerationCancellationDialog
        open={showCancelDialog}
        jobStatus={status.status}
        isCancelling={isCancelling}
        returnFocusRef={cancelTriggerRef}
        onClose={onCloseCancelDialog}
        onConfirmCancel={onConfirmCancel}
      />
    </Card>
  );
}
