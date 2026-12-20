import assert from "node:assert/strict";
import fs from "node:fs";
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

const {
  ADMIN_LOGIN_ROUTE,
  isProtectedRoute,
  isAuthNoStoreRoute,
  isSupportedPostAuthPath,
} = await import("../coverage/test-build/config/routes.js");

const { sanitizeInternalRedirect } = await import(
  "../coverage/test-build/lib/supabase/redirects.js"
);

const { hasAdminPermission } = await import(
  "../coverage/test-build/types/admin.js"
);

test("admin routes enforce protection while excluding /admin/login from redirect loops", () => {
  assert.equal(ADMIN_LOGIN_ROUTE, "/admin/login");
  assert.equal(isProtectedRoute("/admin"), true);
  assert.equal(isProtectedRoute("/admin/ai-usage"), true);
  assert.equal(isProtectedRoute("/admin/access-denied"), true);
  assert.equal(isProtectedRoute("/admin/login"), false);

  assert.equal(isAuthNoStoreRoute("/admin"), true);
  assert.equal(isAuthNoStoreRoute("/admin/login"), true);
  assert.equal(isAuthNoStoreRoute("/admin/ai-usage"), true);
});

test("admin redirect sanitization blocks open redirects and accepts safe internal admin paths", () => {
  assert.equal(isSupportedPostAuthPath("/admin"), true);
  assert.equal(isSupportedPostAuthPath("/admin/ai-usage"), true);
  assert.equal(sanitizeInternalRedirect("/admin", "/dashboard"), "/admin");
  assert.equal(sanitizeInternalRedirect("https://evil.example/admin", "/admin"), "/admin");
  assert.equal(sanitizeInternalRedirect("//evil.example/admin", "/admin"), "/admin");
  assert.equal(sanitizeInternalRedirect("/%2f/evil.example", "/admin"), "/admin");
});

test("hasAdminPermission rejects wildcards and grants only explicit matches", () => {
  const perms = ["admin.access", "catalogue.read"];
  assert.equal(hasAdminPermission(perms, "catalogue.read"), true);
  assert.equal(hasAdminPermission(perms, "catalogue.products.publish"), false);
  assert.equal(hasAdminPermission(perms, "*"), false);
  assert.equal(hasAdminPermission(perms, "catalogue.*"), false);
  assert.equal(hasAdminPermission(perms, ""), false);
});

test("admin frontend modules never use localStorage, sessionStorage, or NEXT_PUBLIC_ secrets", () => {
  const dirs = [
    path.resolve("src/lib/admin"),
    path.resolve("src/components/admin"),
    path.resolve("src/app/admin"),
    path.resolve("src/app/(protected)/admin"),
  ];
  const files = [];
  for (const dir of dirs) {
    if (!fs.existsSync(dir)) continue;
    const walk = (d) => {
      for (const entry of fs.readdirSync(d, { withFileTypes: true })) {
        const full = path.join(d, entry.name);
        if (entry.isDirectory()) walk(full);
        else if (/\.(ts|tsx)$/.test(entry.name)) files.push(full);
      }
    };
    walk(dir);
  }
  assert.ok(files.length >= 6);
  for (const file of files) {
    const raw = fs.readFileSync(file, "utf8");
    const content = raw
      .replace(/\/\*[\s\S]*?\*\//g, "")
      .replace(/\/\/.*$/gm, "");
    assert.doesNotMatch(content, /localStorage|sessionStorage/);
    assert.doesNotMatch(content, /NEXT_PUBLIC_.*(ADMIN|SECRET|SERVICE_ROLE)/);
  }
});
