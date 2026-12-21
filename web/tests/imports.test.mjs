import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import test from "node:test";
import { fileURLToPath } from "node:url";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const buildDir = path.join(__dirname, "../coverage/test-build");

const {
  MAX_IMPORT_FILE_BYTES,
  computeActualProgressPercent,
  getImportStatusMeta,
  isActiveImportStatus,
  isTerminalImportStatus,
  validateImportUploadFile,
} = await import(path.join(buildDir, "lib/admin/imports-validation.js"));

const { isProtectedRoute, isSupportedPostAuthPath } = await import(
  path.join(buildDir, "config/routes.js")
);

test("bulk import upload validation rejects legacy XLS, XLSM, traversal, empty, and >20 MB", () => {
  assert.equal(validateImportUploadFile({ name: "products.csv", size: 1024 }), null);
  assert.equal(validateImportUploadFile({ name: "workbook.xlsx", size: 2048 }), null);
  assert.ok(validateImportUploadFile({ name: "legacy.xls", size: 1024 }));
  assert.ok(validateImportUploadFile({ name: "macro.xlsm", size: 1024 }));
  assert.ok(validateImportUploadFile({ name: "../evil.csv", size: 1024 }));
  assert.ok(validateImportUploadFile({ name: "empty.csv", size: 0 }));
  assert.ok(validateImportUploadFile({ name: "big.csv", size: MAX_IMPORT_FILE_BYTES + 1 }));
});

test("import lifecycle status helpers calculate real progress and stop polling on terminal states", () => {
  assert.equal(computeActualProgressPercent(0, 100), 0);
  assert.equal(computeActualProgressPercent(33, 100), 33);
  assert.equal(computeActualProgressPercent(100, 100), 100);
  assert.equal(computeActualProgressPercent(0, 0), 0);

  assert.equal(isTerminalImportStatus("completed"), true);
  assert.equal(isTerminalImportStatus("reconciliation_required"), true);
  assert.equal(isTerminalImportStatus("processing"), false);
  assert.equal(isActiveImportStatus("processing"), true);
  assert.equal(getImportStatusMeta("reconciliation_required").variant, "error");
});

test("admin import routes remain protected and allowlisted for safe post-auth redirects", () => {
  assert.equal(isProtectedRoute("/admin/import"), true);
  assert.equal(isProtectedRoute("/admin/import/11111111-1111-1111-1111-111111111111"), true);
  assert.equal(isSupportedPostAuthPath("/admin/import"), true);
  assert.equal(
    isSupportedPostAuthPath("/admin/import/11111111-1111-1111-1111-111111111111"),
    true,
  );
});

test("admin import UI avoids localStorage, sessionStorage, and NEXT_PUBLIC_ secrets", () => {
  const dir = path.join(__dirname, "../src/components/admin/imports");
  for (const file of fs.readdirSync(dir)) {
    const content = fs.readFileSync(path.join(dir, file), "utf8");
    assert.ok(!content.includes("localStorage"), `${file} must not use localStorage`);
    assert.ok(!content.includes("sessionStorage"), `${file} must not use sessionStorage`);
    assert.ok(!content.includes("NEXT_PUBLIC_"), `${file} must not use NEXT_PUBLIC_`);
  }
});
