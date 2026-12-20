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
  formatBytes,
  getImageRoleLabel,
  getRightsStatusMeta,
  validateAltText,
  validateCatalogueImageFile,
} = await import("../coverage/test-build/lib/admin/media-validation.js");

test("validateCatalogueImageFile accepts JPEG/PNG/WebP under 15 MB and rejects SVG/empty/oversized", () => {
  assert.equal(validateCatalogueImageFile({ name: "chair.jpg", type: "image/jpeg", size: 1024 }), null);
  assert.equal(validateCatalogueImageFile({ name: "sofa.png", type: "image/png", size: 2048 }), null);
  assert.equal(validateCatalogueImageFile({ name: "lamp.webp", type: "image/webp", size: 4096 }), null);
  assert.ok(validateCatalogueImageFile({ name: "empty.png", type: "image/png", size: 0 }));
  assert.ok(validateCatalogueImageFile({ name: "icon.svg", type: "image/svg+xml", size: 100 }));
  assert.ok(validateCatalogueImageFile({ name: "huge.jpg", type: "image/jpeg", size: 16 * 1024 * 1024 }));
});

test("validateAltText, formatBytes, role labels, rights metadata, and route guards", () => {
  assert.equal(validateAltText("Oak dining table front view"), null);
  assert.ok(validateAltText("a"));
  assert.ok(validateAltText("x".repeat(281)));

  assert.equal(formatBytes(512), "512 B");
  assert.equal(formatBytes(2048), "2.0 KB");
  assert.equal(getImageRoleLabel("dimension_reference"), "Dimension Reference");
  assert.deepEqual(getRightsStatusMeta("pending_verification"), { label: "Pending Verification", variant: "warning" });
  assert.deepEqual(getRightsStatusMeta("restricted"), { label: "Restricted", variant: "error" });
  assert.deepEqual(getRightsStatusMeta("licensed"), { label: "Licensed", variant: "success" });

  assert.equal(isProtectedApiRoute("/api/admin/media"), true);
  assert.equal(isSupportedPostAuthPath("/admin/media"), true);
});
