import assert from "node:assert/strict";
import Module from "node:module";
import path from "node:path";
import { test } from "node:test";
import { fileURLToPath } from "node:url";

const TESTS_DIR = path.dirname(fileURLToPath(import.meta.url));
const BUILD_DIR = path.resolve(TESTS_DIR, "../coverage/test-build");

const originalResolve = Module._resolveFilename;
Module._resolveFilename = function resolveAlias(request, parent, isMain, options) {
  if (typeof request === "string" && request.startsWith("@/")) {
    return originalResolve.call(
      this,
      path.join(BUILD_DIR, request.slice(2)),
      parent,
      isMain,
      options,
    );
  }
  return originalResolve.call(this, request, parent, isMain, options);
};

const {
  DEFAULT_COMPARISON_POSITION,
  GEOMETRY_CATEGORY_STATUS_META,
  MAX_SIGNED_URL_REFRESH_ATTEMPTS,
  SOURCE_UNAVAILABLE_MESSAGES,
  clampComparisonPosition,
  classifyOrientation,
  computePositionFromClientX,
  evaluateImageAlignment,
  resolveEffectiveComparisonMode,
  stepComparisonPosition,
} = await import("../coverage/test-build/lib/designer/comparison.js");

test("comparison slider bounds, pointer coordinate mapping, and keyboard stepping behave deterministically", () => {
  assert.equal(DEFAULT_COMPARISON_POSITION, 50);
  assert.equal(clampComparisonPosition(-25), 0);
  assert.equal(clampComparisonPosition(150), 100);
  assert.equal(clampComparisonPosition(Number.NaN), 50);
  assert.equal(clampComparisonPosition(33.37), 33.4);

  assert.equal(computePositionFromClientX(100, 100, 400), 0);
  assert.equal(computePositionFromClientX(300, 100, 400), 50);
  assert.equal(computePositionFromClientX(500, 100, 400), 100);
  assert.equal(computePositionFromClientX(999, 100, 400), 100);
  assert.equal(computePositionFromClientX(50, 100, 0), 50);

  assert.equal(stepComparisonPosition(50, "ArrowLeft", false), 48);
  assert.equal(stepComparisonPosition(50, "ArrowRight", false), 52);
  assert.equal(stepComparisonPosition(50, "ArrowLeft", true), 40);
  assert.equal(stepComparisonPosition(50, "ArrowRight", true), 60);
  assert.equal(stepComparisonPosition(50, "PageUp", false), 60);
  assert.equal(stepComparisonPosition(50, "PageDown", false), 40);
  assert.equal(stepComparisonPosition(50, "Home", false), 0);
  assert.equal(stepComparisonPosition(50, "End", false), 100);
  assert.equal(stepComparisonPosition(1, "ArrowLeft", true), 0);
  assert.equal(stepComparisonPosition(98, "ArrowRight", true), 100);
  assert.equal(stepComparisonPosition(50, "Enter", false), null);
});

test("image alignment compatibility disables overlay when aspect ratio, orientation, or crop checks diverge", () => {
  assert.equal(classifyOrientation(1200, 900), "landscape");
  assert.equal(classifyOrientation(900, 1200), "portrait");
  assert.equal(classifyOrientation(1000, 1000), "square");

  const compatible = evaluateImageAlignment({
    originalWidth: 1600,
    originalHeight: 1200,
    generatedWidth: 1024,
    generatedHeight: 768,
  });
  assert.equal(compatible.overlaySupported, true);
  assert.equal(compatible.containerAspectRatio, "1600 / 1200");

  const ratioMismatch = evaluateImageAlignment({
    originalWidth: 1600,
    originalHeight: 900,
    generatedWidth: 1000,
    generatedHeight: 1000,
  });
  assert.equal(ratioMismatch.overlaySupported, false);
  assert.ok(ratioMismatch.reason);

  const orientationFlip = evaluateImageAlignment({
    originalWidth: 1200,
    originalHeight: 900,
    generatedWidth: 900,
    generatedHeight: 1200,
  });
  assert.equal(orientationFlip.overlaySupported, false);

  const flaggedCrop = evaluateImageAlignment({
    originalWidth: 1200,
    originalHeight: 900,
    generatedWidth: 1200,
    generatedHeight: 900,
    suspectedCropping: true,
  });
  assert.equal(flaggedCrop.overlaySupported, false);

  const missingDims = evaluateImageAlignment({
    originalWidth: null,
    originalHeight: null,
    generatedWidth: 1024,
    generatedHeight: 768,
  });
  assert.equal(missingDims.overlaySupported, false);
});

test("mode resolution falls back safely when source is missing or overlay incompatible", () => {
  assert.equal(
    resolveEffectiveComparisonMode({
      requestedMode: "slider",
      sourceAvailable: true,
      overlaySupported: true,
    }),
    "slider",
  );
  assert.equal(
    resolveEffectiveComparisonMode({
      requestedMode: "slider",
      sourceAvailable: true,
      overlaySupported: false,
    }),
    "side_by_side",
  );
  assert.equal(
    resolveEffectiveComparisonMode({
      requestedMode: "side_by_side",
      sourceAvailable: false,
      overlaySupported: true,
    }),
    "generated",
  );
  assert.equal(
    resolveEffectiveComparisonMode({
      requestedMode: "original",
      sourceAvailable: false,
      overlaySupported: false,
    }),
    "generated",
  );
  assert.equal(MAX_SIGNED_URL_REFRESH_ATTEMPTS, 1);
  assert.ok(SOURCE_UNAVAILABLE_MESSAGES.source_deleted);
  assert.ok(SOURCE_UNAVAILABLE_MESSAGES.storage_object_missing);
  assert.equal(GEOMETRY_CATEGORY_STATUS_META.verified.variant, "success");
  assert.equal(GEOMETRY_CATEGORY_STATUS_META.deviation_detected.variant, "warning");
  assert.equal(GEOMETRY_CATEGORY_STATUS_META.not_evaluated.variant, "neutral");
});
