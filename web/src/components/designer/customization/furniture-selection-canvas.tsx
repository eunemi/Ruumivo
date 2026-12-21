"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import { FurniturePlacementOverlay } from "@/components/designer/customization/edits/furniture-placement-overlay";
import { FurnitureSelectionOverlay } from "@/components/designer/customization/furniture-selection-overlay";
import { computeContainedImageRect } from "@/lib/designer/selection";
import type { PlacementWarning } from "@/types/furniture-edits";
import type { NormalizedBoundingBox } from "@/types/furniture-recognition";
import type { FurnitureObjectRecommendationItem } from "@/types/furniture-recommendations";
import type { SelectionInteractionMode } from "@/types/selection";

export interface FurnitureSelectionCanvasProps {
  readonly imageUrl: string | null;
  readonly alt: string;
  readonly naturalWidth: number | null;
  readonly naturalHeight: number | null;
  readonly imageError: string | null;
  readonly zoom: number;
  readonly mode: SelectionInteractionMode;
  readonly overlaysVisible: boolean;
  readonly items: ReadonlyArray<FurnitureObjectRecommendationItem>;
  readonly selectedObjectId: string | null;
  readonly manualBox: NormalizedBoundingBox | null;
  readonly placementGuideBox?: NormalizedBoundingBox | null;
  readonly placementWarnings?: ReadonlyArray<PlacementWarning>;
  readonly onSelectObject: (objectId: string) => void;
  readonly onChangeManualBox: (box: NormalizedBoundingBox | null) => void;
  readonly onImageError: () => void;
}

/**
 * Interactive design image canvas maintaining exact `object-contain` rect mapping
 * across responsive resizing, letterboxing, zoom, and scroll/pan without modifying the image.
 */
export function FurnitureSelectionCanvas({
  imageUrl,
  alt,
  naturalWidth,
  naturalHeight,
  imageError,
  zoom,
  mode,
  overlaysVisible,
  items,
  selectedObjectId,
  manualBox,
  placementGuideBox = null,
  placementWarnings = [],
  onSelectObject,
  onChangeManualBox,
  onImageError,
}: FurnitureSelectionCanvasProps) {
  const scrollRef = useRef<HTMLDivElement>(null);
  const stageRef = useRef<HTMLDivElement>(null);
  const [stageSize, setStageSize] = useState({ width: 0, height: 0 });
  const [loadedNatural, setLoadedNatural] = useState<{
    width: number;
    height: number;
  } | null>(null);
  const panOriginRef = useRef<{
    x: number;
    y: number;
    scrollLeft: number;
    scrollTop: number;
  } | null>(null);

  useEffect(() => {
    const el = stageRef.current;
    if (!el || typeof ResizeObserver === "undefined") {
      return;
    }
    const update = () => {
      const r = el.getBoundingClientRect();
      setStageSize({ width: r.width, height: r.height });
    };
    update();
    const obs = new ResizeObserver(update);
    obs.observe(el);
    return () => obs.disconnect();
  }, [imageUrl, zoom]);

  const effectiveWidth = loadedNatural?.width ?? naturalWidth ?? 0;
  const effectiveHeight = loadedNatural?.height ?? naturalHeight ?? 0;

  const containedRect = useMemo(
    () =>
      computeContainedImageRect({
        containerWidth: stageSize.width,
        containerHeight: stageSize.height,
        naturalWidth: effectiveWidth,
        naturalHeight: effectiveHeight,
      }),
    [effectiveHeight, effectiveWidth, stageSize.height, stageSize.width],
  );

  if (!imageUrl) {
    return (
      <div className="flex aspect-[4/3] w-full items-center justify-center rounded-2xl border border-border bg-secondary/45 p-6 text-center">
        <p className="type-body-sm max-w-sm text-muted-foreground">
          {imageError ??
            "Design image preview requires a configured backend and authorized session."}
        </p>
      </div>
    );
  }

  return (
    <div className="space-y-2">
      <div
        ref={scrollRef}
        onPointerDown={(event) => {
          if (mode !== "pan" || !scrollRef.current) return;
          panOriginRef.current = {
            x: event.clientX,
            y: event.clientY,
            scrollLeft: scrollRef.current.scrollLeft,
            scrollTop: scrollRef.current.scrollTop,
          };
          event.currentTarget.setPointerCapture(event.pointerId);
        }}
        onPointerMove={(event) => {
          if (!panOriginRef.current || !scrollRef.current) return;
          scrollRef.current.scrollLeft =
            panOriginRef.current.scrollLeft - (event.clientX - panOriginRef.current.x);
          scrollRef.current.scrollTop =
            panOriginRef.current.scrollTop - (event.clientY - panOriginRef.current.y);
        }}
        onPointerUp={() => {
          panOriginRef.current = null;
        }}
        onPointerCancel={() => {
          panOriginRef.current = null;
        }}
        className={`w-full overflow-auto rounded-2xl border border-border bg-secondary/45 ${
          mode === "pan" ? "cursor-grab active:cursor-grabbing" : ""
        }`}
      >
        <div
          ref={stageRef}
          style={{ width: `${Math.round(zoom * 100)}%` }}
          className="relative aspect-[4/3] min-w-full"
        >
          {/* Private signed URL rendered directly (never through /_next/image). */}
          {/* eslint-disable-next-line @next/next/no-img-element */}
          <img
            src={imageUrl}
            alt={alt}
            draggable={false}
            onLoad={(event) => {
              const img = event.currentTarget;
              if (img.naturalWidth > 0 && img.naturalHeight > 0) {
                setLoadedNatural({
                  width: img.naturalWidth,
                  height: img.naturalHeight,
                });
              }
            }}
            onError={onImageError}
            className="h-full w-full select-none object-contain"
          />
          {containedRect && placementGuideBox ? (
            <FurniturePlacementOverlay
              rect={containedRect}
              placementBox={placementGuideBox}
              warnings={placementWarnings}
            />
          ) : null}
          {containedRect ? (
            <FurnitureSelectionOverlay
              rect={containedRect}
              items={items}
              visible={overlaysVisible}
              mode={mode}
              selectedObjectId={selectedObjectId}
              manualBox={manualBox}
              onSelectObject={onSelectObject}
              onChangeManualBox={onChangeManualBox}
            />
          ) : null}
        </div>
      </div>

      <p className="type-caption text-muted-foreground">
        Solid outlines represent validated AI-recognized regions; dashed
        rectangles are user-defined manual regions (not pixel-accurate
        segmentation masks). Selecting items never modifies this image.
      </p>
    </div>
  );
}
