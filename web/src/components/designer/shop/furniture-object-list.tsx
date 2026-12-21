"use client";

import { useState } from "react";
import { Badge } from "@/components/ui";
import type { FurnitureObjectRecommendationItem } from "@/types/furniture-recommendations";

export interface FurnitureObjectListProps {
  readonly items: ReadonlyArray<FurnitureObjectRecommendationItem>;
  readonly selectedObjectId: string | null;
  readonly selectedEstimateIds: ReadonlySet<string>;
  readonly onSelectObject: (objectId: string) => void;
  readonly collapsibleOnMobile?: boolean;
}

/**
 * Accessible alternative object list synchronized with image hotspots.
 * Includes objects without reliable bounding boxes so users never rely solely on image markers.
 */
export function FurnitureObjectList({
  items,
  selectedObjectId,
  selectedEstimateIds,
  onSelectObject,
  collapsibleOnMobile = false,
}: FurnitureObjectListProps) {
  const [mobileOpen, setMobileOpen] = useState(true);

  if (items.length === 0) {
    return null;
  }

  return (
    <div className="space-y-3 rounded-xl border border-border bg-background/60 p-4">
      <div className="flex items-center justify-between gap-2">
        <div className="space-y-0.5">
          <h3 className="type-label text-foreground">
            Recognized Furniture ({items.length})
          </h3>
          <p className="type-caption text-muted-foreground">
            Select any item to inspect similar catalogue alternatives.
          </p>
        </div>
        {collapsibleOnMobile ? (
          <button
            type="button"
            aria-expanded={mobileOpen}
            onClick={() => setMobileOpen((prev) => !prev)}
            className="min-h-9 rounded-[4px] border border-border px-2.5 text-xs font-medium text-foreground focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring lg:hidden"
          >
            {mobileOpen ? "Hide list" : "Show list"}
          </button>
        ) : null}
      </div>

      <ul
        aria-label="Recognized furniture objects"
        className={`grid grid-cols-1 gap-2 sm:grid-cols-2 lg:grid-cols-3 ${
          collapsibleOnMobile && !mobileOpen ? "hidden lg:grid" : "grid"
        }`}
      >
        {items.map((item, idx) => {
          const isSelected = item.object.object_id === selectedObjectId;
          const isChosen = selectedEstimateIds.has(item.object.object_id);
          const hasMarker = item.hotspot !== null;

          return (
            <li key={item.object.object_id}>
              <button
                type="button"
                aria-pressed={isSelected}
                onClick={() => onSelectObject(item.object.object_id)}
                className={`flex min-h-14 w-full items-start justify-between gap-3 rounded-lg border p-3 text-left transition-colors motion-reduce:transition-none focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring ${
                  isSelected
                    ? "border-primary bg-primary/8 ring-1 ring-primary"
                    : "border-border bg-surface hover:border-border-strong"
                }`}
              >
                <div className="flex min-w-0 items-start gap-2.5">
                  <span
                    aria-hidden="true"
                    className={`mt-0.5 flex h-6 w-6 shrink-0 items-center justify-center rounded-full text-xs font-semibold tabular-nums ${
                      isSelected
                        ? "bg-primary text-primary-foreground"
                        : "bg-secondary text-foreground"
                    }`}
                  >
                    {idx + 1}
                  </span>
                  <div className="min-w-0 space-y-1">
                    <p className="truncate font-sans text-sm font-semibold text-foreground">
                      {item.object.object_label}
                    </p>
                    <p className="type-caption text-muted-foreground">
                      {hasMarker ? "Marker on image" : "Listed item · no marker"}
                      {item.object.visibility_status !== "visible"
                        ? ` · ${item.object.visibility_status}`
                        : ""}
                    </p>
                  </div>
                </div>
                <div className="flex shrink-0 flex-col items-end gap-1">
                  {isChosen ? (
                    <Badge variant="success">Selected</Badge>
                  ) : item.has_suitable_match ? (
                    <Badge variant="neutral">
                      {item.matches.length} alt{item.matches.length === 1 ? "" : "s"}
                    </Badge>
                  ) : (
                    <Badge variant="warning">No match</Badge>
                  )}
                </div>
              </button>
            </li>
          );
        })}
      </ul>
    </div>
  );
}
