import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import path from "node:path";
import { describe, it } from "node:test";

const WEB_ROOT = path.resolve(import.meta.dirname, "..");

describe("PART 14.5 AI Furniture Appearance Customization UI guardrails", () => {
  it("keeps appearance components free of browser storage, NEXT_PUBLIC_, CSS room filters, unsafe HTML, and fake percentages", () => {
    const files = [
      "src/types/appearance.ts",
      "src/components/designer/customization/appearance/color-palette-picker.tsx",
      "src/components/designer/customization/appearance/material-swatch-grid.tsx",
      "src/components/designer/customization/appearance/appearance-edit-confirmation-dialog.tsx",
      "src/components/designer/customization/appearance/appearance-comparison-panel.tsx",
      "src/components/designer/customization/appearance/appearance-edit-shell.tsx",
      "src/components/designer/customization/appearance/color-customization-panel.tsx",
      "src/components/designer/customization/appearance/material-customization-panel.tsx",
      "src/components/designer/customization/appearance/texture-customization-panel.tsx",
      "src/components/designer/customization/appearance/finish-customization-panel.tsx",
    ];
    for (const rel of files) {
      const src = readFileSync(path.join(WEB_ROOT, rel), "utf8");
      assert.equal(src.includes("localStorage"), false, `localStorage in ${rel}`);
      assert.equal(src.includes("sessionStorage"), false, `sessionStorage in ${rel}`);
      assert.equal(src.includes("NEXT_PUBLIC_"), false, `NEXT_PUBLIC_ in ${rel}`);
      assert.equal(src.includes("dangerouslySetInnerHTML"), false, `dangerouslySetInnerHTML in ${rel}`);
    }

    const pickerSrc = readFileSync(
      path.join(WEB_ROOT, "src/components/designer/customization/appearance/color-palette-picker.tsx"),
      "utf8",
    );
    assert.equal(pickerSrc.includes("exact HEX reproduction is not guaranteed"), true);
    assert.equal(pickerSrc.includes("aria-pressed"), true);

    const swatchSrc = readFileSync(
      path.join(WEB_ROOT, "src/components/designer/customization/appearance/material-swatch-grid.tsx"),
      "utf8",
    );
    assert.equal(swatchSrc.includes("Illustrative swatches"), true);
    assert.equal(swatchSrc.includes("aria-pressed"), true);

    const compSrc = readFileSync(
      path.join(WEB_ROOT, "src/components/designer/customization/appearance/appearance-comparison-panel.tsx"),
      "utf8",
    );
    assert.equal(compSrc.includes("%"), false);
    assert.equal(compSrc.includes("reconciliation_required"), true);

    const wsSrc = readFileSync(
      path.join(WEB_ROOT, "src/components/designer/customization/customization-workspace.tsx"),
      "utf8",
    );
    assert.equal(wsSrc.includes("ColorCustomizationPanel"), true);
    assert.equal(wsSrc.includes("MaterialCustomizationPanel"), true);
    assert.equal(wsSrc.includes("TextureCustomizationPanel"), true);
    assert.equal(wsSrc.includes("FinishCustomizationPanel"), true);
  });
});
