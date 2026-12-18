import type {
  ComparisonMode,
  GeometryCategoryFindingStatus,
  ImageAlignmentResult,
} from "@/types/comparison";

export const DEFAULT_COMPARISON_POSITION = 50;
export const ASPECT_RATIO_COMPATIBILITY_THRESHOLD = 0.08; // 8% relative delta max for overlay
export const MAX_SIGNED_URL_REFRESH_ATTEMPTS = 1;

export type OrientationKind = "landscape" | "portrait" | "square";

export function clampComparisonPosition(value: number): number {
  if (!Number.isFinite(value)) {
    return DEFAULT_COMPARISON_POSITION;
  }
  const clamped = Math.min(100, Math.max(0, value));
  return Math.round(clamped * 10) / 10;
}

export function computePositionFromClientX(
  clientX: number,
  rectLeft: number,
  rectWidth: number,
): number {
  if (!Number.isFinite(clientX) || !Number.isFinite(rectLeft) || rectWidth <= 0) {
    return DEFAULT_COMPARISON_POSITION;
  }
  const rawPercent = ((clientX - rectLeft) / rectWidth) * 100;
  return clampComparisonPosition(rawPercent);
}

export function stepComparisonPosition(
  current: number,
  key: string,
  shiftKey = false,
): number | null {
  const step = shiftKey ? 10 : 2;
  switch (key) {
    case "ArrowLeft":
    case "ArrowDown":
      return clampComparisonPosition(current - step);
    case "ArrowRight":
    case "ArrowUp":
      return clampComparisonPosition(current + step);
    case "PageDown":
      return clampComparisonPosition(current - 10);
    case "PageUp":
      return clampComparisonPosition(current + 10);
    case "Home":
      return 0;
    case "End":
      return 100;
    default:
      return null;
  }
}

export function classifyOrientation(
  width: number,
  height: number,
): OrientationKind {
  const ratio = width / height;
  if (ratio > 1.05) {
    return "landscape";
  }
  if (ratio < 0.95) {
    return "portrait";
  }
  return "square";
}

/**
 * Evaluates whether overlay slider comparison preserves honest alignment without warping or
 * silently cropping incompatible image compositions.
 */
export function evaluateImageAlignment(params: {
  readonly originalWidth: number | null;
  readonly originalHeight: number | null;
  readonly generatedWidth: number | null;
  readonly generatedHeight: number | null;
  readonly backendAspectRatioCompatible?: boolean | null;
  readonly backendOrientationConsistent?: boolean | null;
  readonly suspectedCropping?: boolean | null;
  readonly suspectedStretching?: boolean | null;
}): ImageAlignmentResult {
  const {
    originalWidth,
    originalHeight,
    generatedWidth,
    generatedHeight,
    backendAspectRatioCompatible,
    backendOrientationConsistent,
    suspectedCropping,
    suspectedStretching,
  } = params;

  const hasValidGenerated =
    generatedWidth !== null &&
    generatedHeight !== null &&
    generatedWidth > 0 &&
    generatedHeight > 0;
  const generatedRatio = hasValidGenerated
    ? generatedWidth / generatedHeight
    : null;
  const containerAspectRatio = hasValidGenerated
    ? `${generatedWidth} / ${generatedHeight}`
    : "4 / 3";

  if (
    originalWidth === null ||
    originalHeight === null ||
    originalWidth <= 0 ||
    originalHeight <= 0 ||
    !hasValidGenerated ||
    generatedRatio === null
  ) {
    return {
      overlaySupported: false,
      reason:
        "Exact source or generated image dimensions are unavailable for alignment verification. Showing side-by-side comparison instead.",
      originalAspectRatio: null,
      generatedAspectRatio: generatedRatio,
      relativeDelta: null,
      containerAspectRatio,
    };
  }

  const originalRatio = originalWidth / originalHeight;
  const maxRatio = Math.max(originalRatio, generatedRatio);
  const relativeDelta =
    maxRatio > 0 ? Math.abs(originalRatio - generatedRatio) / maxRatio : 0;

  if (backendOrientationConsistent === false) {
    return {
      overlaySupported: false,
      reason:
        "Image orientations differ between the original photograph and generated design. Use side-by-side comparison to inspect both full compositions.",
      originalAspectRatio: originalRatio,
      generatedAspectRatio: generatedRatio,
      relativeDelta,
      containerAspectRatio,
    };
  }

  if (
    classifyOrientation(originalWidth, originalHeight) !==
    classifyOrientation(generatedWidth, generatedHeight)
  ) {
    return {
      overlaySupported: false,
      reason:
        "Original and generated images use different orientations. Side-by-side comparison preserves both complete frames without misleading cropping.",
      originalAspectRatio: originalRatio,
      generatedAspectRatio: generatedRatio,
      relativeDelta,
      containerAspectRatio,
    };
  }

  if (
    backendAspectRatioCompatible === false ||
    suspectedCropping === true ||
    suspectedStretching === true
  ) {
    return {
      overlaySupported: false,
      reason:
        "Structural checks flagged possible cropping, stretching, or aspect-ratio shift. Side-by-side viewing is preferred to avoid misleading overlay alignment.",
      originalAspectRatio: originalRatio,
      generatedAspectRatio: generatedRatio,
      relativeDelta,
      containerAspectRatio,
    };
  }

  if (relativeDelta > ASPECT_RATIO_COMPATIBILITY_THRESHOLD) {
    return {
      overlaySupported: false,
      reason:
        "Image aspect ratios differ significantly. Side-by-side comparison is preferred so neither photograph is warped or cropped.",
      originalAspectRatio: originalRatio,
      generatedAspectRatio: generatedRatio,
      relativeDelta,
      containerAspectRatio,
    };
  }

  return {
    overlaySupported: true,
    reason: null,
    originalAspectRatio: originalRatio,
    generatedAspectRatio: generatedRatio,
    relativeDelta,
    containerAspectRatio: `${originalWidth} / ${originalHeight}`,
  };
}

