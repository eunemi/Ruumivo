"use client";

import type { RenderedImageRect } from "@/lib/designer/hotspots";
import { normalizedBoxToPixels } from "@/lib/designer/selection";
import type { PlacementWarning } from "@/types/furniture-edits";
import type { NormalizedBoundingBox } from "@/types/furniture-recognition";

export interface FurniturePlacementOverlayProps {
  readonly rect: RenderedImageRect;
  readonly placementBox: NormalizedBoundingBox;
  readonly warnings: ReadonlyArray<PlacementWarning>;
  readonly label?: string;
}

/**
 * Displays an image-aligned proposed placement guide region (PART 14.4).
 * Explicitly labelled as a non-scaled rectangular placement guide — never a
 * product rendering, segmentation mask, or physical clearance measurement.
 */
export function FurniturePlacementOverlay({
  rect,
  placementBox,
  warnings,
  label = "Proposed placement guide",
}: FurniturePlacementOverlayProps) {
  const px = normalizedBoxToPixels(placementBox, rect);
  if (!px) return null;
  const hasBlocking = warnings.some((w) => w.severity === "blocking");
  const hasWarning = warnings.length > 0;

  return (
    <div
      style={{
        left: px.left,
        top: px.top,
        width: px.width,
        height: px.height,
      }}
      role="note"
      aria-label={`${label}. Not a physically scaled preview or accurate product rendering.`}
      className={`pointer-events-none absolute rounded-sm border-2 border-dashed ${
        hasBlocking
          ? "border-error bg-error/15"
          : hasWarning
            ? "border-warning bg-warning/15"
            : "border-primary bg-primary/12"
      }`}
    >
      <span
        className={`absolute -top-6 left-0 max-w-full truncate rounded px-1.5 py-0.5 font-sans text-[10px] font-semibold ${
          hasBlocking
            ? "bg-error text-surface"
            : hasWarning
              ? "bg-warning text-foreground"
              : "bg-primary text-primary-foreground"
        }`}
      >
        {label} (not to scale)
      </span>
    </div>
  );
}
