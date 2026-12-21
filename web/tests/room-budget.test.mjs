import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import path from "node:path";
import { describe, it } from "node:test";

const WEB_ROOT = path.resolve(import.meta.dirname, "..");

describe("PART 14.7 Intelligent Room Budget Planner UI & proxy guardrails", () => {
  it("protects /projects/[id]/rooms/[id]/budget and /api/budget routes", () => {
    const routesSrc = readFileSync(path.join(WEB_ROOT, "src/config/routes.ts"), "utf8");
    assert.equal(routesSrc.includes('"/api/budget"'), true);
    assert.equal(routesSrc.includes("ROOM_BUDGET_PATH_PATTERN"), true);

    const mutatingProxies = [
      "src/app/api/budget/projects/[projectId]/rooms/[roomId]/budget-plans/route.ts",
      "src/app/api/budget/plans/[budgetId]/route.ts",
      "src/app/api/budget/plans/[budgetId]/archive/route.ts",
      "src/app/api/budget/plans/[budgetId]/allocations/route.ts",
      "src/app/api/budget/plans/[budgetId]/items/route.ts",
      "src/app/api/budget/plans/[budgetId]/items/[itemId]/route.ts",
      "src/app/api/budget/plans/[budgetId]/price-refresh/route.ts",
    ];
    for (const rel of mutatingProxies) {
      const src = readFileSync(path.join(WEB_ROOT, rel), "utf8");
      assert.equal(src.includes("validateUuidParams"), true, `Missing UUID check in ${rel}`);
      assert.equal(src.includes("mutating: true"), true, `Missing CSRF guard in ${rel}`);
      assert.equal(src.includes("NEXT_PUBLIC_"), false);
    }
  });

  it("keeps budget components free of browser storage, NEXT_PUBLIC_, and unsafe HTML", () => {
    const files = [
      "src/types/budget.ts",
      "src/components/budget/budget-overview-card.tsx",
      "src/components/budget/budget-utilization-chart.tsx",
      "src/components/budget/budget-warning-panel.tsx",
      "src/components/budget/category-budget-card.tsx",
      "src/components/budget/budget-summary-panel.tsx",
      "src/components/budget/budget-allocation-editor.tsx",
      "src/components/budget/budget-item-table.tsx",
      "src/components/budget/add-budget-item-dialog.tsx",
      "src/components/budget/budget-price-refresh-dialog.tsx",
      "src/components/budget/room-budget-planner.tsx",
    ];
    for (const rel of files) {
      const src = readFileSync(path.join(WEB_ROOT, rel), "utf8");
      assert.equal(src.includes("localStorage"), false, `localStorage in ${rel}`);
      assert.equal(src.includes("sessionStorage"), false, `sessionStorage in ${rel}`);
      assert.equal(src.includes("NEXT_PUBLIC_"), false, `NEXT_PUBLIC_ in ${rel}`);
      assert.equal(src.includes("dangerouslySetInnerHTML"), false, `dangerouslySetInnerHTML in ${rel}`);
    }

    const overviewSrc = readFileSync(
      path.join(WEB_ROOT, "src/components/budget/budget-overview-card.tsx"),
      "utf8",
    );
    assert.equal(overviewSrc.includes("Incomplete"), true);

    const chartSrc = readFileSync(
      path.join(WEB_ROOT, "src/components/budget/budget-utilization-chart.tsx"),
      "utf8",
    );
    assert.equal(chartSrc.includes('role="progressbar"'), true);
  });
});
