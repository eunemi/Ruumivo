"use client";

import { FormError } from "@/components/auth/form-error";
import { Badge, Button, Card } from "@/components/ui";
import {
  DESIGN_AVAILABILITY_META,
  JOB_STATUS_META,
} from "@/lib/designer/status-presentation";
import { isTerminalJobStatus } from "@/lib/designer/validation";
import type {
  DesignerStyleOption,
  GeneratedDesignSummaryResponse,
  GenerationListResponse,
} from "@/types/designer";

export interface RecentGenerationHistoryProps {
  readonly history: GenerationListResponse | null;
  readonly availableDesigns: ReadonlyArray<GeneratedDesignSummaryResponse>;
  readonly stylesById: ReadonlyMap<string, DesignerStyleOption>;
  readonly activeGenerationId: string | null;
  readonly isLoading: boolean;
  readonly errorMessage: string | null;
  readonly backendConfigured: boolean;
  readonly onResumeGeneration: (generationId: string) => void;
  readonly onViewDesign: (designId: string) => void;
  readonly onChangePage: (nextPage: number) => void;
  readonly onRefresh: () => void;
}

function formatHistoryTimestamp(isoDate: string): string {
  const parsed = new Date(isoDate);
  if (Number.isNaN(parsed.getTime())) {
    return isoDate;
  }
  return new Intl.DateTimeFormat("en-IN", {
    day: "numeric",
    month: "short",
    year: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  }).format(parsed);
}

/**
 * Lightweight paginated room generation history sourced exclusively from FastAPI.
 * Does not implement save, share, download, or full Saved Designs library features.
 */
export function RecentGenerationHistory({
  history,
  availableDesigns,
  stylesById,
  activeGenerationId,
  isLoading,
  errorMessage,
  backendConfigured,
  onResumeGeneration,
  onViewDesign,
  onChangePage,
  onRefresh,
}: RecentGenerationHistoryProps) {
  const designByGenerationId = new Map<string, GeneratedDesignSummaryResponse>();
  for (const d of availableDesigns) {
    if (d.availability_status === "available") {
      designByGenerationId.set(d.generation_id, d);
    }
  }

  return (
    <Card padding="md" elevation="sm" className="space-y-4 bg-surface">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="space-y-1">
          <h2 className="type-h3 text-foreground">Recent Generation History</h2>
          <p className="type-caption text-muted-foreground">
            Track active requests or open available concepts created for this
            room.
          </p>
        </div>

        {backendConfigured ? (
          <Button
            variant="ghost"
            size="sm"
            disabled={isLoading}
            onClick={onRefresh}
          >
            {isLoading ? "Refreshing..." : "Refresh History"}
          </Button>
        ) : null}
      </div>

      {errorMessage ? <FormError message={errorMessage} /> : null}

      {!backendConfigured ? (
        <p className="type-body-sm rounded-xl border border-border bg-secondary/35 px-4 py-3 text-muted-foreground">
          Connect the FastAPI backend to load generation history for this room.
        </p>
      ) : !history || history.items.length === 0 ? (
        <p className="type-body-sm rounded-xl border border-border bg-secondary/35 px-4 py-3 text-muted-foreground">
          No generation requests have been submitted for this room yet.
        </p>
      ) : (
        <div className="space-y-3">
          <ul className="divide-y divide-border rounded-xl border border-border bg-background">
            {history.items.map((item) => {
              const jobMeta = JOB_STATUS_META[item.status];
              const availMeta =
                DESIGN_AVAILABILITY_META[item.design_availability];
              const styleObj = item.interior_style_id
                ? stylesById.get(item.interior_style_id)
                : undefined;
              const styleLabel = styleObj
                ? styleObj.name
                : item.interior_style_id
                  ? `Style ${item.interior_style_id.slice(0, 8)}…`
                  : "Saved Style";
              const matchingDesign = designByGenerationId.get(
                item.generation_id,
              );
              const isTerminal = isTerminalJobStatus(item.status);
              const isSelected = activeGenerationId === item.generation_id;

              return (
                <li
                  key={item.generation_id}
                  className="flex flex-col justify-between gap-3 p-4 sm:flex-row sm:items-center"
                >
                  <div className="min-w-0 space-y-1.5">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="font-serif text-base font-medium text-foreground">
                        {styleLabel}
                      </span>
                      <Badge variant={jobMeta.variant}>{jobMeta.label}</Badge>
                      {item.design_availability !== "none" &&
                      item.design_availability !== "pending" ? (
                        <Badge variant={availMeta.variant}>
                          {availMeta.label}
                        </Badge>
                      ) : null}
                      {item.outcome_uncertain ? (
                        <Badge variant="warning">Outcome Uncertain</Badge>
                      ) : null}
                    </div>
                    <p className="type-caption text-muted-foreground tabular-nums">
                      Submitted {formatHistoryTimestamp(item.created_at)}
                    </p>
                  </div>

                  <div className="flex shrink-0 flex-wrap items-center gap-2">
                    {!isTerminal ? (
                      <Button
                        variant={isSelected ? "secondary" : "primary"}
                        size="sm"
                        onClick={() => onResumeGeneration(item.generation_id)}
                      >
                        {isSelected ? "Tracking Live" : "Resume Status"}
                      </Button>
                    ) : null}

                    {item.design_availability === "available" &&
                    matchingDesign ? (
                      <Button
                        variant="outline"
                        size="sm"
                        onClick={() => onViewDesign(matchingDesign.design_id)}
                      >
                        View Design
                      </Button>
                    ) : null}
                  </div>
                </li>
              );
            })}
          </ul>

          {history.pagination.total_pages > 1 ? (
            <div className="flex items-center justify-between gap-3 pt-1">
              <Button
                variant="outline"
                size="sm"
                disabled={isLoading || !history.pagination.has_previous}
                onClick={() => onChangePage(history.pagination.page - 1)}
              >
                Previous
              </Button>
              <span className="type-caption text-muted-foreground tabular-nums">
                Page {history.pagination.page} of{" "}
                {history.pagination.total_pages}
              </span>
              <Button
                variant="outline"
                size="sm"
                disabled={isLoading || !history.pagination.has_next}
                onClick={() => onChangePage(history.pagination.page + 1)}
              >
                Next
              </Button>
            </div>
          ) : null}
        </div>
      )}
    </Card>
  );
}
