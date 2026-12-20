import { getTrustedApiBaseUrl } from "@/lib/designer/backend-proxy";
import { buildCatalogueSearchParams, type ParsedCatalogueQuery } from "@/lib/catalogue/query";
import { buildSearchUrlParams, type ParsedSearchQuery } from "@/lib/catalogue/search";
import type {
  PublicBrandListResponse,
  PublicCatalogueCollectionsResponse,
  PublicCategoryDetailResponse,
  PublicCategoryListResponse,
  PublicProductListResponse,
  PublicProductSummaryResponse,
  PublicStyleListResponse,
  SupportedPublicCurrency,
} from "@/types/public-catalogue";
import type {
  PublicProductDetailResponse,
  PublicRelatedProductsResponse,
  PublicSearchResponse,
  PublicSearchSuggestionsResponse,
} from "@/types/public-search";

const PUBLIC_FETCH_TIMEOUT_MS = 10000;

export type PublicCatalogueResult<T> =
  | { readonly ok: true; readonly data: T }
  | {
      readonly ok: false;
      readonly status: "unconfigured" | "not_found" | "unavailable";
      readonly message: string;
    };

async function fetchPublicCatalogue<T>(
  path: string,
): Promise<PublicCatalogueResult<T>> {
  const baseUrl = getTrustedApiBaseUrl();
  if (!baseUrl) {
    return {
      ok: false,
      status: "unconfigured",
      message:
        "The live furniture catalogue backend is not configured in this environment.",
    };
  }

  const controller = new AbortController();
  const timeout = setTimeout(() => controller.abort(), PUBLIC_FETCH_TIMEOUT_MS);

  try {
    const res = await fetch(`${baseUrl}${path}`, {
      method: "GET",
      cache: "no-store",
      signal: controller.signal,
      headers: { Accept: "application/json" },
    });

    if (res.status === 404) {
      return {
        ok: false,
        status: "not_found",
        message: "The requested catalogue resource was not found.",
      };
    }

    if (!res.ok) {
      return {
        ok: false,
        status: "unavailable",
        message: "Catalogue data is temporarily unavailable. Please try again.",
      };
    }

    const data = (await res.json()) as T;
    return { ok: true, data };
  } catch {
    return {
      ok: false,
      status: "unavailable",
      message: "Unable to reach the catalogue service right now. Please retry.",
    };
  } finally {
    clearTimeout(timeout);
  }
}

export function fetchPublicCategories(): Promise<
  PublicCatalogueResult<PublicCategoryListResponse>
> {
  return fetchPublicCatalogue<PublicCategoryListResponse>(
    "/api/v1/catalogue/categories",
  );
}

export function fetchPublicCategory(
  slug: string,
): Promise<PublicCatalogueResult<PublicCategoryDetailResponse>> {
  return fetchPublicCatalogue<PublicCategoryDetailResponse>(
    `/api/v1/catalogue/categories/${encodeURIComponent(slug)}`,
  );
}

export function fetchPublicBrands(): Promise<
  PublicCatalogueResult<PublicBrandListResponse>
> {
  return fetchPublicCatalogue<PublicBrandListResponse>(
    "/api/v1/catalogue/brands",
  );
}

export function fetchPublicStyles(): Promise<
  PublicCatalogueResult<PublicStyleListResponse>
> {
  return fetchPublicCatalogue<PublicStyleListResponse>(
    "/api/v1/catalogue/styles",
  );
}

export function fetchPublicCollections(
  currency: SupportedPublicCurrency = "INR",
): Promise<PublicCatalogueResult<PublicCatalogueCollectionsResponse>> {
  const params = new URLSearchParams();
  if (currency !== "INR") {
    params.set("currency", currency);
  }
  const qs = params.toString();
  return fetchPublicCatalogue<PublicCatalogueCollectionsResponse>(
    `/api/v1/catalogue/collections${qs ? `?${qs}` : ""}`,
  );
}

export function fetchPublicProducts(
  query: ParsedCatalogueQuery,
): Promise<PublicCatalogueResult<PublicProductListResponse>> {
  const params = buildCatalogueSearchParams(query, { includeRouteFacet: true });
  if (query.currency) {
    params.set("currency", query.currency);
  }
  if (query.sort_by) {
    params.set("sort_by", query.sort_by);
  }
  params.set("page", String(query.page));
  params.set("limit", String(query.limit));
  return fetchPublicCatalogue<PublicProductListResponse>(
    `/api/v1/catalogue/products?${params.toString()}`,
  );
}

export function fetchPublicProductSummary(
  slug: string,
): Promise<PublicCatalogueResult<PublicProductSummaryResponse>> {
  return fetchPublicCatalogue<PublicProductSummaryResponse>(
    `/api/v1/catalogue/products/${encodeURIComponent(slug)}/summary`,
  );
}

export function fetchPublicProductDetail(
  slug: string,
): Promise<PublicCatalogueResult<PublicProductDetailResponse>> {
  return fetchPublicCatalogue<PublicProductDetailResponse>(
    `/api/v1/catalogue/products/${encodeURIComponent(slug)}`,
  );
}

export function fetchPublicRelatedProducts(
  slug: string,
  currency: SupportedPublicCurrency = "INR",
  limit = 4,
): Promise<PublicCatalogueResult<PublicRelatedProductsResponse>> {
  const params = new URLSearchParams({ currency, limit: String(limit) });
  return fetchPublicCatalogue<PublicRelatedProductsResponse>(
    `/api/v1/catalogue/products/${encodeURIComponent(slug)}/related?${params.toString()}`,
  );
}

export function fetchPublicSearch(
  query: ParsedSearchQuery,
): Promise<PublicCatalogueResult<PublicSearchResponse>> {
  const params = buildSearchUrlParams(query);
  return fetchPublicCatalogue<PublicSearchResponse>(
    `/api/v1/catalogue/search?${params.toString()}`,
  );
}

export function fetchPublicSuggestions(
  q: string,
): Promise<PublicCatalogueResult<PublicSearchSuggestionsResponse>> {
  const params = new URLSearchParams({ q });
  return fetchPublicCatalogue<PublicSearchSuggestionsResponse>(
    `/api/v1/catalogue/search/suggestions?${params.toString()}`,
  );
}
