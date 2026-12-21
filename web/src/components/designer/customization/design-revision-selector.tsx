"use client";

import { Badge, Button } from "@/components/ui";
import type { DesignRevisionResponse } from "@/types/customization";

export interface DesignRevisionSelectorProps {
  readonly revisions: ReadonlyArray<DesignRevisionResponse>;
  readonly currentRevisionId: string | null;
  readonly sessionArchived: boolean;
  readonly busy: boolean;
  readonly onSelectRevision: (revisionId: string) => void;
}

/**
 * Displays immutable branching design revision history with non-destructive OCC selection.
 * Selecting an earlier revision never deletes newer revisions or generated design images.
 */
export function DesignRevisionSelector({
  revisions,
  currentRevisionId,
  sessionArchived,
  busy,
  onSelectRevision,
}: DesignRevisionSelectorProps) {
  if (revisions.length === 0) {
    return (
      <div className="rounded-xl border border-dashed border-border bg-background/50 p-4 text-center">
        <p className="type-body-sm text-muted-foreground">
          No immutable revisions recorded yet.
        </p>
      </div>
    );
  }

  return (
    <section
      aria-labelledby="revision-history-heading"
      className="space-y-3 rounded-xl border border-border bg-background/60 p-4 sm:p-5"
    >
      <div className="space-y-0.5">
        <h2 id="revision-history-heading" className="type-label text-foreground">
          Design Revision History ({revisions.length})
        </h2>
        <p className="type-caption text-muted-foreground">
          Original designs remain immutable. Switching revisions preserves all
          historical outputs and never triggers paid AI requests.
        </p>
      </div>

      <ul className="space-y-2">
        {revisions.map((rev) => {
          const isCurrent = rev.id === currentRevisionId;
          const canSelect =
            !isCurrent && !sessionArchived && rev.revision_status === "available" && !busy;
          return (
            <li
              key={rev.id}
              className={`flex flex-col justify-between gap-3 rounded-lg border p-3 sm:flex-row sm:items-center ${
                isCurrent
                  ? "border-primary bg-primary/8"
                  : "border-border bg-surface"
              }`}
            >
              <div className="space-y-1">
                <div className="flex flex-wrap items-center gap-2">
                  <span className="font-sans text-sm font-semibold text-foreground tabular-nums">
                    Revision {rev.revision_number}
                  </span>
                  {rev.is_initial_revision ? (
                    <Badge variant="neutral">Original Base Design</Badge>
                  ) : null}
                  {isCurrent ? (
                    <Badge variant="success">Current</Badge>
                  ) : (
                    <Badge
                      variant={
                        rev.revision_status === "available" ? "neutral" : "warning"
                      }
                    >
                      {rev.revision_status}
                    </Badge>
                  )}
                </div>
                <p className="type-caption text-muted-foreground">
                  Recognition state: {rev.recognition_state.replace("_", " ")}
                  {rev.parent_revision_id
                    ? ` · Branch from ${rev.parent_revision_id.slice(0, 8)}…`
                    : ""}
                </p>
              </div>
              {isCurrent ? (
                <span className="type-caption font-medium text-primary">
                  Active
                </span>
              ) : (
                <Button
                  variant="outline"
                  size="sm"
                  disabled={!canSelect}
                  onClick={() => onSelectRevision(rev.id)}
                  className="shrink-0 rounded-[4px]"
                >
                  Select Revision
                </Button>
              )}
            </li>
          );
        })}
      </ul>
    </section>
  );
}
