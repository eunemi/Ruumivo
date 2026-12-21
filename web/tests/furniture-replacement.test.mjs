import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import path from "node:path";
import { describe, it } from "node:test";

const WEB_ROOT = path.resolve(import.meta.dirname, "..");

describe("PART 14.3 AI Furniture Replacement UI & proxy guardrails", () => {
  it("protects all replacement proxy routes with UUID validation and mutating CSRF checks", () => {
    const mutatingRoutes = [
      "src/app/api/designer/customization-sessions/[sessionId]/edits/route.ts",
      "src/app/api/designer/customization-sessions/[sessionId]/edits/estimate/route.ts",
      "src/app/api/designer/customization-sessions/[sessionId]/edits/[editId]/cancel/route.ts",
    ];
    for (const rel of mutatingRoutes) {
      const src = readFileSync(path.join(WEB_ROOT, rel), "utf8");
      assert.equal(src.includes("validateUuidParams"), true, `Missing UUID check in ${rel}`);
      assert.equal(src.includes("mutating: true"), true, `Missing CSRF guard in ${rel}`);
      assert.equal(src.includes("NEXT_PUBLIC_"), false, `NEXT_PUBLIC_ in ${rel}`);
    }
    const getRoute = readFileSync(
      path.join(
        WEB_ROOT,
        "src/app/api/designer/customization-sessions/[sessionId]/edits/[editId]/route.ts",
      ),
      "utf8",
    );
    assert.equal(getRoute.includes("validateUuidParams"), true);
  });

  it("keeps replacement components free of browser storage, fake cost ETAs, and fake percentages", () => {
    const comps = [
      "src/types/replacement.ts",
      "src/components/designer/customization/replacement/replacement-product-preview.tsx",
      "src/components/designer/customization/replacement/replacement-confirmation-dialog.tsx",
      "src/components/designer/customization/replacement/replacement-progress-panel.tsx",
      "src/components/designer/customization/replacement/replacement-result-comparison.tsx",
      "src/components/designer/customization/replacement/furniture-replacement-panel.tsx",
    ];
    for (const rel of comps) {
      const src = readFileSync(path.join(WEB_ROOT, rel), "utf8");
      assert.equal(src.includes("localStorage"), false, `localStorage in ${rel}`);
      assert.equal(src.includes("sessionStorage"), false, `sessionStorage in ${rel}`);
      assert.equal(src.includes("NEXT_PUBLIC_"), false, `NEXT_PUBLIC_ in ${rel}`);
      assert.equal(src.includes("dangerouslySetInnerHTML"), false, `dangerouslySetInnerHTML in ${rel}`);
    }

    const confirmSrc = readFileSync(
      path.join(
        WEB_ROOT,
        "src/components/designer/customization/replacement/replacement-confirmation-dialog.tsx",
      ),
      "utf8",
    );
    assert.equal(confirmSrc.includes("rectangular mask only"), true);
    assert.equal(confirmSrc.includes("Escape"), true);

    const progressSrc = readFileSync(
      path.join(
        WEB_ROOT,
        "src/components/designer/customization/replacement/replacement-progress-panel.tsx",
      ),
      "utf8",
    );
    assert.equal(progressSrc.includes("%"), false);
    assert.equal(progressSrc.includes("reconciliation_required"), true);
  });
});
