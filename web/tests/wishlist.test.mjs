import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import path from "node:path";
import { describe, it } from "node:test";

const WEB_ROOT = path.resolve(import.meta.dirname, "..");

describe("PART 14.9 Furniture Wishlist & Favorites guardrails", () => {
  it("protects /wishlist and /api/wishlists with auth, UUID, and CSRF checks", () => {
    const routesSrc = readFileSync(path.join(WEB_ROOT, "src/config/routes.ts"), "utf8");
    assert.equal(routesSrc.includes('"/wishlist"'), true);
    assert.equal(routesSrc.includes('"/api/wishlists"'), true);
    assert.equal(routesSrc.includes("WISHLIST_DETAIL_PATH_PATTERN"), true);

    const mutatingProxies = [
      "src/app/api/wishlists/route.ts",
      "src/app/api/wishlists/membership/route.ts",
      "src/app/api/wishlists/[wishlistId]/route.ts",
      "src/app/api/wishlists/[wishlistId]/items/route.ts",
      "src/app/api/wishlists/[wishlistId]/items/[itemId]/route.ts",
      "src/app/api/wishlists/[wishlistId]/items/[itemId]/move/route.ts",
      "src/app/api/wishlists/[wishlistId]/items/[itemId]/copy/route.ts",
      "src/app/api/wishlists/[wishlistId]/items/[itemId]/budget-preview/route.ts",
      "src/app/api/wishlists/[wishlistId]/items/[itemId]/add-to-budget/route.ts",
    ];
    for (const rel of mutatingProxies) {
      const src = readFileSync(path.join(WEB_ROOT, rel), "utf8");
      assert.equal(src.includes("mutating: true"), true, `Missing CSRF guard in ${rel}`);
      assert.equal(src.includes("NEXT_PUBLIC_"), false);
    }
  });

  it("keeps wishlist modules free of browser storage, NEXT_PUBLIC_, and unsafe HTML", () => {
    const files = [
      "src/types/wishlist.ts",
      "src/components/wishlist/use-wishlist-membership.ts",
      "src/components/wishlist/wishlist-button.tsx",
      "src/components/wishlist/wishlist-price-change-indicator.tsx",
      "src/components/wishlist/wishlist-empty-state.tsx",
      "src/components/wishlist/wishlist-collection-card.tsx",
      "src/components/wishlist/wishlist-collection-selector.tsx",
      "src/components/wishlist/create-wishlist-dialog.tsx",
      "src/components/wishlist/wishlist-filters.tsx",
      "src/components/wishlist/wishlist-item-actions.tsx",
      "src/components/wishlist/wishlist-product-card.tsx",
      "src/components/wishlist/add-wishlist-item-to-budget-dialog.tsx",
      "src/components/wishlist/wishlist-workspace.tsx",
    ];
    for (const rel of files) {
      const src = readFileSync(path.join(WEB_ROOT, rel), "utf8");
      assert.equal(src.includes("localStorage"), false, `localStorage in ${rel}`);
      assert.equal(src.includes("sessionStorage"), false, `sessionStorage in ${rel}`);
      assert.equal(src.includes("NEXT_PUBLIC_"), false, `NEXT_PUBLIC_ in ${rel}`);
      assert.equal(src.includes("dangerouslySetInnerHTML"), false, `dangerouslySetInnerHTML in ${rel}`);
    }

    const btnSrc = readFileSync(path.join(WEB_ROOT, "src/components/wishlist/wishlist-button.tsx"), "utf8");
    assert.equal(btnSrc.includes("aria-pressed"), true);
    assert.equal(btnSrc.includes("Sign in to save"), true);
  });
});
