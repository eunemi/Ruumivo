"use client";

import { useRef, useState } from "react";
import { FurnitureBoundingBox } from "@/components/designer/customization/furniture-bounding-box";
import {
  createManualBoxFromDrag,
  moveManualBox,
  normalizedBoxToPixels,
  resizeManualBox,
  viewportPointToNormalized,
} from "@/lib/designer/selection";
import type { RenderedImageRect } from "@/lib/designer/hotspots";
import type { NormalizedBoundingBox } from "@/types/furniture-recognition";
import type { FurnitureObjectRecommendationItem } from "@/types/furniture-recommendations";
import type {
  ManualResizeHandle,
  SelectionInteractionMode,
} from "@/types/selection";

export interface FurnitureSelectionOverlayProps {
  readonly rect: RenderedImageRect;
  readonly items: ReadonlyArray<FurnitureObjectRecommendationItem>;
  readonly visible: boolean;
  readonly mode: SelectionInteractionMode;
  readonly selectedObjectId: string | null;
  readonly manualBox: NormalizedBoundingBox | null;
  readonly onSelectObject: (objectId: string) => void;
  readonly onChangeManualBox: (box: NormalizedBoundingBox | null) => void;
}

const HANDLES: ReadonlyArray<{
  readonly id: ManualResizeHandle;
  readonly cursor: string;
  readonly style: React.CSSProperties;
}> = [
  { id: "nw", cursor: "nwse-resize", style: { left: 0, top: 0, transform: "translate(-50%, -50%)" } },
  { id: "ne", cursor: "nesw-resize", style: { left: "100%", top: 0, transform: "translate(-50%, -50%)" } },
  { id: "sw", cursor: "nesw-resize", style: { left: 0, top: "100%", transform: "translate(-50%, -50%)" } },
  { id: "se", cursor: "nwse-resize", style: { left: "100%", top: "100%", transform: "translate(-50%, -50%)" } },
];

type DragState =
  | { readonly kind: "draw"; readonly startX: number; readonly startY: number }
  | { readonly kind: "move"; readonly startX: number; readonly startY: number; readonly orig: NormalizedBoundingBox }
  | {
      readonly kind: "resize";
      readonly handle: ManualResizeHandle;
      readonly startX: number;
      readonly startY: number;
      readonly orig: NormalizedBoundingBox;
    };

/**
 * Interactive bounding-box overlay supporting:
 * - Validated AI-recognized regions (missing bboxes omitted, never fabricated)
 * - Manual rectangular draw, move, and 4-corner resize (NOT polygon masks/segmentation)
 */
