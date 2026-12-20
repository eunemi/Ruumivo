import {
  INR_BUDGET_PRESETS,
  PUBLIC_SORT_OPTIONS,
  ROOM_TYPE_LABELS,
  SUPPORTED_PUBLIC_CURRENCIES,
  isValidPublicSlug,
} from "./constants";
import type {
  PublicBudgetRangeKey,
  PublicCatalogueSort,
  PublicRoomType,
  SupportedPublicCurrency,
} from "@/types/public-catalogue";

export interface ParsedCatalogueQuery {
  readonly category?: string;
  readonly brand?: string;
  readonly style?: string;
  readonly room_type?: PublicRoomType;
  readonly currency: SupportedPublicCurrency;
  readonly budget_range?: PublicBudgetRangeKey;
  readonly sort_by: PublicCatalogueSort;
  readonly page: number;
  readonly limit: number;
}

function readSingle(
  raw: Record<string, string | string[] | undefined>,
  key: string,
): string | undefined {
  const val = raw[key];
  if (typeof val === "string") {
    const trimmed = val.trim();
    return trimmed.length > 0 ? trimmed : undefined;
  }
  if (Array.isArray(val) && typeof val[0] === "string") {
    const trimmed = val[0].trim();
    return trimmed.length > 0 ? trimmed : undefined;
  }
  return undefined;
}

export function parseCatalogueQuery(
  raw: Record<string, string | string[] | undefined>,
  overrides?: Partial<Pick<ParsedCatalogueQuery, "category" | "brand" | "style">>,
): ParsedCatalogueQuery {
  const currencyRaw = readSingle(raw, "currency")?.toUpperCase();
  const currency: SupportedPublicCurrency =
    currencyRaw &&
    SUPPORTED_PUBLIC_CURRENCIES.includes(currencyRaw as SupportedPublicCurrency)
      ? (currencyRaw as SupportedPublicCurrency)
      : "INR";

  const catRaw = overrides?.category ?? readSingle(raw, "category");
  const brandRaw = overrides?.brand ?? readSingle(raw, "brand");
  const styleRaw = overrides?.style ?? readSingle(raw, "style");

  const roomRaw = readSingle(raw, "room_type");
  const room_type =
    roomRaw && Object.prototype.hasOwnProperty.call(ROOM_TYPE_LABELS, roomRaw)
      ? (roomRaw as PublicRoomType)
      : undefined;

  const budgetRaw = readSingle(raw, "budget_range");
  const budget_range =
    currency === "INR" &&
    budgetRaw &&
    INR_BUDGET_PRESETS.some((entry) => entry.key === budgetRaw)
      ? (budgetRaw as PublicBudgetRangeKey)
      : undefined;

  const sortRaw = readSingle(raw, "sort_by");
  const sort_by: PublicCatalogueSort =
    sortRaw && PUBLIC_SORT_OPTIONS.some((entry) => entry.value === sortRaw)
      ? (sortRaw as PublicCatalogueSort)
      : "newest";

  const pageNum = Number(readSingle(raw, "page") ?? "1");
  const page = Number.isInteger(pageNum) && pageNum >= 1 ? pageNum : 1;

  const limitNum = Number(readSingle(raw, "limit") ?? "24");
  const limit =
    Number.isInteger(limitNum) && limitNum >= 1 && limitNum <= 100
      ? limitNum
      : 24;

  return {
    category: catRaw && isValidPublicSlug(catRaw) ? catRaw : undefined,
    brand: brandRaw && isValidPublicSlug(brandRaw) ? brandRaw : undefined,
    style: styleRaw && isValidPublicSlug(styleRaw) ? styleRaw : undefined,
    room_type,
    currency,
    budget_range,
    sort_by,
    page,
    limit,
  };
}

export function buildCatalogueSearchParams(
  query: Partial<ParsedCatalogueQuery>,
  opts?: { readonly includeRouteFacet?: boolean },
): URLSearchParams {
  const params = new URLSearchParams();
  if (opts?.includeRouteFacet !== false) {
    if (query.category) params.set("category", query.category);
    if (query.brand) params.set("brand", query.brand);
    if (query.style) params.set("style", query.style);
  }
  if (query.room_type) params.set("room_type", query.room_type);
  if (query.currency && query.currency !== "INR") {
    params.set("currency", query.currency);
  }
  if (query.budget_range && (query.currency ?? "INR") === "INR") {
    params.set("budget_range", query.budget_range);
  }
  if (query.sort_by && query.sort_by !== "newest") {
    params.set("sort_by", query.sort_by);
  }
  if (query.page && query.page > 1) {
    params.set("page", String(query.page));
  }
  if (query.limit && query.limit !== 24) {
    params.set("limit", String(query.limit));
  }
  return params;
}

export function buildCanonicalCataloguePath(basePath: string): string {
  // Filtered and paginated listing variants canonicalize to the clean base route.
  return basePath.startsWith("/") ? basePath : `/${basePath}`;
}
