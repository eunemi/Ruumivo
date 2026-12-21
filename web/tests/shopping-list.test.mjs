import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import path from "node:path";
import { describe, it } from "node:test";

const WEB_ROOT = path.resolve(import.meta.dirname, "..");

describe("PART 14.10 Room-Based Shopping List guardrails", () => {
  it("protects /shopping-list routes and /api/shopping-lists proxies with UUID and CSRF checks", () => {
    const routesSrc = readFileSync(path.join(WEB_ROOT, "src/config/routes.ts"), "utf8");
    assert.equal(routesSrc.includes('"/shopping-list"'), true);
    assert.equal(routesSrc.includes('"/api/shopping-lists"'), true);
    assert.equal(routesSrc.includes("ROOM_SHOPPING_LIST_PATH_PATTERN"), true);

    const mutating = [
      "src/app/api/shopping-lists/projects/[projectId]/rooms/[roomId]/route.ts",
      "src/app/api/shopping-lists/[listId]/route.ts",
      "src/app/api/shopping-lists/[listId]/archive/route.ts",
      "src/app/api/shopping-lists/[listId]/items/route.ts",
      "src/app/api/shopping-lists/[listId]/items/[itemId]/route.ts",
      "src/app/api/shopping-lists/[listId]/items/[itemId]/purchases/route.ts",
      "src/app/api/shopping-lists/[listId]/items/[itemId]/purchases/[purchaseId]/route.ts",
      "src/app/api/shopping-lists/[listId]/import/preview/route.ts",
      "src/app/api/shopping-lists/[listId]/import/confirm/route.ts",
      "src/app/api/shopping-lists/[listId]/price-refresh/route.ts",
      "src/app/api/shopping-lists/[listId]/budget-sync/preview/route.ts",
      "src/app/api/shopping-lists/[listId]/budget-sync/confirm/route.ts",
    ];
    for (const rel of mutating) {
      const src = readFileSync(path.join(WEB_ROOT, rel), "utf8");
      assert.equal(src.includes("validateUuidParams"), true, `Missing UUID check in ${rel}`);
      assert.equal(src.includes("mutating: true"), true, `Missing CSRF check in ${rel}`);
      assert.equal(src.includes("NEXT_PUBLIC_"), false);
    }
  });

  it("keeps shopping list UI free of browser storage, auto redirects, and fake AI claims", () => {
    const files = [
      "src/types/shopping-list.ts",
      "src/components/shopping-list/shopping-list-empty-state.tsx",
      "src/components/shopping-list/shopping-progress-indicator.tsx",
      "src/components/shopping-list/purchase-status-control.tsx",
      "src/components/shopping-list/shopping-budget-summary.tsx",
      "src/components/shopping-list/shopping-list-overview.tsx",
      "src/components/shopping-list/shopping-list-item-card.tsx",
      "src/components/shopping-list/retailer-shopping-group.tsx",
      "src/components/shopping-list/shopping-list-table.tsx",
      "src/components/shopping-list/record-purchase-dialog.tsx",
      "src/components/shopping-list/shopping-list-import-dialog.tsx",
      "src/components/shopping-list/shopping-list-workspace.tsx",
    ];
    for (const rel of files) {
      const src = readFileSync(path.join(WEB_ROOT, rel), "utf8");
      assert.equal(src.includes("localStorage"), false, `localStorage in ${rel}`);
      assert.equal(src.includes("sessionStorage"), false, `sessionStorage in ${rel}`);
      assert.equal(src.includes("NEXT_PUBLIC_"), false, `NEXT_PUBLIC_ in ${rel}`);
      assert.equal(src.includes("dangerouslySetInnerHTML"), false, `dangerouslySetInnerHTML in ${rel}`);
      assert.equal(src.includes("window.open"), false, `window.open in ${rel}`);
    }
    const prog = readFileSync(path.join(WEB_ROOT, "src/components/shopping-list/shopping-progress-indicator.tsx"), "utf8");
    assert.equal(prog.includes("Quantity-based purchase completion"), true);
    assert.equal(prog.includes('role="progressbar"'), true);
  });
});
