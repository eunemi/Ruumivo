import type { AvailabilityStatus } from "@/types/attributes-offers";
import type {
  PublicCatalogueSort,
  PublicRoomType,
  SupportedPublicCurrency,
} from "@/types/public-catalogue";
import type {
  PublicOfferComparisonItem,
  PublicProductDetailResponse,
  PublicProductVariantDetail,
} from "@/types/public-search";
import { ROOM_TYPE_LABELS, SUPPORTED_PUBLIC_CURRENCIES } from "./constants";

export const SEARCH_SORT_OPTIONS: ReadonlyArray<{
  readonly value: PublicCatalogueSort;
  readonly label: string;
}> = [
  { value: "relevance", label: "Relevance" },
  { value: "newest", label: "Newest Arrivals" },
  { value: "price_asc", label: "Price: Low to High" },
  { value: "price_desc", label: "Price: High to Low" },
  { value: "name_asc", label: "Name: A to Z" },
  { value: "name_desc", label: "Name: Z to A" },
];

const VALID_AVAIL: ReadonlyArray<AvailabilityStatus> = [
  "in_stock",
  "preorder",
  "out_of_stock",
  "unknown",
];

export interface ParsedSearchQuery {
  readonly q?: string;
  readonly categories: ReadonlyArray<string>;
  readonly brands: ReadonlyArray<string>;
  readonly styles: ReadonlyArray<string>;
  readonly room_types: ReadonlyArray<PublicRoomType>;
  readonly retailers: ReadonlyArray<string>;
  readonly availabilities: ReadonlyArray<AvailabilityStatus>;
  readonly colors: ReadonlyArray<string>;
  readonly currency: SupportedPublicCurrency;
  readonly min_price?: string;
  readonly max_price?: string;
  readonly min_width_mm?: number;
  readonly max_width_mm?: number;
  readonly min_depth_mm?: number;
  readonly max_depth_mm?: number;
  readonly min_height_mm?: number;
  readonly max_height_mm?: number;
  readonly attrs: ReadonlyArray<string>;
  readonly min_attrs: ReadonlyArray<string>;
  readonly max_attrs: ReadonlyArray<string>;
  readonly sort_by?: PublicCatalogueSort;
  readonly page: number;
  readonly limit: number;
}

function readAll(
  raw: Record<string, string | string[] | undefined>,
  key: string,
): string[] {
  const val = raw[key];
  const arr = typeof val === "string" ? [val] : Array.isArray(val) ? val : [];
  const out: string[] = [];
  for (const item of arr) {
    for (const part of item.split(",")) {
      const cleaned = part.trim();
      if (cleaned && !out.includes(cleaned)) out.push(cleaned);
    }
  }
  return out.slice(0, 12);
}

function readOne(
  raw: Record<string, string | string[] | undefined>,
  key: string,
): string | undefined {
  const val = raw[key];
  const s = typeof val === "string" ? val : Array.isArray(val) ? val[0] : undefined;
  const trimmed = s?.trim();
  return trimmed && trimmed.length > 0 ? trimmed : undefined;
}

function readPosInt(
  raw: Record<string, string | string[] | undefined>,
  key: string,
  max = 50000,
): number | undefined {
  const val = readOne(raw, key);
  if (!val || !/^\d+$/.test(val)) return undefined;
  const num = Number(val);
  return Number.isInteger(num) && num >= 1 && num <= max ? num : undefined;
}

function readDecimal(
  raw: Record<string, string | string[] | undefined>,
  key: string,
): string | undefined {
  const val = readOne(raw, key);
  if (!val || !/^\d{1,12}(\.\d{1,2})?$/.test(val)) return undefined;
  return val;
}

export function cmToMm(rawCm: string): number | undefined {
  const trimmed = rawCm.trim();
  if (!trimmed || !/^\d{1,4}(\.\d{1,2})?$/.test(trimmed)) return undefined;
  const mm = Math.round(Number(trimmed) * 10);
  return mm >= 1 && mm <= 50000 ? mm : undefined;
}

export function mmToCmInput(mm: number | undefined): string {
  if (!mm || mm <= 0) return "";
  return mm % 10 === 0 ? String(mm / 10) : (mm / 10).toFixed(1);
}