export function FurnitureSelectionOverlay({
  rect,
  items,
  visible,
  mode,
  selectedObjectId,
  manualBox,
  onSelectObject,
  onChangeManualBox,
}: FurnitureSelectionOverlayProps) {
  const layerRef = useRef<HTMLDivElement>(null);
  const [drag, setDrag] = useState<DragState | null>(null);
  const [draftBox, setDraftBox] = useState<NormalizedBoundingBox | null>(null);

  const toNorm = (clientX: number, clientY: number) => {
    const el = layerRef.current;
    if (!el) return null;
    const bounds = el.getBoundingClientRect();
    return viewportPointToNormalized({
      clientX,
      clientY,
      containerLeft: bounds.left,
      containerTop: bounds.top,
      rect,
    });
  };

  const handlePointerDownDraw = (event: React.PointerEvent<HTMLDivElement>) => {
    if (mode !== "draw_manual" || event.target !== event.currentTarget) {
      return;
    }
    const pt = toNorm(event.clientX, event.clientY);
    if (!pt) return;
    event.currentTarget.setPointerCapture(event.pointerId);
    setDrag({ kind: "draw", startX: pt.x, startY: pt.y });
    setDraftBox(null);
  };

  const handlePointerMove = (event: React.PointerEvent<HTMLDivElement>) => {
    if (!drag) return;
    const pt = toNorm(event.clientX, event.clientY);
    if (!pt) return;

    if (drag.kind === "draw") {
      const box = createManualBoxFromDrag({
        startX: drag.startX,
        startY: drag.startY,
        endX: pt.x,
        endY: pt.y,
      });
      setDraftBox(box);
      return;
    }
    if (drag.kind === "move") {
      onChangeManualBox(
        moveManualBox(drag.orig, pt.x - drag.startX, pt.y - drag.startY),
      );
      return;
    }
    onChangeManualBox(
      resizeManualBox(
        drag.orig,
        drag.handle,
        pt.x - drag.startX,
        pt.y - drag.startY,
      ),
    );
  };

  const handlePointerUp = () => {
    if (drag?.kind === "draw" && draftBox) {
      onChangeManualBox(draftBox);
    }
    setDrag(null);
    setDraftBox(null);
  };

  const displayManual = drag?.kind === "draw" ? draftBox : manualBox;
  const manualPx = displayManual ? normalizedBoxToPixels(displayManual, rect) : null;

  return (
    <div
      ref={layerRef}
      onPointerDown={handlePointerDownDraw}
      onPointerMove={handlePointerMove}
      onPointerUp={handlePointerUp}
      onPointerCancel={handlePointerUp}
      className={`absolute inset-0 ${
        mode === "draw_manual"
          ? "cursor-crosshair touch-none"
          : "pointer-events-none"
      }`}
      aria-label={
        mode === "draw_manual"
          ? "Drag inside image to draw a manual rectangular region"
          : "Furniture bounding-box overlays"
      }
    >
      {visible
        ? items.map((item, idx) => {
            const box = item.object.bounding_box;
            if (!box) {
              return null;
            }
            return (
              <div key={item.object.object_id} className="pointer-events-auto">
                <FurnitureBoundingBox
                  objectId={item.object.object_id}
                  index={idx + 1}
                  label={item.object.object_label}
                  box={box}
                  rect={rect}
                  isSelected={item.object.object_id === selectedObjectId}
                  variant="recognized"
                  onSelect={() => onSelectObject(item.object.object_id)}
                />
              </div>
            );
          })
        : null}

      {displayManual && manualPx ? (
        <div
          style={{
            left: `${manualPx.left}px`,
            top: `${manualPx.top}px`,
            width: `${manualPx.width}px`,
            height: `${manualPx.height}px`,
            zIndex: 30,
          }}
          onPointerDown={(event) => {
            if (event.target !== event.currentTarget) return;
            const pt = toNorm(event.clientX, event.clientY);
            if (!pt || !manualBox) return;
            event.stopPropagation();
            layerRef.current?.setPointerCapture(event.pointerId);
            setDrag({ kind: "move", startX: pt.x, startY: pt.y, orig: manualBox });
          }}
          className="pointer-events-auto absolute cursor-move border-2 border-dashed border-accent bg-accent/12 touch-none"
        >
          <span
            aria-hidden="true"
            className="pointer-events-none absolute -top-6 left-0 rounded bg-accent px-1.5 py-0.5 text-[11px] font-semibold whitespace-nowrap text-accent-foreground shadow-[var(--shadow-subtle)]"
          >
            User region (manual)
          </span>
          {HANDLES.map((h) => (
            <button
              key={h.id}
              type="button"
              aria-label={`Resize manual selection from ${h.id.toUpperCase()} corner`}
              style={{ ...h.style, cursor: h.cursor }}
              onPointerDown={(event) => {
                const pt = toNorm(event.clientX, event.clientY);
                if (!pt || !manualBox) return;
                event.stopPropagation();
                layerRef.current?.setPointerCapture(event.pointerId);
                setDrag({
                  kind: "resize",
                  handle: h.id,
                  startX: pt.x,
                  startY: pt.y,
                  orig: manualBox,
                });
              }}
              className="absolute h-5 w-5 rounded-full border-2 border-surface bg-accent shadow-sm focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring"
            />
          ))}
        </div>
      ) : null}
    </div>
  );
}
