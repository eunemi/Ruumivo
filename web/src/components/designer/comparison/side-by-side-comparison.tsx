"use client";

import { FormStatus } from "@/components/auth/form-status";
import { Badge } from "@/components/ui";

export interface SideBySideComparisonProps {
  readonly beforeSrc: string;
  readonly afterSrc: string;
  readonly beforeAlt: string;
  readonly afterAlt: string;
  readonly sourceDimensions: string | null;
  readonly generatedDimensions: string;
  readonly sourceVersionLabel: string;
  readonly alignmentReason: string | null;
  readonly onBeforeError: () => void;
  readonly onAfterError: () => void;
}

/**
 * Responsive side-by-side comparison preserving complete image frames without cropping or distortion.
 */
export function SideBySideComparison({
  beforeSrc,
  afterSrc,
  beforeAlt,
  afterAlt,
  sourceDimensions,
  generatedDimensions,
  sourceVersionLabel,
  alignmentReason,
  onBeforeError,
  onAfterError,
}: SideBySideComparisonProps) {
  return (
    <div className="space-y-4">
      {alignmentReason ? (
        <FormStatus
          tone="info"
          title="Showing side-by-side view for honest framing"
          message={alignmentReason}
        />
      ) : null}

      <div className="grid gap-4 md:grid-cols-2">
        <figure className="space-y-2 rounded-2xl border border-border bg-secondary/35 p-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <Badge variant="neutral">Before · Original</Badge>
            <span className="type-caption tabular-nums text-muted-foreground">
              {sourceVersionLabel}
              {sourceDimensions ? ` · ${sourceDimensions}` : ""}
            </span>
          </div>
          <div className="relative aspect-[4/3] w-full overflow-hidden rounded-xl border border-border bg-background">
            {/* eslint-disable-next-line @next/next/no-img-element */}
            <img
              src={beforeSrc}
              alt={beforeAlt}
              referrerPolicy="no-referrer"
              decoding="async"
              onError={onBeforeError}
              className="h-full w-full object-contain"
            />
          </div>
        </figure>

        <figure className="space-y-2 rounded-2xl border border-border bg-secondary/35 p-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <Badge variant="primary">After · Generated</Badge>
            <span className="type-caption tabular-nums text-muted-foreground">
              {generatedDimensions}
            </span>
          </div>
          <div className="relative aspect-[4/3] w-full overflow-hidden rounded-xl border border-border bg-background">
            {/* eslint-disable-next-line @next/next/no-img-element */}
            <img
              src={afterSrc}
              alt={afterAlt}
              referrerPolicy="no-referrer"
              decoding="async"
              onError={onAfterError}
              className="h-full w-full object-contain"
            />
          </div>
        </figure>
      </div>
    </div>
  );
}