export function parseSearchQuery(
  raw: Record<string, string | string[] | undefined>,
): ParsedSearchQuery {
  const qRaw = readOne(raw, "q");
  const q = qRaw ? qRaw.slice(0, 120) : undefined;
  const currRaw = readOne(raw, "currency")?.toUpperCase();
  const currency: SupportedPublicCurrency =
    currRaw && SUPPORTED_PUBLIC_CURRENCIES.includes(currRaw as SupportedPublicCurrency)
      ? (currRaw as SupportedPublicCurrency)
      : "INR";
  const sortRaw = readOne(raw, "sort_by");
  const sort_by =
    sortRaw && SEARCH_SORT_OPTIONS.some((o) => o.value === sortRaw)
      ? (sortRaw as PublicCatalogueSort)
      : undefined;
  const page = readPosInt(raw, "page", 10000) ?? 1;
  const limit = readPosInt(raw, "limit", 100) ?? 24;

  const rawAttrs = Array.isArray(raw.attr) ? raw.attr : typeof raw.attr === "string" ? [raw.attr] : [];
  const rawMinAttrs = Array.isArray(raw.min_attr) ? raw.min_attr : typeof raw.min_attr === "string" ? [raw.min_attr] : [];
  const rawMaxAttrs = Array.isArray(raw.max_attr) ? raw.max_attr : typeof raw.max_attr === "string" ? [raw.max_attr] : [];

  return {
    q,
    categories: readAll(raw, "category"),
    brands: readAll(raw, "brand"),
    styles: readAll(raw, "style"),
    room_types: readAll(raw, "room_type").filter((r): r is PublicRoomType =>
      Object.prototype.hasOwnProperty.call(ROOM_TYPE_LABELS, r),
    ),
    retailers: readAll(raw, "retailer"),
    availabilities: readAll(raw, "availability").filter((a): a is AvailabilityStatus =>
      VALID_AVAIL.includes(a as AvailabilityStatus),
    ),
    colors: readAll(raw, "color"),
    currency,
    min_price: readDecimal(raw, "min_price"),
    max_price: readDecimal(raw, "max_price"),
    min_width_mm: readPosInt(raw, "min_width_mm"),
    max_width_mm: readPosInt(raw, "max_width_mm"),
    min_depth_mm: readPosInt(raw, "min_depth_mm"),
    max_depth_mm: readPosInt(raw, "max_depth_mm"),
    min_height_mm: readPosInt(raw, "min_height_mm"),
    max_height_mm: readPosInt(raw, "max_height_mm"),
    attrs: rawAttrs.filter((s) => s.includes(":")).slice(0, 10),
    min_attrs: rawMinAttrs.filter((s) => s.includes(":")).slice(0, 10),
    max_attrs: rawMaxAttrs.filter((s) => s.includes(":")).slice(0, 10),
    sort_by,
    page,
    limit,
  };
}

export function buildSearchUrlParams(query: ParsedSearchQuery): URLSearchParams {
  const params = new URLSearchParams();
  if (query.q) params.set("q", query.q);
  for (const v of query.categories) params.append("category", v);
  for (const v of query.brands) params.append("brand", v);
  for (const v of query.styles) params.append("style", v);
  for (const v of query.room_types) params.append("room_type", v);
  for (const v of query.retailers) params.append("retailer", v);
  for (const v of query.availabilities) params.append("availability", v);
  for (const v of query.colors) params.append("color", v);
  if (query.currency !== "INR") params.set("currency", query.currency);
  if (query.min_price) params.set("min_price", query.min_price);
  if (query.max_price) params.set("max_price", query.max_price);
  if (query.min_width_mm) params.set("min_width_mm", String(query.min_width_mm));
  if (query.max_width_mm) params.set("max_width_mm", String(query.max_width_mm));
  if (query.min_depth_mm) params.set("min_depth_mm", String(query.min_depth_mm));
  if (query.max_depth_mm) params.set("max_depth_mm", String(query.max_depth_mm));
  if (query.min_height_mm) params.set("min_height_mm", String(query.min_height_mm));
  if (query.max_height_mm) params.set("max_height_mm", String(query.max_height_mm));
  for (const a of query.attrs) params.append("attr", a);
  for (const a of query.min_attrs) params.append("min_attr", a);
  for (const a of query.max_attrs) params.append("max_attr", a);
  if (query.sort_by) params.set("sort_by", query.sort_by);
  if (query.page > 1) params.set("page", String(query.page));
  if (query.limit !== 24) params.set("limit", String(query.limit));
  return params;
}

