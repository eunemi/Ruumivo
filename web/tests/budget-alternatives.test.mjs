import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import path from "node:path";
import { describe, it } from "node:test";

const WEB_ROOT = path.resolve(import.meta.dirname, "..");

describe("PART 14.8 Budget-Based Furniture Alternatives & Optimization guardrails", () => {
  it("guards all 5 new alternative & optimization proxy routes with UUID and CSRF checks", () => {
    const getProxy = readFileSync(
      path.join(WEB_ROOT, "src/app/api/budget/plans/[budgetId]/items/[itemId]/alternatives/route.ts"),
      "utf8",
    );
    assert.equal(getProxy.includes("validateUuidParams"), true);
    assert.equal(getProxy.includes("NEXT_PUBLIC_"), false);

    const mutatingProxies = [
      "src/app/api/budget/plans/[budgetId]/alternatives/preview/route.ts",
      "src/app/api/budget/plans/[budgetId]/alternatives/apply/route.ts",
      "src/app/api/budget/plans/[budgetId]/optimization/preview/route.ts",
      "src/app/api/budget/plans/[budgetId]/optimization/apply/route.ts",
    ];
    for (const rel of mutatingProxies) {
      const src = readFileSync(path.join(WEB_ROOT, rel), "utf8");
      assert.equal(src.includes("validateUuidParams"), true, `Missing UUID check in ${rel}`);
      assert.equal(src.includes("mutating: true"), true, `Missing CSRF check in ${rel}`);
      assert.equal(src.includes("NEXT_PUBLIC_"), false);
    }
  });

  it("keeps alternative and optimization UI safe, accessible, and non-AI-mutating", () => {
    const files = [
      "src/types/budget-alternatives.ts",
      "src/components/budget/potential-savings-indicator.tsx",
      "src/components/budget/affordable-furniture-card.tsx",
      "src/components/budget/furniture-alternative-comparison.tsx",
      "src/components/budget/budget-substitution-confirmation.tsx",
      "src/components/budget/budget-alternative-panel.tsx",
      "src/components/budget/optimization-preview-dialog.tsx",
      "src/components/budget/budget-optimization-panel.tsx",
    ];
    for (const rel of files) {
      const src = readFileSync(path.join(WEB_ROOT, rel), "utf8");
      assert.equal(src.includes("localStorage"), false, `localStorage in ${rel}`);
      assert.equal(src.includes("sessionStorage"), false, `sessionStorage in ${rel}`);
      assert.equal(src.includes("NEXT_PUBLIC_"), false, `NEXT_PUBLIC_ in ${rel}`);
      assert.equal(src.includes("dangerouslySetInnerHTML"), false, `dangerouslySetInnerHTML in ${rel}`);
      assert.equal(src.includes("window.open"), false, `auto window.open in ${rel}`);
    }

    const confirmSrc = readFileSync(
      path.join(WEB_ROOT, "src/components/budget/budget-substitution-confirmation.tsx"),
      "utf8",
    );
    assert.equal(confirmSrc.includes('role="dialog"'), true);
    assert.equal(confirmSrc.includes("aria-modal=\"true\""), true);
    assert.equal(confirmSrc.includes("AI-generated room image"), true);

    const optSrc = readFileSync(
      path.join(WEB_ROOT, "src/components/budget/optimization-preview-dialog.tsx"),
      "utf8",
    );
    assert.equal(optSrc.includes("Read-Only Preview"), true);
    assert.equal(optSrc.includes('role="dialog"'), true);

    const cardSrc = readFileSync(
      path.join(WEB_ROOT, "src/components/budget/affordable-furniture-card.tsx"),
      "utf8",
    );
    assert.equal(cardSrc.includes("verify physical room fit"), true);
  });
});
