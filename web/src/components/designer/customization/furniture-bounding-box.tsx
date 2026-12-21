"use client";

import type { NormalizedBoundingBox } from "@/types/furniture-recognition";
import { normalizedBoxToPixels } from "@/lib/designer/selection";
import type { RenderedImageRect } from "@/lib/designer/hotspots";

export interface FurnitureBoundingBoxProps {
  readonly objectId: string;
  readonly index: number;
  readonly label: string;
  readonly box: NormalizedBoundingBox;
  readonly rect: RenderedImageRect;
  readonly isSelected: boolean;
  readonly variant: "recognized" | "manual";
  readonly onSelect?: () => void;
}

/**
 * Accessible validated bounding-box overlay inside the rendered `object-contain` image rect.
 * Solid border = AI-recognized object region; dashed border = user-defined manual rectangle
 * (explicitly NOT pixel-accurate segmentation).
 */
export function FurnitureBoundingBox({
  objectId,
  index,
  label,
  box,
  rect,
  isSelected,
  variant,
  onSelect,
}: FurnitureBoundingBoxProps) {
  const px = normalizedBoxToPixels(box, rect);
  if (!px) {
    return null;
  }

  const isManual = variant === "manual";
  const borderClass = isManual
    ? "border-dashed border-accent bg-accent/10"
    : isSelected
      ? "border-solid border-primary bg-primary/12 ring-2 ring-primary/45"
      : "border-solid border-primary/70 bg-transparent hover:bg-primary/8";

  return (
    <button
      type="button"
      data-bbox-object-id={objectId}
      aria-pressed={isSelected}
      aria-label={
        isManual
          ? "User-defined rectangular region (not AI-recognized)"
          : `Region ${index}: ${label}`
      }
      onClick={onSelect}
      style={{
        left: `${px.left}px`,
        top: `${px.top}px`,
        width: `${px.width}px`,
        height: `${px.height}px`,
        zIndex: isSelected ? 25 : isManual ? 28 : 15,
      }}
      className={`absolute border-2 transition-colors motion-reduce:transition-none focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring ${borderClass}`}
    >
      <span
        aria-hidden="true"
        className={`absolute -top-6 left-0 inline-flex items-center gap-1 whitespace-nowrap rounded px-1.5 py-0.5 text-[11px] font-semibold shadow-[var(--shadow-subtle)] ${
          isManual
            ? "bg-accent text-accent-foreground"
            : isSelected
              ? "bg-primary text-primary-foreground"
              : "border border-border bg-surface/95 text-foreground"
        }`}
      >
        {isManual ? (
          "User region"
        ) : (
          <>
            <span className="tabular-nums">{index}.</span> {label}
          </>
        )}
      </span>
    </button>
  );
}
