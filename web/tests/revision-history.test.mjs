import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import path from "node:path";
import { describe, it } from "node:test";

const WEB_ROOT = path.resolve(import.meta.dirname, "..");

describe("PART 14.6 Revision History, Undo/Redo, Branching & Comparison guardrails", () => {
  it("protects all 4 new proxy routes with UUID validation and mutating CSRF checks", () => {
    for (const rel of [
      "src/app/api/designer/customization-sessions/[sessionId]/undo/route.ts",
      "src/app/api/designer/customization-sessions/[sessionId]/redo/route.ts",
    ]) {
      const src = readFileSync(path.join(WEB_ROOT, rel), "utf8");
      assert.equal(src.includes("validateUuidParams"), true, `Missing UUID check in ${rel}`);
      assert.equal(src.includes("mutating: true"), true, `Missing CSRF guard in ${rel}`);
      assert.equal(src.includes("NEXT_PUBLIC_"), false);
    }
    for (const rel of [
      "src/app/api/designer/customization-sessions/[sessionId]/revision-tree/route.ts",
      "src/app/api/designer/customization-sessions/[sessionId]/navigation-state/route.ts",
    ]) {
      const src = readFileSync(path.join(WEB_ROOT, rel), "utf8");
      assert.equal(src.includes("validateUuidParams"), true);
      assert.equal(src.includes("NEXT_PUBLIC_"), false);
    }
  });

  it("keeps history & comparison modules free of browser storage, NEXT_PUBLIC_, and unsafe HTML", () => {
    const files = [
      "src/types/revision-history.ts",
      "src/components/designer/customization/history/undo-redo-toolbar.tsx",
      "src/components/designer/customization/history/revision-thumbnail-card.tsx",
      "src/components/designer/customization/history/revision-timeline.tsx",
      "src/components/designer/customization/history/revision-branch-tree.tsx",
      "src/components/designer/customization/history/revision-restore-dialog.tsx",
      "src/components/designer/customization/history/revision-comparison-panel.tsx",
      "src/components/designer/customization/history/design-history-panel.tsx",
    ];
    for (const rel of files) {
      const src = readFileSync(path.join(WEB_ROOT, rel), "utf8");
      assert.equal(src.includes("localStorage"), false, `localStorage in ${rel}`);
      assert.equal(src.includes("sessionStorage"), false, `sessionStorage in ${rel}`);
      assert.equal(src.includes("NEXT_PUBLIC_"), false, `NEXT_PUBLIC_ in ${rel}`);
      assert.equal(src.includes("dangerouslySetInnerHTML"), false, `dangerouslySetInnerHTML in ${rel}`);
    }

    const compSrc = readFileSync(
      path.join(WEB_ROOT, "src/components/designer/customization/history/revision-comparison-panel.tsx"),
      "utf8",
    );
    assert.equal(compSrc.includes("PrivateBeforeAfterSlider"), true);
    assert.equal(compSrc.includes("SideBySideComparison"), true);

    const wsSrc = readFileSync(
      path.join(WEB_ROOT, "src/components/designer/customization/customization-workspace.tsx"),
      "utf8",
    );
    assert.equal(wsSrc.includes("isEditableKeyboardTarget"), true);
    assert.equal(wsSrc.includes("UndoRedoToolbar"), true);
    assert.equal(wsSrc.includes("DesignHistoryPanel"), true);
  });
});
