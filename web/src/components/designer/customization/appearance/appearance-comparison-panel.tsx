"use client";

import { Badge, Button } from "@/components/ui";
import {
  APPEARANCE_EDIT_STAGES,
  type FurnitureAppearanceEditResponse,
} from "@/types/appearance";

export interface AppearanceComparisonPanelProps {
  readonly edit: FurnitureAppearanceEditResponse;
  readonly cancelling: boolean;
  readonly onCancel: () => void;
  readonly onSelectResultRevision: (revisionId: string) => void;
}

/**
 * Displays actual 10-stage appearance edit status (zero fake percentages) and
 * separate Technical, Geometry, and Appearance quality outcomes (PART 14.5).
 */
export function AppearanceComparisonPanel({
  edit,
  cancelling,
  onCancel,
  onSelectResultRevision,
}: AppearanceComparisonPanelProps) {
  const isTerminal =
    edit.status === "succeeded" ||
    edit.status === "failed" ||
    edit.status === "rejected" ||
    edit.status === "cancelled" ||
    edit.status === "reconciliation_required";

  const canSelect =
    edit.resulting_revision_id !== null &&
    edit.technical_validation_status === "passed" &&
    edit.geometry_validation_status === "accepted" &&
    edit.appearance_quality_status === "accepted";

  return (
    <div className="space-y-3 rounded-lg border border-border bg-background/70 p-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap items-center gap-2">
          <span className="font-sans text-xs font-semibold text-foreground">
            {edit.operation_type.replace(/_/g, " ")} status:
          </span>
          <Badge
            variant={
              edit.status === "succeeded"
                ? "success"
                : edit.status === "reconciliation_required" ||
                    edit.status === "rejected" ||
                    edit.status === "failed"
                  ? "warning"
                  : "neutral"
            }
          >
            {edit.status.replace(/_/g, " ")}
          </Badge>
        </div>
        {!isTerminal ? (
          <Button
            variant="outline"
            size="sm"
            disabled={cancelling}
            onClick={onCancel}
            className="rounded-[4px]"
          >
            {cancelling ? "Cancelling…" : "Cancel"}
          </Button>
        ) : null}
      </div>

      <ol className="grid grid-cols-1 gap-1 text-xs sm:grid-cols-2">
        {APPEARANCE_EDIT_STAGES.map((stage) => {
          const done = edit.stage_history.includes(stage);
          const active = edit.stage === stage && !isTerminal;
          return (
            <li
              key={stage}
              className={`rounded px-2 py-1 ${
                active
                  ? "bg-primary/15 font-semibold text-foreground"
                  : done
                    ? "bg-success-surface text-success"
                    : "text-muted-foreground"
              }`}
            >
              {done ? "✓ " : active ? "… " : "○ "}
              {stage.replace(/_/g, " ")}
            </li>
          );
        })}
      </ol>

      <div className="flex flex-wrap gap-1.5">
        <Badge variant={edit.technical_validation_status === "passed" ? "success" : "warning"}>
          Tech: {edit.technical_validation_status}
        </Badge>
        <Badge variant={edit.geometry_validation_status === "accepted" ? "success" : "warning"}>
          Geometry: {edit.geometry_validation_status.replace(/_/g, " ")}
        </Badge>
        <Badge variant={edit.appearance_quality_status === "accepted" ? "success" : "warning"}>
          Appearance: {edit.appearance_quality_status.replace(/_/g, " ")}
        </Badge>
        <Badge variant="neutral">Mask: rectangular only</Badge>
      </div>

      {edit.color_disclaimer ? (
        <p className="type-caption text-muted-foreground">{edit.color_disclaimer}</p>
      ) : null}
      {edit.reconciliation_required ? (
        <p className="type-caption text-warning">
          Provider billing outcome is uncertain after a timeout. Automatic retry
          is blocked to prevent duplicate charges.
        </p>
      ) : null}
      {edit.error_message ? (
        <p className="type-caption text-error">{edit.error_message}</p>
      ) : null}

      <p className="type-caption text-muted-foreground tabular-nums">
        Source rev: {edit.source_revision_id.slice(0, 8)}…
        {edit.resulting_revision_id ? ` → New rev: ${edit.resulting_revision_id.slice(0, 8)}…` : ""}
      </p>

      {canSelect && edit.resulting_revision_id ? (
        <Button
          variant="primary"
          size="sm"
          onClick={() => onSelectResultRevision(edit.resulting_revision_id!)}
          className="rounded-[4px]"
        >
          Switch to Accepted Revision
        </Button>
      ) : (
        <p className="type-caption text-muted-foreground">
          Unvalidated, review-required, or rejected outputs are never
          auto-published as the active design revision.
        </p>
      )}
    </div>
  );
}
