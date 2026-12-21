import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import path from "node:path";
import { describe, it } from "node:test";

const WEB_ROOT = path.resolve(import.meta.dirname, "..");

describe("PART 14.4 AI Furniture Addition & Removal UI guardrails", () => {
  it("keeps edit components free of browser storage, NEXT_PUBLIC_, unsafe HTML, and fake percentages", () => {
    const files = [
      "src/types/furniture-edits.ts",
      "src/components/designer/customization/edits/furniture-placement-overlay.tsx",
      "src/components/designer/customization/edits/furniture-edit-confirmation-dialog.tsx",
      "src/components/designer/customization/edits/customization-progress-panel.tsx",
      "src/components/designer/customization/edits/design-edit-result-comparison.tsx",
      "src/components/designer/customization/edits/add-furniture-panel.tsx",
      "src/components/designer/customization/edits/remove-furniture-panel.tsx",
    ];
    for (const rel of files) {
      const src = readFileSync(path.join(WEB_ROOT, rel), "utf8");
      assert.equal(src.includes("localStorage"), false, `localStorage in ${rel}`);
      assert.equal(src.includes("sessionStorage"), false, `sessionStorage in ${rel}`);
      assert.equal(src.includes("NEXT_PUBLIC_"), false, `NEXT_PUBLIC_ in ${rel}`);
      assert.equal(src.includes("dangerouslySetInnerHTML"), false, `dangerouslySetInnerHTML in ${rel}`);
    }

    const overlaySrc = readFileSync(
      path.join(WEB_ROOT, "src/components/designer/customization/edits/furniture-placement-overlay.tsx"),
      "utf8",
    );
    assert.equal(overlaySrc.includes("not to scale"), true);
    assert.equal(overlaySrc.includes("Not a physically scaled preview"), true);

    const dialogSrc = readFileSync(
      path.join(WEB_ROOT, "src/components/designer/customization/edits/furniture-edit-confirmation-dialog.tsx"),
      "utf8",
    );
    assert.equal(dialogSrc.includes("rectangular mask only"), true);
    assert.equal(dialogSrc.includes("AI-generated plausible background reconstruction"), true);
    assert.equal(dialogSrc.includes("Escape"), true);

    const progressSrc = readFileSync(
      path.join(WEB_ROOT, "src/components/designer/customization/edits/customization-progress-panel.tsx"),
      "utf8",
    );
    assert.equal(progressSrc.includes("%"), false);
    assert.equal(progressSrc.includes("reconciliation_required"), true);
    assert.equal(progressSrc.includes("preparing_reference_image"), true);
  });

  it("exposes accessible tool tabs in CustomizationWorkspace", () => {
    const wsSrc = readFileSync(
      path.join(WEB_ROOT, "src/components/designer/customization/customization-workspace.tsx"),
      "utf8",
    );
    assert.equal(wsSrc.includes('role="tablist"'), true);
    assert.equal(wsSrc.includes('role="tabpanel"'), true);
    assert.equal(wsSrc.includes("AddFurniturePanel"), true);
    assert.equal(wsSrc.includes("RemoveFurniturePanel"), true);
    assert.equal(wsSrc.includes("FurnitureReplacementPanel"), true);
  });
});
