import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import test from "node:test";
import { fileURLToPath } from "node:url";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const buildDir = path.join(__dirname, "../coverage/test-build");

const {
  buildSafeProductJsonLd,
  buildSearchUrlParams,
  cmToMm,
  groupOffersForVariantCurrency,
  mmToCmInput,
  parseSearchQuery,
  selectDefaultVariant,
} = await import(path.join(buildDir, "lib/catalogue/search.js"));

test("search query parsing preserves multi-facets, bounds dimensions, and serializes URLs", () => {
  assert.equal(cmToMm("180"), 1800);
  assert.equal(cmToMm("85.5"), 855);
  assert.equal(cmToMm("0"), undefined);
  assert.equal(mmToCmInput(1800), "180");
  assert.equal(mmToCmInput(855), "85.5");

  const parsed = parseSearchQuery({
    q: "Teak Sofa",
    category: ["sofas", "seating"],
    color: "olive,beige",
    max_width_mm: "1800",
    min_price: "10000",
    max_price: "30000",
    attr: "frame_material:teak",
    sort_by: "price_asc",
    page: "2",
  });
  assert.equal(parsed.q, "Teak Sofa");
  assert.deepEqual(parsed.categories, ["sofas", "seating"]);
  assert.deepEqual(parsed.colors, ["olive", "beige"]);
  assert.equal(parsed.max_width_mm, 1800);
  assert.equal(parsed.sort_by, "price_asc");
  assert.equal(parsed.page, 2);

  const qs = buildSearchUrlParams(parsed).toString();
  assert.ok(qs.includes("q=Teak+Sofa"));
  assert.ok(qs.includes("max_width_mm=1800"));
  assert.ok(qs.includes("attr=frame_material%3Ateak"));
});

test("variant selection and offer comparison strictly isolate variant and currency", () => {
  const variants = [
    { id: "v1", variant_name: "Wide", is_default: false, images: [], attributes: [], price_summaries: [], is_purchasable: false },
    { id: "v2", variant_name: "Default", is_default: true, images: [], attributes: [], price_summaries: [], is_purchasable: true },
  ];
  assert.equal(selectDefaultVariant(variants, undefined)?.id, "v2");
  assert.equal(selectDefaultVariant(variants, "v1")?.id, "v1");
  assert.equal(selectDefaultVariant(variants, "nonexistent")?.id, "v2");

  const offers = [
    { offer: { id: "o1", variant_id: "v1", currency: "INR", current_price: "10000" }, is_lowest_observed_for_variant_currency: false },
    { offer: { id: "o2", variant_id: "v2", currency: "INR", current_price: "15000" }, is_lowest_observed_for_variant_currency: false },
    { offer: { id: "o3", variant_id: "v2", currency: "USD", current_price: "200" }, is_lowest_observed_for_variant_currency: false },
  ];
  const grouped = groupOffersForVariantCurrency(offers, "v2");
  assert.equal(grouped.length, 2);
  assert.equal(grouped[0].currency, "INR");
  assert.equal(grouped[0].items.length, 1);
  assert.equal(grouped[1].currency, "USD");
});

test("Product JSON-LD omits fabricated ratings, stale offers, and signed image URLs", () => {
  const product = {
    id: "p1",
    slug: "teak-sofa",
    name: "Teak Sofa",
    short_description: "Solid teak sofa.",
    category: { id: "c1", slug: "sofas", name: "Sofas" },
    breadcrumbs: [{ id: "c1", slug: "sofas", name: "Sofas" }],
    brand: { id: "b1", slug: "kora", name: "Kora" },
    gallery: [{ alt_text: "Signed", full_url: "https://storage.example/signed?token=secret", expires_in: 300 }],
    variants: [],
    specification_groups: [],
    price_summaries: [],
    offers: [
      {
        offer: {
          id: "o-stale",
          variant_id: "v1",
          variant_name: "Default",
          retailer: { id: "r1", slug: "a", name: "Store A" },
          product_url: "https://shop.example.com/stale",
          currency: "INR",
          current_price: "12000.00",
          availability_status: "in_stock",
          price_freshness: "stale",
          availability_freshness: "stale",
        },
        is_lowest_observed_for_variant_currency: false,
      },
      {
        offer: {
          id: "o-fresh",
          variant_id: "v1",
          variant_name: "Default",
          retailer: { id: "r2", slug: "b", name: "Store B" },
          product_url: "https://shop.example.com/fresh",
          currency: "INR",
          current_price: "14000.00",
          availability_status: "in_stock",
          price_freshness: "fresh",
          availability_freshness: "fresh",
        },
        is_lowest_observed_for_variant_currency: false,
      },
    ],
    styles: [],
    room_types: [],
    updated_at: "2026-12-20T00:00:00Z",
    external_checkout_disclosure: "External retailer.",
  };
  const nodes = buildSafeProductJsonLd(product, "https://ruumivo.example");
  const json = JSON.stringify(nodes);
  assert.ok(!json.includes("aggregateRating"));
  assert.ok(!json.includes("review"));
  assert.ok(!json.includes("token=secret"));
  assert.ok(!json.includes("stale"));
  assert.ok(json.includes("https://shop.example.com/fresh"));
});

test("search/PDP components avoid browser history persistence, localStorage, and NEXT_PUBLIC_ secrets", () => {
  for (const name of [
    "furniture-search-bar.tsx",
    "product-image-gallery.tsx",
    "product-detail-workspace.tsx",
    "search-filters-panel.tsx",
    "search-results-view.tsx",
  ]) {
    const content = fs.readFileSync(
      path.join(__dirname, "../src/components/catalogue", name),
      "utf8",
    );
    assert.ok(!content.includes("localStorage"), `${name} must not use localStorage`);
    assert.ok(!content.includes("sessionStorage"), `${name} must not use sessionStorage`);
    assert.ok(!content.includes("NEXT_PUBLIC_"), `${name} must not use NEXT_PUBLIC_`);
  }
});
