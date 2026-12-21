import type { NormalizedBoundingBox } from "../../types/furniture-recognition";
import type { RecommendationView } from "../../types/furniture-recommendations";
import type { SupportedPublicCurrency } from "../../types/public-catalogue";

/**
 * Pure geometry, letterboxing, overlap resolution, and safe formatting helpers
 * for PART 13.13 Interactive Furniture Hotspots.
 * Zero browser storage, zero fabricated coordinates, zero external dependencies.
 */
export interface RenderedImageRect {
  readonly left: number;
  readonly top: number;
  readonly width: number;
  readonly height: number;
}

export interface HotspotPoint {
  readonly objectId: string;
  readonly x: number;
  readonly y: number;
}

export const RECOMMENDATION_VIEWS: ReadonlyArray<RecommendationView> = [
  "best_match",
  "budget_friendly",
  "similar_style",
  "similar_color",
  "available_products",
];

const SAFE_OBJECT_ID_RE = /^[a-zA-Z0-9_-]{1,64}$/;

export function isValidRecommendationView(raw: unknown): raw is RecommendationView {
  return (
    typeof raw === "string" &&
    (RECOMMENDATION_VIEWS as ReadonlyArray<string>).includes(raw)
  );
}

export function parseSelectedObjectParam(raw: string | null): string | null {
  if (!raw) {
    return null;
  }
  const trimmed = raw.trim();
  return SAFE_OBJECT_ID_RE.test(trimmed) ? trimmed : null;
}

export function validateNormalizedBoundingBox(
  box: NormalizedBoundingBox | null | undefined,
): NormalizedBoundingBox | null {
  if (!box) {
    return null;
  }
  const { x, y, width, height } = box;
  if (
    !Number.isFinite(x) ||
    !Number.isFinite(y) ||
    !Number.isFinite(width) ||
    !Number.isFinite(height)
  ) {
    return null;
  }
  if (x < 0 || x > 1 || y < 0 || y > 1 || width <= 0 || width > 1 || height <= 0 || height > 1) {
    return null;
  }
  if (x + width > 1.0001 || y + height > 1.0001) {
    return null;
  }
  return { x, y, width, height };
}

/**
 * Computes the actual rendered image content rectangle inside an `object-contain` container,
 * accounting for aspect ratio mismatch and horizontal/vertical letterboxing.
 */
export function computeContainedImageRect(params: {
  readonly containerWidth: number;
  readonly containerHeight: number;
  readonly naturalWidth: number;
  readonly naturalHeight: number;
}): RenderedImageRect | null {
  const { containerWidth, containerHeight, naturalWidth, naturalHeight } = params;
  if (
    !Number.isFinite(containerWidth) ||
    !Number.isFinite(containerHeight) ||
    !Number.isFinite(naturalWidth) ||
    !Number.isFinite(naturalHeight) ||
    containerWidth <= 0 ||
    containerHeight <= 0 ||
    naturalWidth <= 0 ||
    naturalHeight <= 0
  ) {
    return null;
  }

  const containerRatio = containerWidth / containerHeight;
  const imageRatio = naturalWidth / naturalHeight;

  if (imageRatio > containerRatio) {
    // Letterboxed top and bottom
    const width = containerWidth;
    const height = containerWidth / imageRatio;
    return {
      left: 0,
      top: (containerHeight - height) / 2,
      width,
      height,
    };
  }

  // Letterboxed left and right (or exact fit)
  const height = containerHeight;
  const width = containerHeight * imageRatio;
  return {
    left: (containerWidth - width) / 2,
    top: 0,
    width,
    height,
  };
}

/**
 * Projects a normalized `[0, 1]` anchor into container pixels strictly inside `rect`,
 * clamped away from edges so markers never appear outside the rendered image.
 */