export function resolveEffectiveComparisonMode(params: {
  readonly requestedMode: ComparisonMode;
  readonly sourceAvailable: boolean;
  readonly overlaySupported: boolean;
}): ComparisonMode {
  if (!params.sourceAvailable) {
    return "generated";
  }
  if (params.requestedMode === "slider" && !params.overlaySupported) {
    return "side_by_side";
  }
  return params.requestedMode;
}

export const COMPARISON_MODE_OPTIONS: ReadonlyArray<{
  readonly mode: ComparisonMode;
  readonly label: string;
  readonly shortLabel: string;
}> = [
  { mode: "slider", label: "Before & After Slider", shortLabel: "Slider" },
  { mode: "side_by_side", label: "Side-by-Side", shortLabel: "Side-by-Side" },
  { mode: "original", label: "Original Only", shortLabel: "Original" },
  { mode: "generated", label: "Generated Only", shortLabel: "Generated" },
];

export const SOURCE_UNAVAILABLE_MESSAGES: Readonly<Record<string, string>> = {
  source_deleted:
    "The original source photograph revision linked to this generated design is no longer available. Ruumivo never substitutes a newer room photograph.",
  storage_object_missing:
    "The original source photograph revision could not be found in private storage (it may have been removed or replaced under prior retention rules). Ruumivo never substitutes a different photograph.",
  invalid_source_reference:
    "The linked source photograph reference failed integrity validation and cannot be displayed.",
  storage_unavailable:
    "Private storage is temporarily unavailable to retrieve the historical source photograph.",
};

export const GEOMETRY_CATEGORY_STATUS_META: Readonly<
  Record<
    GeometryCategoryFindingStatus,
    {
      readonly label: string;
      readonly variant: "success" | "warning" | "error" | "neutral";
    }
  >
> = {
  verified: {
    label: "Verified by visual checks",
    variant: "success",
  },
  deviation_detected: {
    label: "Potential deviation detected",
    variant: "warning",
  },
  insufficient_evidence: {
    label: "Insufficient evidence",
    variant: "neutral",
  },
  not_evaluated: {
    label: "Not evaluated",
    variant: "neutral",
  },
};

export function formatComparisonTimestamp(isoDate: string): string {
  const parsed = new Date(isoDate);
  if (Number.isNaN(parsed.getTime())) {
    return isoDate;
  }
  return new Intl.DateTimeFormat("en-IN", {
    day: "numeric",
    month: "short",
    year: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  }).format(parsed);
}
