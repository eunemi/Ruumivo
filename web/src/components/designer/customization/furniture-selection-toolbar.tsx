"use client";

import { Badge, Button } from "@/components/ui";
import { MAX_ZOOM_SCALE, MIN_ZOOM_SCALE } from "@/lib/designer/selection";
import type { SelectionInteractionMode } from "@/types/selection";

export interface FurnitureSelectionToolbarProps {
  readonly mode: SelectionInteractionMode;
  readonly zoom: number;
  readonly overlaysVisible: boolean;
  readonly hasManualRegion: boolean;
  readonly revisionNumber: number | null;
  readonly recognizedCount: number;
  readonly onChangeMode: (mode: SelectionInteractionMode) => void;
  readonly onZoomIn: () => void;
  readonly onZoomOut: () => void;
  readonly onResetZoom: () => void;
  readonly onToggleOverlays: () => void;
  readonly onClearManualRegion: () => void;
}

/**
 * Top customization selection toolbar with mode switcher, zoom controls,
 * overlay visibility toggle, clear manual region action, and revision badge.
 */
export function FurnitureSelectionToolbar({
  mode,
  zoom,
  overlaysVisible,
  hasManualRegion,
  revisionNumber,
  recognizedCount,
  onChangeMode,
  onZoomIn,
  onZoomOut,
  onResetZoom,
  onToggleOverlays,
  onClearManualRegion,
}: FurnitureSelectionToolbarProps) {
  return (
    <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-border bg-surface p-3 shadow-[var(--shadow-subtle)]">
      <div
        role="group"
        aria-label="Selection interaction mode"
        className="flex flex-wrap items-center gap-1.5"
      >
        <Button
          variant={mode === "select" ? "primary" : "outline"}
          size="sm"
          aria-pressed={mode === "select"}
          onClick={() => onChangeMode("select")}
          className="rounded-[4px]"
        >
          Select Item
        </Button>
        <Button
          variant={mode === "draw_manual" ? "primary" : "outline"}
          size="sm"
          aria-pressed={mode === "draw_manual"}
          onClick={() => onChangeMode("draw_manual")}
          className="rounded-[4px]"
        >
          Draw Region
        </Button>
        <Button
          variant={mode === "pan" ? "primary" : "outline"}
          size="sm"
          aria-pressed={mode === "pan"}
          disabled={zoom <= MIN_ZOOM_SCALE}
          onClick={() => onChangeMode("pan")}
          className="rounded-[4px]"
        >
          Pan
        </Button>
      </div>

      <div className="flex flex-wrap items-center gap-2">
        <div
          role="group"
          aria-label="Image zoom controls"
          className="inline-flex items-center overflow-hidden rounded-[4px] border border-border bg-background"
        >
          <button
            type="button"
            aria-label="Zoom out"
            disabled={zoom <= MIN_ZOOM_SCALE}
            onClick={onZoomOut}
            className="min-h-9 min-w-9 px-2 text-sm font-semibold text-foreground disabled:opacity-40 focus-visible:outline-2 focus-visible:outline-offset-[-2px] focus-visible:outline-ring"
          >
            −
          </button>
          <span className="border-x border-border px-2.5 text-xs font-medium text-foreground tabular-nums">
            {Math.round(zoom * 100)}%
          </span>
          <button
            type="button"
            aria-label="Zoom in"
            disabled={zoom >= MAX_ZOOM_SCALE}
            onClick={onZoomIn}
            className="min-h-9 min-w-9 px-2 text-sm font-semibold text-foreground disabled:opacity-40 focus-visible:outline-2 focus-visible:outline-offset-[-2px] focus-visible:outline-ring"
          >
            +
          </button>
        </div>

        <Button
          variant="outline"
          size="sm"
          onClick={onResetZoom}
          disabled={zoom === MIN_ZOOM_SCALE}
          className="rounded-[4px]"
        >
          Fit / Reset
        </Button>
        <Button
          variant="outline"
          size="sm"
          aria-pressed={overlaysVisible}
          onClick={onToggleOverlays}
          className="rounded-[4px]"
        >
          {overlaysVisible ? "Hide Overlays" : "Show Overlays"}
        </Button>
        {hasManualRegion ? (
          <Button
            variant="outline"
            size="sm"
            onClick={onClearManualRegion}
            className="rounded-[4px]"
          >
            Clear Region
          </Button>
        ) : null}
        <Badge variant="neutral">
          {revisionNumber !== null ? `Rev ${revisionNumber}` : "Base Design"} ·{" "}
          {recognizedCount} recognized
        </Badge>
      </div>
    </div>
  );
}
