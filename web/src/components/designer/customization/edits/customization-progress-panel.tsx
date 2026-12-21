"use client";

import { Badge, Button } from "@/components/ui";
import {
  FURNITURE_EDIT_STAGES,
  type FurnitureEditResponse,
} from "@/types/furniture-edits";

export interface CustomizationProgressPanelProps {
  readonly edit: FurnitureEditResponse;
  readonly onCancel: () => void;
  readonly cancelling: boolean;
}

/**
 * Displays actual durable addition/removal execution stages without fake percentages.
 * Marks `preparing_reference_image` as not applicable for `remove_furniture`.
 */
export function CustomizationProgressPanel({
  edit,
  onCancel,
  cancelling,
}: CustomizationProgressPanelProps) {
  const isTerminal =
    edit.status === "succeeded" ||
    edit.status === "failed" ||
    edit.status === "rejected" ||
    edit.status === "cancelled" ||
    edit.status === "reconciliation_required";

  const visibleStages =
    edit.operation_type === "remove_furniture"
      ? FURNITURE_EDIT_STAGES.filter((s) => s !== "preparing_reference_image")
      : FURNITURE_EDIT_STAGES;

  return (
    <div className="space-y-3 rounded-lg border border-border bg-background/70 p-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap items-center gap-2">
          <span className="font-sans text-xs font-semibold text-foreground">
            Edit status:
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
        {visibleStages.map((stage) => {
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

      {edit.reconciliation_required ? (
        <p className="type-caption text-warning">
          Provider billing outcome is uncertain after a timeout. Automatic retry
          is blocked to prevent duplicate charges.
        </p>
      ) : null}
      {edit.error_message ? (
        <p className="type-caption text-error">{edit.error_message}</p>
      ) : null}
    </div>
  );
}
