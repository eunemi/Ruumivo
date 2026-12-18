import { Badge } from "@/components/ui";
import { GEOMETRY_CATEGORY_STATUS_META } from "@/lib/designer/comparison";
import { getGeometryStatusPresentation } from "@/lib/designer/status-presentation";
import type { ComparisonGeometrySummary } from "@/types/comparison";

export interface GeometryValidationSummaryProps {
  readonly geometry: ComparisonGeometrySummary;
}

/**
 * Displays actual backend geometry validation findings and category statuses without
 * inventing numerical accuracy percentages or claiming physical engineering verification.
 */
export function GeometryValidationSummary({
  geometry,
}: GeometryValidationSummaryProps) {
  const overallMeta = getGeometryStatusPresentation(geometry.acceptance_status);

  return (
    <div className="space-y-4 rounded-xl border border-border bg-background p-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="space-y-0.5">
          <h3 className="type-h4 text-foreground">
            Architectural Consistency Check
          </h3>
          <p className="type-caption text-muted-foreground">
            Method: {geometry.evaluation_method.replace(/_/g, " ")}
          </p>
        </div>
        {overallMeta ? (
          <Badge variant={overallMeta.variant}>{overallMeta.label}</Badge>
        ) : null}
      </div>

      {overallMeta ? (
        <p className="type-body-sm text-muted-foreground">
          {overallMeta.description}
        </p>
      ) : null}

      {geometry.categories.length > 0 ? (
        <ul
          aria-label="Structural evaluation categories"
          className="grid gap-2.5 sm:grid-cols-2"
        >
          {geometry.categories.map((cat) => {
            const meta = GEOMETRY_CATEGORY_STATUS_META[cat.status];
            return (
              <li
                key={cat.category}
                className="flex flex-col gap-1 rounded-lg border border-border bg-surface p-3"
              >
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <span className="font-sans text-xs font-semibold text-foreground">
                    {cat.label}
                  </span>
                  <Badge variant={meta.variant} className="text-[11px]">
                    {meta.label}
                  </Badge>
                </div>
                <span className="type-caption text-muted-foreground">
                  {cat.summary}
                </span>
              </li>
            );
          })}
        </ul>
      ) : (
        <p className="type-caption rounded-lg border border-border bg-surface px-3 py-2.5 text-muted-foreground">
          Detailed structural category findings have not been evaluated for this
          design yet.
        </p>
      )}

      {geometry.warnings.length > 0 ? (
        <div className="space-y-1 rounded-lg border border-warning-border bg-warning-surface px-3.5 py-2.5 text-xs text-warning-foreground">
          <p className="font-semibold">Warnings</p>
          <ul className="list-disc space-y-0.5 pl-4">
            {geometry.warnings.map((w) => (
              <li key={w}>{w}</li>
            ))}
          </ul>
        </div>
      ) : null}

      <p className="type-caption text-muted-foreground">
        {geometry.disclaimer} Exact physical measurements, construction
        feasibility, and structural engineering approval are never verified by
        2D visual comparisons.
      </p>
    </div>
  );
}
