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
  getVerificationBadgeMeta,
  validateCountryCode,
  validateHostnameInput,
  validateLogoFile,
} = await import("../coverage/test-build/lib/admin/brands-retailers-validation.js");

test("validateCountryCode, validateLogoFile, and validateHostnameInput", () => {
  assert.equal(validateCountryCode("in"), null);
  assert.equal(validateCountryCode(""), null);
  assert.ok(validateCountryCode("IND"));

  assert.equal(validateLogoFile({ name: "logo.png", type: "image/png", size: 1024 }), null);
  assert.ok(validateLogoFile({ name: "logo.svg", type: "image/svg+xml", size: 100 }));
  assert.ok(validateLogoFile({ name: "big.png", type: "image/png", size: 6 * 1024 * 1024 }));

  assert.equal(validateHostnameInput("shop.example.com"), null);
  assert.ok(validateHostnameInput("*.example.com"));
  assert.ok(validateHostnameInput("https://shop.example.com"));
});

test("verification badges and protected brand/retailer routes", () => {
  assert.equal(getVerificationBadgeMeta("verified").label, "Verified");
  assert.equal(getVerificationBadgeMeta("pending_review").label, "Pending Review");
  assert.equal(getVerificationBadgeMeta("revoked").label, "Revoked");
  assert.equal(isProtectedApiRoute("/api/admin/brands"), true);
  assert.equal(isProtectedApiRoute("/api/admin/retailers"), true);
  assert.equal(isSupportedPostAuthPath("/admin/brands"), true);
  assert.equal(isSupportedPostAuthPath("/admin/brands/new"), true);
  assert.equal(isSupportedPostAuthPath("/admin/brands/11111111-1111-4111-8111-111111111111"), true);
  assert.equal(isSupportedPostAuthPath("/admin/retailers"), true);
  assert.equal(isSupportedPostAuthPath("/admin/retailers/new"), true);
  assert.equal(isSupportedPostAuthPath("/admin/retailers/11111111-1111-4111-8111-111111111111"), true);
});