export function selectDefaultVariant(
  variants: ReadonlyArray<PublicProductVariantDetail>,
  requestedId?: string | null,
  defaultVariantId?: string | null,
): PublicProductVariantDetail | null {
  if (variants.length === 0) return null;
  if (requestedId) {
    const matched = variants.find((v) => v.id === requestedId);
    if (matched) return matched;
  }
  if (defaultVariantId) {
    const def = variants.find((v) => v.id === defaultVariantId);
    if (def) return def;
  }
  return variants.find((v) => v.is_default) ?? variants[0] ?? null;
}

export function groupOffersForVariantCurrency(
  offers: ReadonlyArray<PublicOfferComparisonItem>,
  variantId: string | null,
): ReadonlyArray<{
  readonly currency: SupportedPublicCurrency;
  readonly items: ReadonlyArray<PublicOfferComparisonItem>;
}> {
  if (!variantId) return [];
  const map = new Map<SupportedPublicCurrency, PublicOfferComparisonItem[]>();
  for (const entry of offers) {
    if (entry.offer.variant_id !== variantId) continue;
    const list = map.get(entry.offer.currency) ?? [];
    list.push(entry);
    map.set(entry.offer.currency, list);
  }
  return Array.from(map.entries())
    .sort(([a], [b]) => a.localeCompare(b))
    .map(([currency, items]) => ({ currency, items }));
}

/**
 * Builds truthful Schema.org Product + Breadcrumb JSON-LD without:
 *   - fabricated reviews/AggregateRating
 *   - expired/short-lived signed Storage image URLs
 *   - stale or ineligible retailer offers
 */
export function buildSafeProductJsonLd(
  product: PublicProductDetailResponse,
  siteOrigin: string,
): ReadonlyArray<Record<string, unknown>> {
  const breadcrumbItems = [
    { "@type": "ListItem", position: 1, name: "Furniture", item: `${siteOrigin}/furniture` },
    ...product.breadcrumbs.map((b, idx) => ({
      "@type": "ListItem",
      position: idx + 2,
      name: b.name,
      item: `${siteOrigin}/furniture/category/${encodeURIComponent(b.slug)}`,
    })),
    {
      "@type": "ListItem",
      position: product.breadcrumbs.length + 2,
      name: product.name,
      item: `${siteOrigin}/furniture/product/${encodeURIComponent(product.slug)}`,
    },
  ];

  const freshOffers = product.offers
    .filter(
      (entry) =>
        entry.offer.price_freshness === "fresh" &&
        entry.offer.current_price !== null &&
        entry.offer.current_price !== undefined,
    )
    .map((entry) => ({
      "@type": "Offer",
      url: entry.offer.product_url,
      priceCurrency: entry.offer.currency,
      price: entry.offer.current_price,
      availability:
        entry.offer.availability_freshness === "fresh" &&
        entry.offer.availability_status === "in_stock"
          ? "https://schema.org/InStock"
          : entry.offer.availability_freshness === "fresh" &&
              entry.offer.availability_status === "preorder"
            ? "https://schema.org/PreOrder"
            : entry.offer.availability_status === "out_of_stock"
              ? "https://schema.org/OutOfStock"
              : undefined,
      seller: {
        "@type": "Organization",
        name: entry.offer.retailer.name,
      },
    }));

  const productNode: Record<string, unknown> = {
    "@context": "https://schema.org",
    "@type": "Product",
    name: product.name,
    description: product.short_description ?? product.description ?? undefined,
    category: product.category.name,
    url: `${siteOrigin}/furniture/product/${encodeURIComponent(product.slug)}`,
  };
  if (product.brand) {
    productNode.brand = { "@type": "Brand", name: product.brand.name };
  }
  if (freshOffers.length > 0) {
    productNode.offers = freshOffers;
  }

  return [
    {
      "@context": "https://schema.org",
      "@type": "BreadcrumbList",
      itemListElement: breadcrumbItems,
    },
    productNode,
  ];
}