export function projectHotspotToContainerPixels(params: {
  readonly anchorX: number;
  readonly anchorY: number;
  readonly rect: RenderedImageRect;
  readonly markerPaddingPx?: number;
}): { readonly x: number; readonly y: number } | null {
  const { anchorX, anchorY, rect, markerPaddingPx = 0 } = params;
  if (
    !Number.isFinite(anchorX) ||
    !Number.isFinite(anchorY) ||
    rect.width <= 0 ||
    rect.height <= 0
  ) {
    return null;
  }

  const safeAx = Math.min(Math.max(anchorX, 0), 1);
  const safeAy = Math.min(Math.max(anchorY, 0), 1);

  const rawX = rect.left + safeAx * rect.width;
  const rawY = rect.top + safeAy * rect.height;

  const padX = Math.min(Math.max(markerPaddingPx, 0), rect.width / 2);
  const padY = Math.min(Math.max(markerPaddingPx, 0), rect.height / 2);

  const x = Math.min(Math.max(rawX, rect.left + padX), rect.left + rect.width - padX);
  const y = Math.min(Math.max(rawY, rect.top + padY), rect.top + rect.height - padY);
  return { x, y };
}

/**
 * Deterministic overlap separation for closely clustered markers while preserving
 * stable object order and clamping every marker strictly inside the rendered image rect.
 */
export function resolveOverlappingHotspots(params: {
  readonly points: ReadonlyArray<HotspotPoint>;
  readonly rect: RenderedImageRect;
  readonly minDistancePx?: number;
  readonly markerPaddingPx?: number;
}): ReadonlyArray<HotspotPoint> {
  const { points, rect, minDistancePx = 36, markerPaddingPx = 18 } = params;
  if (points.length <= 1) {
    return points;
  }

  const padX = Math.min(Math.max(markerPaddingPx, 0), rect.width / 2);
  const padY = Math.min(Math.max(markerPaddingPx, 0), rect.height / 2);
  const minX = rect.left + padX;
  const maxX = rect.left + rect.width - padX;
  const minY = rect.top + padY;
  const maxY = rect.top + rect.height - padY;

  const out: Array<{ objectId: string; x: number; y: number }> = points.map((p) => ({
    objectId: p.objectId,
    x: Math.min(Math.max(p.x, minX), maxX),
    y: Math.min(Math.max(p.y, minY), maxY),
  }));

  for (let pass = 0; pass < 3; pass += 1) {
    for (let i = 0; i < out.length; i += 1) {
      for (let j = i + 1; j < out.length; j += 1) {
        const a = out[i]!;
        const b = out[j]!;
        const dx = b.x - a.x;
        const dy = b.y - a.y;
        const dist = Math.hypot(dx, dy);
        if (dist < minDistancePx) {
          const push = (minDistancePx - dist) / 2 + 1;
          // Deterministic fallback angle when centers are identical.
          const angle = dist > 0.001 ? Math.atan2(dy, dx) : (j * Math.PI) / 3;
          const ox = Math.cos(angle) * push;
          const oy = Math.sin(angle) * push;
          a.x = Math.min(Math.max(a.x - ox, minX), maxX);
          a.y = Math.min(Math.max(a.y - oy, minY), maxY);
          b.x = Math.min(Math.max(b.x + ox, minX), maxX);
          b.y = Math.min(Math.max(b.y + oy, minY), maxY);
        }
      }
    }
  }

  return out;
}

export function formatMoneyEstimate(
  amount: string | number | null | undefined,
  currency: SupportedPublicCurrency,
): string | null {
  if (amount === null || amount === undefined || amount === "") {
    return null;
  }
  const num = typeof amount === "number" ? amount : Number(amount);
  if (!Number.isFinite(num)) {
    return null;
  }
  const locale = currency === "INR" ? "en-IN" : "en-US";
  try {
    return new Intl.NumberFormat(locale, {
      style: "currency",
      currency,
      maximumFractionDigits: num % 1 === 0 ? 0 : 2,
    }).format(num);
  } catch {
    return `${currency} ${num.toFixed(2)}`;
  }
}

export function getPriceIssueLabel(issue: string): string | null {
  switch (issue) {
    case "unknown_price":
      return "Price unavailable";
    case "stale_price":
      return "Stale price — excluded from subtotal";
    case "currency_mismatch":
      return "Different currency — excluded";
    case "ineligible_offer":
      return "Offer no longer eligible";
    case "ineligible_product":
      return "Product no longer published";
    case "ineligible_variant":
      return "Variant unavailable";
    case "unrecognized_object":
      return "Object not linked to this design";
    case "none":
    default:
      return null;
  }
}
