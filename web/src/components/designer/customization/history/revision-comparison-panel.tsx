"use client";

import { useState } from "react";
import { PrivateBeforeAfterSlider } from "@/components/designer/comparison/before-after-slider";
import { SideBySideComparison } from "@/components/designer/comparison/side-by-side-comparison";
import { useComparisonPosition } from "@/components/designer/comparison/use-comparison-position";
import { Badge, Button } from "@/components/ui";
import { isSafePrivateImageUrl } from "@/lib/designer/validation";
import type { RevisionHistoryItem } from "@/types/revision-history";

export interface RevisionComparisonPanelProps {
  readonly leftRevision: RevisionHistoryItem;
  readonly rightRevision: RevisionHistoryItem;
  readonly leftImageUrl: string | null;
  readonly rightImageUrl: string | null;
  readonly aspectRatioCompatible?: boolean;
  readonly onClose: () => void;
  readonly onLeftImageError?: () => void;
  readonly onRightImageError?: () => void;
}

/**
 * Reuses PART 12.10 PrivateBeforeAfterSlider and SideBySideComparison for comparing
 * two authorized revisions in the same session without stretching or public caching.
 */
export function RevisionComparisonPanel({
  leftRevision,
  rightRevision,
  leftImageUrl,
  rightImageUrl,
  aspectRatioCompatible = true,
  onClose,
  onLeftImageError = () => {},
  onRightImageError = () => {},
}: RevisionComparisonPanelProps) {
  const [mode, setMode] = useState<"slider" | "side_by_side">(
    aspectRatioCompatible ? "slider" : "side_by_side",
  );
  const controller = useComparisonPosition(50);

  const safeLeft = leftImageUrl && isSafePrivateImageUrl(leftImageUrl) ? leftImageUrl : null;
  const safeRight = rightImageUrl && isSafePrivateImageUrl(rightImageUrl) ? rightImageUrl : null;
  const canSlider = Boolean(safeLeft && safeRight && aspectRatioCompatible);

  return (
    <section
      aria-labelledby="rev-compare-heading"
      className="space-y-3 rounded-xl border border-border bg-surface p-4"
    >
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-border pb-2.5">
        <div className="space-y-0.5">
          <h3 id="rev-compare-heading" className="type-label text-foreground">
            Compare Revisions
          </h3>
          <p className="type-caption text-muted-foreground tabular-nums">
            Rev {leftRevision.revision_number} ({leftRevision.operation_description}) vs. Rev{" "}
            {rightRevision.revision_number} ({rightRevision.operation_description})
          </p>
        </div>
        <div className="flex flex-wrap gap-1.5">
          <Button
            variant={mode === "slider" ? "primary" : "outline"}
            size="sm"
            disabled={!canSlider}
            onClick={() => setMode("slider")}
            className="rounded-[4px]"
          >
            Slider
          </Button>
          <Button
            variant={mode === "side_by_side" ? "primary" : "outline"}
            size="sm"
            onClick={() => setMode("side_by_side")}
            className="rounded-[4px]"
          >
            Side by Side
          </Button>
          <Button variant="outline" size="sm" onClick={onClose} className="rounded-[4px]">
            Close
          </Button>
        </div>
      </div>

      {!safeLeft || !safeRight ? (
        <div className="rounded-lg border border-dashed border-border bg-background/50 p-4 text-center">
          <Badge variant="warning">Signed preview unavailable</Badge>
          <p className="mt-1 type-caption text-muted-foreground">
            One or both revision images do not have an active private signed URL right now.
            Historical images are never substituted with unrelated files.
          </p>
        </div>
      ) : mode === "slider" && canSlider ? (
        <PrivateBeforeAfterSlider
          beforeSrc={safeLeft}
          afterSrc={safeRight}
          beforeAlt={`Revision ${leftRevision.revision_number}: ${leftRevision.operation_description}`}
          afterAlt={`Revision ${rightRevision.revision_number}: ${rightRevision.operation_description}`}
          containerAspectRatio="4 / 3"
          controller={controller}
          beforeLabel={`Rev ${leftRevision.revision_number}`}
          afterLabel={`Rev ${rightRevision.revision_number}`}
          onBeforeError={onLeftImageError}
          onAfterError={onRightImageError}
        />
      ) : (
        <SideBySideComparison
          beforeSrc={safeLeft}
          afterSrc={safeRight}
          beforeAlt={`Revision ${leftRevision.revision_number}: ${leftRevision.operation_description}`}
          afterAlt={`Revision ${rightRevision.revision_number}: ${rightRevision.operation_description}`}
          sourceDimensions={null}
          generatedDimensions="Revision frame"
          sourceVersionLabel={`Rev ${leftRevision.revision_number} · ${leftRevision.operation_description}`}
          alignmentReason={
            aspectRatioCompatible
              ? null
              : "Aspect ratio differs between selected revisions; showing side-by-side to prevent distortion."
          }
          onBeforeError={onLeftImageError}
          onAfterError={onRightImageError}
        />
      )}
    </section>
  );
}
