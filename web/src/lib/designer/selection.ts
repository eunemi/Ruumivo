import type { NormalizedBoundingBox } from "../../types/furniture-recognition";
import type { ManualResizeHandle } from "../../types/selection";
import {
  computeContainedImageRect,
  validateNormalizedBoundingBox,
  type RenderedImageRect,
} from "./hotspots";

/**
 * Pure coordinate transformations & manual rectangular region geometry (PART 14.2).
 * Uses zero canvas/image-editing dependencies and never fabricates object classifications.
 */
export const DEFAULT_MIN_MANUAL_BOX_SIZE = 0.04;
export const MIN_ZOOM_SCALE = 1;
export const MAX_ZOOM_SCALE = 2.5;
export const ZOOM_STEP = 0.25;

export function clampZoomScale(scale: number): number {
  if (!Number.isFinite(scale)) {
    return MIN_ZOOM_SCALE;
  }
  return Math.min(Math.max(Math.round(scale * 100) / 100, MIN_ZOOM_SCALE), MAX_ZOOM_SCALE);
}

/**
 * Maps a viewport point `(clientX, clientY)` into normalized `[0, 1]` coordinates relative
 * to the rendered `object-contain` image rectangle (accounting for letterboxing, zoom & pan).
 */
export function viewportPointToNormalized(params: {
  readonly clientX: number;
  readonly clientY: number;
  readonly containerLeft: number;
  readonly containerTop: number;
  readonly rect: RenderedImageRect;
}): { readonly x: number; readonly y: number } | null {
  const { clientX, clientY, containerLeft, containerTop, rect } = params;
  if (
    !Number.isFinite(clientX) ||
    !Number.isFinite(clientY) ||
    rect.width <= 0 ||
    rect.height <= 0
  ) {
    return null;
  }
  const relX = (clientX - containerLeft - rect.left) / rect.width;
  const relY = (clientY - containerTop - rect.top) / rect.height;
  return {
    x: Math.min(Math.max(relX, 0), 1),
    y: Math.min(Math.max(relY, 0), 1),
  };
}

/**
 * Converts a normalized bounding box into pixel coordinates inside the rendered content rect.
 */
export function normalizedBoxToPixels(
  box: NormalizedBoundingBox,
  rect: RenderedImageRect,
): RenderedImageRect | null {
  const valid = validateNormalizedBoundingBox(box);
  if (!valid || rect.width <= 0 || rect.height <= 0) {
    return null;
  }
  return {
    left: rect.left + valid.x * rect.width,
    top: rect.top + valid.y * rect.height,
    width: valid.width * rect.width,
    height: valid.height * rect.height,
  };
}

export function createManualBoxFromDrag(params: {
  readonly startX: number;
  readonly startY: number;
  readonly endX: number;
  readonly endY: number;
  readonly minSize?: number;
}): NormalizedBoundingBox | null {
  const minSize = params.minSize ?? DEFAULT_MIN_MANUAL_BOX_SIZE;
  const x1 = Math.min(Math.max(params.startX, 0), 1);
  const y1 = Math.min(Math.max(params.startY, 0), 1);
  const x2 = Math.min(Math.max(params.endX, 0), 1);
  const y2 = Math.min(Math.max(params.endY, 0), 1);
  const left = Math.min(x1, x2);
  const top = Math.min(y1, y2);
  const width = Math.abs(x2 - x1);
  const height = Math.abs(y2 - y1);
  if (width < minSize || height < minSize) {
    return null;
  }
  return validateNormalizedBoundingBox({
    x: Number(left.toFixed(4)),
    y: Number(top.toFixed(4)),
    width: Number(Math.min(width, 1 - left).toFixed(4)),
    height: Number(Math.min(height, 1 - top).toFixed(4)),
  });
}

export function moveManualBox(
  box: NormalizedBoundingBox,
  dxNorm: number,
  dyNorm: number,
): NormalizedBoundingBox {
  const nextX = Math.min(Math.max(box.x + dxNorm, 0), Math.max(0, 1 - box.width));
  const nextY = Math.min(Math.max(box.y + dyNorm, 0), Math.max(0, 1 - box.height));
  return {
    x: Number(nextX.toFixed(4)),
    y: Number(nextY.toFixed(4)),
    width: Number(box.width.toFixed(4)),
    height: Number(box.height.toFixed(4)),
  };
}

export function resizeManualBox(
  box: NormalizedBoundingBox,
  handle: ManualResizeHandle,
  dxNorm: number,
  dyNorm: number,
  minSize = DEFAULT_MIN_MANUAL_BOX_SIZE,
): NormalizedBoundingBox {
  let left = box.x;
  let top = box.y;
  let right = box.x + box.width;
  let bottom = box.y + box.height;

  if (handle === "nw" || handle === "sw") {
    left = Math.min(Math.max(left + dxNorm, 0), right - minSize);
  }
  if (handle === "ne" || handle === "se") {
    right = Math.max(Math.min(right + dxNorm, 1), left + minSize);
  }
  if (handle === "nw" || handle === "ne") {
    top = Math.min(Math.max(top + dyNorm, 0), bottom - minSize);
  }
  if (handle === "sw" || handle === "se") {
    bottom = Math.max(Math.min(bottom + dyNorm, 1), top + minSize);
  }

  return {
    x: Number(left.toFixed(4)),
    y: Number(top.toFixed(4)),
    width: Number((right - left).toFixed(4)),
    height: Number((bottom - top).toFixed(4)),
  };
}

export function isSelectionStaleForRevision(params: {
  readonly selectionRevisionId: string | null;
  readonly currentRevisionId: string | null;
  readonly recognitionState: string | null;
  readonly selectionType: "recognized_object" | "manual_region";
}): boolean {
  if (!params.selectionRevisionId || !params.currentRevisionId) {
    return false;
  }
  if (params.selectionRevisionId !== params.currentRevisionId) {
    return true;
  }
  if (
    params.selectionType === "recognized_object" &&
    (params.recognitionState === "invalidated" ||
      params.recognitionState === "refresh_required")
  ) {
    return true;
  }
  return false;
}

export { computeContainedImageRect, validateNormalizedBoundingBox };
