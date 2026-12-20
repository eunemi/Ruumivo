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
  getCategoryStatusPresentation,
  getValidParentOptions,
  normalizeCategorySlug,
  validateCategoryForm,
} = await import("../coverage/test-build/lib/admin/category-validation.js");

test("normalizeCategorySlug matches backend ASCII rules and rejects empty non-Latin output", () => {
  assert.equal(normalizeCategorySlug("Sofas and Seating"), "sofas-and-seating");
  assert.equal(normalizeCategorySlug("  TV Units & Media! "), "tv-units-media");
  assert.equal(normalizeCategorySlug("सोफा"), "");
});

test("validateCategoryForm enforces DB bounds (name 2..100, slug 2..80, desc <= 1000, sort >= 0)", () => {
  assert.deepEqual(
    validateCategoryForm({ name: "Tables", slug: "tables", description: "", sortOrder: "0" }),
    {},
  );
  const bad = validateCategoryForm({ name: "A", slug: "Bad Slug", description: "x".repeat(1001), sortOrder: "-1" });
  assert.ok(bad.name);
  assert.ok(bad.slug);
  assert.ok(bad.description);
  assert.ok(bad.sortOrder);
});

test("getValidParentOptions excludes self, descendants, and depth-3 overflow moves", () => {
  const mk = (id, name, parent_id, depth) => ({
    id,
    parent_id,
    parent_name: null,
    name,
    slug: name.toLowerCase(),
    description: null,
    image_path: null,
    sort_order: 0,
    is_active: true,
    effectively_active: true,
    depth,
    direct_product_count: 0,
    subtree_product_count: 0,
    child_count: 0,
    created_at: "2026-12-20T00:00:00Z",
    updated_at: "2026-12-20T00:00:00Z",
  });
  const r1 = mk("r1", "R1", null, 1);
  const r2 = mk("r2", "R2", null, 1);
  const l2 = mk("l2", "L2", "r1", 2);
  const l3 = mk("l3", "L3", "l2", 3);
  const l2b = mk("l2b", "L2B", "r2", 2);
  const all = [r1, r2, l2, l3, l2b];

  // Editing l2 (height 1 because of l3) can only attach under r2 (depth 1 -> 1+1+1=3), NOT r1(self-parent ok? Wait r1 IS allowed unless excluded—l2's parent r1 has depth 1), NOT l2, NOT l3, NOT l2b (depth 2+1+1=4).
  const options = getValidParentOptions(all, l2).map((c) => c.id);
  assert.ok(options.includes("r1"));
  assert.ok(options.includes("r2"));
  assert.ok(!options.includes("l2"));
  assert.ok(!options.includes("l3"));
  assert.ok(!options.includes("l2b"));
});

test("status presentation uses explicit non-color labels and /api/admin is protected", () => {
  assert.equal(getCategoryStatusPresentation({ is_active: true, effectively_active: true }).label, "Active");
  assert.equal(getCategoryStatusPresentation({ is_active: true, effectively_active: false }).label, "Hidden by Inactive Parent");
  assert.equal(getCategoryStatusPresentation({ is_active: false, effectively_active: false }).label, "Inactive");
  assert.equal(isProtectedApiRoute("/api/admin/categories/tree"), true);
  assert.equal(isSupportedPostAuthPath("/admin/categories"), true);
});
