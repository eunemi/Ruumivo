"use client";

import { Badge, Button } from "@/components/ui";
import type { FurnitureEditResponse } from "@/types/furniture-edits";

export interface DesignEditResultComparisonProps {
  readonly edit: FurnitureEditResponse;
  readonly onSelectResultRevision: (revisionId: string) => void;
}

/**
 * Displays separate technical, geometry, and edit quality outcomes for additions
 * and removals without inventing quality scores or auto-publishing rejected outputs.
 */
export function DesignEditResultComparison({
  edit,
  onSelectResultRevision,
}: DesignEditResultComparisonProps) {
  const canSelect =
    edit.resulting_revision_id !== null &&
    edit.technical_validation_status === "passed" &&
    edit.geometry_validation_status === "accepted" &&
    edit.edit_quality_status === "accepted";

  return (
    <div className="space-y-3 rounded-lg border border-border bg-surface p-3">
      <p className="type-caption font-semibold text-foreground">
        Source vs.{" "}
        {edit.operation_type === "add_furniture" ? "Added" : "Removed"} Revision
      </p>
      <div className="flex flex-wrap gap-1.5">
        <Badge variant={edit.technical_validation_status === "passed" ? "success" : "warning"}>
          Tech: {edit.technical_validation_status}
        </Badge>
        <Badge variant={edit.geometry_validation_status === "accepted" ? "success" : "warning"}>
          Geometry: {edit.geometry_validation_status.replace(/_/g, " ")}
        </Badge>
        <Badge variant={edit.edit_quality_status === "accepted" ? "success" : "warning"}>
          Quality: {edit.edit_quality_status.replace(/_/g, " ")}
        </Badge>
        <Badge variant="neutral">Mask: rectangular only</Badge>
      </div>
      {edit.background_reconstruction_note ? (
        <p className="type-caption text-muted-foreground">
          {edit.background_reconstruction_note}
        </p>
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
