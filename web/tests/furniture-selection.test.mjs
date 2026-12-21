import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import path from "node:path";
import { describe, it } from "node:test";
import { createRequire } from "node:module";

const require = createRequire(import.meta.url);
const sel = require("../coverage/test-build/lib/designer/selection.js");

const WEB_ROOT = path.resolve(import.meta.dirname, "..");

describe("PART 14.2 Interactive Furniture Selection math & guardrails", () => {
  it("transforms viewport coordinates into normalized image coordinates across letterboxing", () => {
    const rect = sel.computeContainedImageRect({
      containerWidth: 800,
      containerHeight: 600,
      naturalWidth: 1600,
      naturalHeight: 900,
    });
    // Center of letterboxed image (400, 300) relative to container at (100, 50)
    const center = sel.viewportPointToNormalized({
      clientX: 500,
      clientY: 350,
      containerLeft: 100,
      containerTop: 50,
      rect,
    });
    assert.ok(center);
    assert.equal(center.x, 0.5);
    assert.equal(center.y, 0.5);

    // Point above top letterbox bar clamps cleanly to y=0
    const above = sel.viewportPointToNormalized({
      clientX: 100,
      clientY: 50,
      containerLeft: 100,
      containerTop: 50,
      rect,
    });
    assert.equal(above.x, 0);
    assert.equal(above.y, 0);
  });

  it("validates manual drag creation, move clamping, and corner resizing", () => {
    assert.equal(
      sel.createManualBoxFromDrag({ startX: 0.2, startY: 0.2, endX: 0.21, endY: 0.5 }),
      null,
    );
    const box = sel.createManualBoxFromDrag({ startX: 0.7, startY: 0.6, endX: 0.2, endY: 0.2 });
    assert.ok(box);
    assert.equal(box.x, 0.2);
    assert.equal(box.y, 0.2);
    assert.equal(box.width, 0.5);
    assert.equal(box.height, 0.4);

    const moved = sel.moveManualBox(box, 0.8, 0.8);
    assert.equal(moved.x, 0.5);
    assert.equal(moved.y, 0.6);

    const shrunk = sel.resizeManualBox(box, "se", -1, -1);
    assert.equal(shrunk.width, 0.04);
    assert.equal(shrunk.height, 0.04);
  });

  it("detects stale selections on revision switch or refresh_required recognition state", () => {
    assert.equal(
      sel.isSelectionStaleForRevision({
        selectionRevisionId: "rev-1",
        currentRevisionId: "rev-2",
        recognitionState: "valid",
        selectionType: "recognized_object",
      }),
      true,
    );
    assert.equal(
      sel.isSelectionStaleForRevision({
        selectionRevisionId: "rev-2",
        currentRevisionId: "rev-2",
        recognitionState: "refresh_required",
        selectionType: "recognized_object",
      }),
      true,
    );
    assert.equal(
      sel.isSelectionStaleForRevision({
        selectionRevisionId: "rev-2",
        currentRevisionId: "rev-2",
        recognitionState: "refresh_required",
        selectionType: "manual_region",
      }),
      false,
    );
  });

  it("keeps PART 14.2 components and proxies free of browser storage, NEXT_PUBLIC_, and fake segmentation", () => {
    const files = [
      "src/types/selection.ts",
      "src/lib/designer/selection.ts",
      "src/app/api/catalogue/search/route.ts",
      "src/app/api/designer/customization-sessions/[sessionId]/selection/validate/route.ts",
      "src/components/designer/customization/furniture-bounding-box.tsx",
      "src/components/designer/customization/furniture-selection-overlay.tsx",
      "src/components/designer/customization/furniture-selection-toolbar.tsx",
      "src/components/designer/customization/furniture-selection-canvas.tsx",
      "src/components/designer/customization/selected-furniture-panel.tsx",
      "src/components/designer/customization/replacement-product-picker.tsx",
      "src/components/designer/customization/customization-workspace.tsx",
    ];
    for (const rel of files) {
      const src = readFileSync(path.join(WEB_ROOT, rel), "utf8");
      assert.equal(src.includes("localStorage"), false, `localStorage in ${rel}`);
      assert.equal(src.includes("sessionStorage"), false, `sessionStorage in ${rel}`);
      assert.equal(src.includes("NEXT_PUBLIC_"), false, `NEXT_PUBLIC_ in ${rel}`);
      assert.equal(src.includes("dangerouslySetInnerHTML"), false, `dangerouslySetInnerHTML in ${rel}`);
    }

    const panel = readFileSync(
      path.join(WEB_ROOT, "src/components/designer/customization/selected-furniture-panel.tsx"),
      "utf8",
    );
    assert.equal(panel.includes("Keyboard adjust"), true);
    assert.equal(panel.includes("not an AI-recognized"), true);
  });
});
