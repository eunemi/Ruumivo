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
  getPublicationStatusMeta,
  normalizeProductSlug,
  normalizeSku,
  validateProductForm,
  validateVariantForm,
} = await import("../coverage/test-build/lib/admin/product-validation.js");

test("normalizeProductSlug and normalizeSku match backend rules", () => {
  assert.equal(normalizeProductSlug("Nordic Comfort Sofa!"), "nordic-comfort-sofa");
  assert.equal(normalizeProductSlug("सोफा"), "");
  assert.equal(normalizeSku("  rmv-sofa_01/a "), "RMV-SOFA_01/A");
});

test("validateProductForm enforces PART 13.1 bounds and required category", () => {
  assert.deepEqual(
    validateProductForm({
      name: "Test Modular Sofa",
      slug: "test-modular-sofa",
      categoryId: "11111111-1111-4111-8111-111111111111",
      shortDescription: "Short summary",
      description: "Detailed description",
      modelNumber: "MDL-01",
    }),
    {},
  );
  const bad = validateProductForm({
    name: "A",
    slug: "Invalid Slug",
    categoryId: "",
    shortDescription: "x".repeat(321),
    description: "x".repeat(5001),
    modelNumber: "m".repeat(121),
  });
  assert.ok(bad.name);
  assert.ok(bad.slug);
  assert.ok(bad.categoryId);
  assert.ok(bad.shortDescription);
  assert.ok(bad.description);
  assert.ok(bad.modelNumber);
});

test("validateVariantForm rejects zero/negative dimensions and allows blank unknown values", () => {
  assert.deepEqual(
    validateVariantForm({
      sku: "RMV-001",
      variantName: "Natural Oak",
      colorHex: "#D4B996",
      widthMm: "",
      depthMm: "900",
      heightMm: "",
      weightGrams: "",
    }),
    {},
  );
  const bad = validateVariantForm({
    sku: "x",
    variantName: "",
    colorHex: "red",
    widthMm: "0",
    depthMm: "-5",
    heightMm: "50001",
    weightGrams: "0",
  });
  assert.ok(bad.sku);
  assert.ok(bad.variantName);
  assert.ok(bad.colorHex);
  assert.ok(bad.widthMm);
  assert.ok(bad.depthMm);
  assert.ok(bad.heightMm);
  assert.ok(bad.weightGrams);
});

test("publication status metadata and admin product route guards match policy", () => {
  assert.deepEqual(getPublicationStatusMeta("draft"), { label: "Draft", variant: "warning" });
  assert.deepEqual(getPublicationStatusMeta("published"), { label: "Published", variant: "success" });
  assert.deepEqual(getPublicationStatusMeta("archived"), { label: "Archived", variant: "neutral" });

  assert.equal(isProtectedApiRoute("/api/admin/products"), true);
  assert.equal(isProtectedApiRoute("/api/admin/products/options"), true);
  assert.equal(isSupportedPostAuthPath("/admin/products"), true);
  assert.equal(isSupportedPostAuthPath("/admin/products/new"), true);
  assert.equal(
    isSupportedPostAuthPath("/admin/products/11111111-1111-4111-8111-111111111111"),
    true,
  );
  assert.equal(
    isSupportedPostAuthPath("/admin/products/11111111-1111-4111-8111-111111111111/edit"),
    true,
  );
  assert.equal(isSupportedPostAuthPath("/admin/products/not-a-uuid/edit"), false);
});
