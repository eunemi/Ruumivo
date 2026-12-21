"use client";

import { useMemo } from "react";
import { FurnitureHotspot } from "@/components/designer/shop/furniture-hotspot";
import {
  computeContainedImageRect,
  projectHotspotToContainerPixels,
  resolveOverlappingHotspots,
  validateNormalizedBoundingBox,
} from "@/lib/designer/hotspots";
import type { FurnitureObjectRecommendationItem } from "@/types/furniture-recommendations";

export interface FurnitureHotspotLayerProps {
  readonly items: ReadonlyArray<FurnitureObjectRecommendationItem>;
  readonly containerWidth: number;
  readonly containerHeight: number;
  readonly naturalWidth: number;
  readonly naturalHeight: number;
  readonly visible: boolean;
  readonly selectedObjectId: string | null;
  readonly selectedEstimateIds: ReadonlySet<string>;
  readonly onSelectObject: (objectId: string) => void;
}

/**
 * Projects validated normalized bounding-box anchors strictly inside the rendered
 * `object-contain` image rectangle, handling letterboxing, resizing, and overlapping markers.
 * Objects without valid bounding boxes are omitted here (never fabricated) and remain in the list.
 */
export function FurnitureHotspotLayer({
  items,
  containerWidth,
  containerHeight,
  naturalWidth,
  naturalHeight,
  visible,
  selectedObjectId,
  selectedEstimateIds,
  onSelectObject,
}: FurnitureHotspotLayerProps) {
  const positioned = useMemo(() => {
    if (!visible) {
      return [];
    }
    const rect = computeContainedImageRect({
      containerWidth,
      containerHeight,
      naturalWidth,
      naturalHeight,
    });
    if (!rect) {
      return [];
    }

    const candidates: Array<{
      readonly item: FurnitureObjectRecommendationItem;
      readonly listIndex: number;
      readonly x: number;
      readonly y: number;
    }> = [];

    items.forEach((item, idx) => {
      const hotspot = item.hotspot;
      if (!hotspot) {
        return;
      }
      const validBox = validateNormalizedBoundingBox(hotspot.bounding_box);
      if (!validBox) {
        return;
      }
      const projected = projectHotspotToContainerPixels({
        anchorX: hotspot.anchor_x,
        anchorY: hotspot.anchor_y,
        rect,
        markerPaddingPx: 22,
      });
      if (!projected) {
        return;
      }
      candidates.push({
        item,
        listIndex: idx + 1,
        x: projected.x,
        y: projected.y,
      });
    });

    if (candidates.length === 0) {
      return [];
    }

    const separated = resolveOverlappingHotspots({
      points: candidates.map((c) => ({
        objectId: c.item.object.object_id,
        x: c.x,
        y: c.y,
      })),
      rect,
      minDistancePx: 38,
      markerPaddingPx: 22,
    });

    const coordsById = new Map(separated.map((p) => [p.objectId, p]));
    return candidates.map((c) => {
      const pt = coordsById.get(c.item.object.object_id) ?? { x: c.x, y: c.y };
      return {
        item: c.item,
        listIndex: c.listIndex,
        x: pt.x,
        y: pt.y,
      };
    });
  }, [containerHeight, containerWidth, items, naturalHeight, naturalWidth, visible]);

  if (!visible || positioned.length === 0) {
    return null;
  }

  const handleKeyNavigate = (currentIdx: number, direction: "prev" | "next") => {
    const nextIdx =
      direction === "next"
        ? (currentIdx + 1) % positioned.length
        : (currentIdx - 1 + positioned.length) % positioned.length;
    const target = positioned[nextIdx];
    if (target) {
      onSelectObject(target.item.object.object_id);
      const nextBtn = document.querySelector<HTMLButtonElement>(
        `button[data-object-id="${CSS.escape(target.item.object.object_id)}"]`,
      );
      nextBtn?.focus();
    }
  };

  return (
    <div
      role="group"
      aria-label="Interactive furniture markers on generated room design"
      className="pointer-events-none absolute inset-0"
    >
      <div className="pointer-events-auto relative h-full w-full">
        {positioned.map((entry, idx) => (
          <FurnitureHotspot
            key={entry.item.object.object_id}
            objectId={entry.item.object.object_id}
            index={entry.listIndex}
            label={entry.item.object.object_label}
            hasMatches={entry.item.has_suitable_match}
            isSelected={entry.item.object.object_id === selectedObjectId}
            isChosenForEstimate={selectedEstimateIds.has(entry.item.object.object_id)}
            x={entry.x}
            y={entry.y}
            onSelect={onSelectObject}
            onKeyNavigate={(dir) => handleKeyNavigate(idx, dir)}
          />
        ))}
      </div>
    </div>
  );
}
