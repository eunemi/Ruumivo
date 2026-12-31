import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import test from "node:test";
import { fileURLToPath } from "node:url";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const buildDir = path.join(__dirname, "../coverage/test-build");

const {
  INR_BUDGET_PRESETS,
  formatDimensionsMm,
  formatObservedPrice,
  formatPriceRange,
  getPublicAvailabilityMeta,
  isSafeHttpsExternalUrl,
  isValidPublicSlug,
} = await import(path.join(buildDir, "lib/catalogue/constants.js"));

const {
  buildCanonicalCataloguePath,
  buildCatalogueSearchParams,
  parseCatalogueQuery,
} = await import(path.join(buildDir, "lib/catalogue/query.js"));

const { isProtectedRoute } = await import(
  path.join(buildDir, "config/routes.js")
);

test("public catalogue route is anonymously browsable without login redirect", () => {
  assert.equal(isProtectedRoute("/furniture"), false);
  assert.equal(isProtectedRoute("/furniture/category/sofas"), false);
  assert.equal(isProtectedRoute("/furniture/style/minimalist"), false);
  assert.equal(isProtectedRoute("/furniture/brand/kora-atelier"), false);
  assert.equal(isProtectedRoute("/admin/products"), true);
});

test("INR budget presets are strictly non-overlapping half-open ranges", () => {
  assert.equal(INR_BUDGET_PRESETS.length, 5);
  for (let i = 0; i < INR_BUDGET_PRESETS.length - 1; i++) {
    assert.equal(
      INR_BUDGET_PRESETS[i].max_price_exclusive,
      INR_BUDGET_PRESETS[i + 1].min_price,
    );
  }
  assert.equal(INR_BUDGET_PRESETS[4].max_price_exclusive, null);
});

test("price formatting never turns unknown prices into zero and respects currency", () => {
  assert.equal(formatObservedPrice(null, "INR"), null);
  assert.equal(formatObservedPrice(undefined, "INR"), null);
  assert.equal(formatObservedPrice("not-a-price", "INR"), null);
  assert.equal(formatPriceRange(null, null, "INR"), "Price unavailable");
  assert.equal(formatObservedPrice("24999.00", "INR"), "₹24,999");
  assert.equal(formatPriceRange("5000.00", "15000.00", "INR"), "₹5,000 – ₹15,000");
  assert.equal(formatPriceRange("450.00", "450.00", "USD"), "$450");
  assert.equal(formatDimensionsMm(1500, 850, 800), "150 W × 85 D × 80 H cm");
});

test("availability labels remain honest and non-color-only for stale observations", () => {
  assert.equal(
    getPublicAvailabilityMeta("in_stock", "fresh").label,
    "In stock (observed)",
  );
  assert.equal(
    getPublicAvailabilityMeta("in_stock", "stale").label,
    "In stock (last check stale)",
  );
  assert.equal(
    getPublicAvailabilityMeta("unknown", "unknown").label,
    "Availability unknown",
  );
});

test("external retailer URL guard blocks non-HTTPS, credentials, ports, IPs, and local hosts", () => {
  assert.equal(isSafeHttpsExternalUrl("https://shop.example.com/item-1"), true);
  assert.equal(isSafeHttpsExternalUrl("http://shop.example.com/item-1"), false);
  assert.equal(isSafeHttpsExternalUrl("javascript:alert(1)"), false);
  assert.equal(isSafeHttpsExternalUrl("https://user:pass@shop.example.com/item"), false);
  assert.equal(isSafeHttpsExternalUrl("https://shop.example.com:8443/item"), false);
  assert.equal(isSafeHttpsExternalUrl("https://127.0.0.1/item"), false);
  assert.equal(isSafeHttpsExternalUrl("https://localhost/item"), false);
  assert.equal(isSafeHttpsExternalUrl("https://router.local/item"), false);
});

test("catalogue query parsing sanitizes slugs, currency mismatch, and canonical paths", () => {
  assert.equal(isValidPublicSlug("oak-sofa-1"), true);
  assert.equal(isValidPublicSlug("../admin"), false);
  assert.equal(isValidPublicSlug("Bad Slug!"), false);

  const parsedUsd = parseCatalogueQuery({
    currency: "USD",
    budget_range: "under-5000",
    room_type: "living_room",
    sort_by: "price_asc",
    page: "2",
    limit: "500",
  });
  assert.equal(parsedUsd.currency, "USD");
  assert.equal(parsedUsd.budget_range, undefined);
  assert.equal(parsedUsd.room_type, "living_room");
  assert.equal(parsedUsd.sort_by, "price_asc");
  assert.equal(parsedUsd.page, 2);
  assert.equal(parsedUsd.limit, 24);

  const qs = buildCatalogueSearchParams(parsedUsd).toString();
  assert.ok(qs.includes("currency=USD"));
  assert.ok(qs.includes("room_type=living_room"));
  assert.ok(qs.includes("page=2"));
  assert.equal(buildCanonicalCataloguePath("/furniture"), "/furniture");
});

test("public catalogue components avoid browser storage, NEXT_PUBLIC_ secrets, and next/image on signed URLs", () => {
  const dir = path.join(__dirname, "../src/components/catalogue");
  for (const file of fs.readdirSync(dir)) {
    const content = fs.readFileSync(path.join(dir, file), "utf8");
    assert.ok(!content.includes("localStorage"), `${file} must not use localStorage`);
    assert.ok(!content.includes("sessionStorage"), `${file} must not use sessionStorage`);
    assert.ok(!content.includes("NEXT_PUBLIC_"), `${file} must not reference NEXT_PUBLIC_`);
  }
  const signedImg = fs.readFileSync(path.join(dir, "catalogue-image.tsx"), "utf8");
  assert.ok(
    !signedImg.includes('from "next/image"') && !signedImg.includes("from 'next/image'"),
    "signed URL wrapper must not import next/image",
  );
  assert.ok(signedImg.includes("<img"), "signed URL wrapper must use native <img>");
});

test("SEO sitemap paginates beyond 100 products and robots excludes private/search paths", () => {
  const sitemapSrc = fs.readFileSync(path.join(__dirname, "../src/app/sitemap.ts"), "utf8");
  assert.ok(sitemapSrc.includes("MAX_SITEMAP_PAGES"));
  assert.ok(sitemapSrc.includes("total_pages"));
  assert.ok(!sitemapSrc.includes("/admin"));

  const robotsSrc = fs.readFileSync(path.join(__dirname, "../src/app/robots.ts"), "utf8");
  assert.ok(robotsSrc.includes('"/admin"'));
  assert.ok(robotsSrc.includes('"/api"'));
  assert.ok(robotsSrc.includes('"/projects"'));
  assert.ok(robotsSrc.includes('"/wishlist"'));
  assert.ok(robotsSrc.includes('"/shopping-list"'));
  assert.ok(robotsSrc.includes('"/furniture/search"'));
  assert.ok(robotsSrc.includes('parsed.protocol === "https:"'));
});
