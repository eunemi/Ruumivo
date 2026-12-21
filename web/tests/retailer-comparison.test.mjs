import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import path from "node:path";
import { describe, it } from "node:test";

const WEB_ROOT = path.resolve(import.meta.dirname, "..");

describe("PART 14.11 Smart Retailer Price Comparison guardrails", () => {
  it("guards public GET proxies with validation and 503 fail-closed behavior", () => {
    const publicRoutes = [
      "src/app/api/catalogue/products/[slug]/variants/[variantId]/price-comparison/route.ts",
      "src/app/api/catalogue/offers/[offerId]/price-history/route.ts",
    ];
    for (const rel of publicRoutes) {
      const src = readFileSync(path.join(WEB_ROOT, rel), "utf8");
      assert.equal(src.includes("RUUMIVO_API_BASE_URL"), true, `Missing server API env in ${rel}`);
      assert.equal(src.includes("503"), true, `Missing 503 fail-closed in ${rel}`);
      assert.equal(src.includes("no-store"), true, `Missing no-store header in ${rel}`);
      assert.equal(src.includes("NEXT_PUBLIC_"), false, `Unexpected NEXT_PUBLIC_ in ${rel}`);
    }
  });

  it("guards private offer-change POST proxies with UUID and CSRF checks", () => {
    const privateRoutes = [
      "src/app/api/shopping-lists/[listId]/items/[itemId]/offer-change/preview/route.ts",
      "src/app/api/shopping-lists/[listId]/items/[itemId]/offer-change/confirm/route.ts",
      "src/app/api/budget/plans/[budgetId]/items/[itemId]/offer-change/preview/route.ts",
      "src/app/api/budget/plans/[budgetId]/items/[itemId]/offer-change/confirm/route.ts",
    ];
    for (const rel of privateRoutes) {
      const src = readFileSync(path.join(WEB_ROOT, rel), "utf8");
      assert.equal(src.includes("validateUuidParams"), true, `Missing UUID guard in ${rel}`);
      assert.equal(src.includes("mutating: true"), true, `Missing CSRF guard in ${rel}`);
      assert.equal(src.includes("NEXT_PUBLIC_"), false, `Unexpected NEXT_PUBLIC_ in ${rel}`);
    }
  });

  it("keeps comparison UI accessible, free of browser storage, and free of internet-wide claims", () => {
    const files = [
      "src/types/retailer-comparison.ts",
      "src/components/retailer-comparison/price-freshness-indicator.tsx",
      "src/components/retailer-comparison/lowest-recorded-price-indicator.tsx",
      "src/components/retailer-comparison/budget-impact-preview.tsx",
      "src/components/retailer-comparison/price-history-chart.tsx",
      "src/components/retailer-comparison/retailer-offer-card.tsx",
      "src/components/retailer-comparison/retailer-comparison-table.tsx",
      "src/components/retailer-comparison/retailer-offer-selection-dialog.tsx",
      "src/components/retailer-comparison/retailer-price-comparison-panel.tsx",
    ];
    for (const rel of files) {
      const src = readFileSync(path.join(WEB_ROOT, rel), "utf8");
      assert.equal(src.includes("localStorage"), false, `Disallowed browser persistence in ${rel}`);
      assert.equal(src.includes("sessionStorage"), false, `Disallowed session persistence in ${rel}`);
      assert.equal(src.includes("NEXT_PUBLIC_"), false, `Unexpected NEXT_PUBLIC_ in ${rel}`);
      assert.equal(src.includes("dangerouslySetInnerHTML"), false, `XSS sink in ${rel}`);
      assert.equal(src.includes("window.open"), false, `Unsafe window.open in ${rel}`);
    }

    const lowestBadge = readFileSync(
      path.join(WEB_ROOT, "src/components/retailer-comparison/lowest-recorded-price-indicator.tsx"),
      "utf8",
    );
    assert.equal(lowestBadge.toLowerCase().includes("cheapest on the internet"), false);
    assert.equal(lowestBadge.includes("Lowest fresh recorded price"), true);

    const chart = readFileSync(
      path.join(WEB_ROOT, "src/components/retailer-comparison/price-history-chart.tsx"),
      "utf8",
    );
    assert.equal(chart.includes('role="img"'), true);
    assert.equal(chart.includes("<table"), true);

    const pdp = readFileSync(
      path.join(WEB_ROOT, "src/components/catalogue/product-detail-workspace.tsx"),
      "utf8",
    );
    assert.equal(pdp.includes("RetailerPriceComparisonPanel"), true);
  });
});
