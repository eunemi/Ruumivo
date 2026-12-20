import assert from "node:assert/strict";
import Module from "node:module";
import path from "node:path";
import test from "node:test";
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

const { isProtectedApiRoute, isSupportedPostAuthPath } = await import(
  "../coverage/test-build/config/routes.js"
);
const {
  getAvailabilityLabel,
  getFreshnessMeta,
  getOfferStatusMeta,
  previewVerifiedDiscount,
  validateAttributeCode,
} = await import("../coverage/test-build/lib/admin/attributes-offers-validation.js");

test("validateAttributeCode enforces lowercase snake_case keys", () => {
  assert.equal(validateAttributeCode("upholstery_material"), null);
  assert.ok(validateAttributeCode("1bad"));
  assert.ok(validateAttributeCode("Bad-Key"));
});

test("previewVerifiedDiscount uses exact integer-scaled math and rejects unverified references", () => {
  assert.deepEqual(
    previewVerifiedDiscount({
      currentPrice: "24999.00",
      referencePrice: "29999.00",
      referencePriceType: "mrp_verified",
    }),
    { amount: "5000.00", percentage: "16.67" },
  );
  assert.equal(
    previewVerifiedDiscount({
      currentPrice: "100.00",
      referencePrice: "200.00",
      referencePriceType: "unverified",
    }),
    null,
  );
  assert.equal(
    previewVerifiedDiscount({
      currentPrice: "250.00",
      referencePrice: "200.00",
      referencePriceType: "mrp_verified",
    }),
    null,
  );
});

test("freshness, availability labels, status metadata, and route guards", () => {
  assert.equal(getFreshnessMeta("fresh").label, "Fresh");
  assert.equal(getFreshnessMeta("stale").label, "Stale — Unconfirmed");
  assert.equal(getFreshnessMeta("unknown").label, "Unknown");
  assert.equal(getAvailabilityLabel("in_stock"), "In Stock (Observed)");
  assert.equal(getOfferStatusMeta("active").label, "Active");
  assert.equal(isProtectedApiRoute("/api/admin/attributes"), true);
  assert.equal(isProtectedApiRoute("/api/admin/offers"), true);
  assert.equal(isSupportedPostAuthPath("/admin/attributes"), true);
  assert.equal(isSupportedPostAuthPath("/admin/offers"), true);
});
