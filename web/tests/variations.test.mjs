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
  buildValidatedGenerationPayload,
  computeCanonicalPayloadSignature,
} = await import("../coverage/test-build/lib/designer/validation.js");
const {
  GROUP_STATUS_META,
  VARIATION_EXECUTION_STATUS_META,
} = await import("../coverage/test-build/lib/designer/status-presentation.js");
const {
  MAX_VARIATIONS_PER_GROUP,
  VARIATION_COUNT_OPTIONS,
  VARIATION_MODE_OPTIONS,
} = await import("../coverage/test-build/lib/designer/constants.js");

const STYLE_1 = "11111111-1111-4111-8111-111111111111";
const STYLE_2 = "22222222-2222-4222-8222-222222222222";
const STYLE_INACTIVE = "99999999-9999-4999-8999-999999999999";

const BASE = {
  selectedStyleId: STYLE_1,
  selectedStyleIsActive: true,
  colorPalette: null,
  budgetMin: "",
  budgetMax: "",
  currency: "INR",
  redesignIntensity: "balanced_makeover",
  itemsToPreserve: [],
  itemsToReplace: [],
  designNotes: "",
  consentConfirmed: true,
  consentPolicyVersion: "dpdp-v1",
};

test("variation constants and status metadata expose bounded modes without misleading labels", () => {
  assert.equal(MAX_VARIATIONS_PER_GROUP, 4);
  assert.deepEqual(VARIATION_COUNT_OPTIONS, [1, 2, 3, 4]);
  assert.deepEqual(
    VARIATION_MODE_OPTIONS.map((o) => o.value),
    ["single", "same_style", "different_styles"],
  );
  assert.equal(GROUP_STATUS_META.partially_completed.label, "Partially Completed");
  assert.equal(GROUP_STATUS_META.reconciliation_required.label, "Reconciliation Required");
  assert.equal(VARIATION_EXECUTION_STATUS_META.succeeded.label, "Executed");
});

test("buildValidatedGenerationPayload enforces single, same_style, and different_styles rules", () => {
  const single = buildValidatedGenerationPayload(BASE);
  assert.equal(single.ok, true);
  assert.equal(single.payload.variation_mode, "single");
  assert.equal(single.payload.variation_count, 1);

  const sameStyle = buildValidatedGenerationPayload({
    ...BASE,
    variationMode: "same_style",
    variationCount: 3,
  });
  assert.equal(sameStyle.ok, true);
  assert.equal(sameStyle.payload.variation_mode, "same_style");
  assert.equal(sameStyle.payload.variation_count, 3);
  assert.equal(sameStyle.payload.interior_style_id, STYLE_1);

  const badCount = buildValidatedGenerationPayload({
    ...BASE,
    variationMode: "same_style",
    variationCount: 5,
  });
  assert.equal(badCount.ok, false);
  assert.ok(badCount.fieldErrors.variationCount);

  const diffValid = buildValidatedGenerationPayload({
    ...BASE,
    variationMode: "different_styles",
    variationCount: 2,
    selectedStyleIds: [STYLE_1, STYLE_2],
    activeStyleIds: new Set([STYLE_1, STYLE_2]),
  });
  assert.equal(diffValid.ok, true);
  assert.deepEqual(diffValid.payload.interior_style_ids, [STYLE_1, STYLE_2]);

  const diffDuplicate = buildValidatedGenerationPayload({
    ...BASE,
    variationMode: "different_styles",
    variationCount: 2,
    selectedStyleIds: [STYLE_1, STYLE_1],
    activeStyleIds: new Set([STYLE_1, STYLE_2]),
  });
  assert.equal(diffDuplicate.ok, false);
  assert.ok(diffDuplicate.fieldErrors.style);

  const diffInactive = buildValidatedGenerationPayload({
    ...BASE,
    variationMode: "different_styles",
    variationCount: 2,
    selectedStyleIds: [STYLE_1, STYLE_INACTIVE],
    activeStyleIds: new Set([STYLE_1, STYLE_2]),
  });
  assert.equal(diffInactive.ok, false);
  assert.ok(diffInactive.fieldErrors.style);

  assert.notEqual(
    computeCanonicalPayloadSignature(single.payload),
    computeCanonicalPayloadSignature(sameStyle.payload),
  );
  assert.notEqual(
    computeCanonicalPayloadSignature(sameStyle.payload),
    computeCanonicalPayloadSignature(diffValid.payload),
  );
});
