import type { AvailabilityStatus } from "@/types/attributes-offers";
import type {
  PublicAttributeSummary,
  PublicBrandRef,
  PublicCatalogueSort,
  PublicCategoryRef,
  PublicCurrencyPriceSummary,
  PublicMediaAsset,
  PublicProductCard,
  PublicRetailerOfferSummary,
  PublicRoomType,
  PublicStyleRef,
  SupportedPublicCurrency,
} from "@/types/public-catalogue";

export type SuggestionKind = "product" | "category" | "brand" | "style";

export interface PublicProductVariantDetail {
  readonly id: string;
  readonly sku?: string | null;
  readonly variant_name: string;
  readonly is_default: boolean;
  readonly color_name?: string | null;
  readonly color_hex?: string | null;
  readonly width_mm?: number | null;
  readonly depth_mm?: number | null;
  readonly height_mm?: number | null;
  readonly weight_grams?: number | null;
  readonly images: ReadonlyArray<PublicMediaAsset>;
  readonly image_fallback_notice?: string | null;
  readonly attributes: ReadonlyArray<PublicAttributeSummary>;
  readonly price_summaries: ReadonlyArray<PublicCurrencyPriceSummary>;
  readonly is_purchasable: boolean;
}

export interface PublicOfferComparisonItem {
  readonly offer: PublicRetailerOfferSummary;
  readonly is_lowest_observed_for_variant_currency: boolean;
  readonly comparison_scope_note?: string | null;
}

export interface PublicSpecificationGroup {
  readonly group_key: string;
  readonly label: string;
  readonly items: ReadonlyArray<PublicAttributeSummary>;
}

export interface PublicProductDetailResponse {
  readonly id: string;
  readonly slug: string;
  readonly name: string;
  readonly short_description?: string | null;
  readonly description?: string | null;
  readonly manufacturer_model_number?: string | null;
  readonly category: PublicCategoryRef;
  readonly breadcrumbs: ReadonlyArray<PublicCategoryRef>;
  readonly brand?: PublicBrandRef | null;
  readonly default_variant_id?: string | null;
  readonly gallery: ReadonlyArray<PublicMediaAsset>;
  readonly variants: ReadonlyArray<PublicProductVariantDetail>;
  readonly specification_groups: ReadonlyArray<PublicSpecificationGroup>;
  readonly price_summaries: ReadonlyArray<PublicCurrencyPriceSummary>;
  readonly offers: ReadonlyArray<PublicOfferComparisonItem>;
  readonly styles: ReadonlyArray<PublicStyleRef>;
  readonly room_types: ReadonlyArray<PublicRoomType>;
  readonly updated_at: string;
  readonly external_checkout_disclosure: string;
}

export interface PublicRelatedProductsResponse {
  readonly product_id: string;
  readonly slug: string;
  readonly label: string;
  readonly selection_basis: string;
  readonly items: ReadonlyArray<PublicProductCard>;
}

export interface PublicSearchSuggestionItem {
  readonly kind: SuggestionKind;
  readonly label: string;
  readonly slug: string;
  readonly href: string;
  readonly subtitle?: string | null;
}

export interface PublicSearchSuggestionsResponse {
  readonly query: string;
  readonly items: ReadonlyArray<PublicSearchSuggestionItem>;
  readonly note: string;
}

export interface PublicFacetOption {
  readonly value: string;
  readonly label: string;
  readonly count: number;
  readonly selected: boolean;
}

export interface PublicDynamicAttributeFacet {
  readonly code: string;
  readonly name: string;
  readonly data_type: "text" | "integer" | "decimal" | "boolean" | "enum" | "multi_enum";
  readonly scope: "product" | "variant" | "both";
  readonly unit?: string | null;
  readonly source_category_id?: string | null;
  readonly is_inherited: boolean;
  readonly options: ReadonlyArray<PublicFacetOption>;
  readonly min_value?: string | null;
  readonly max_value?: string | null;
}

export interface PublicSearchFacetsResponse {
  readonly categories: ReadonlyArray<PublicFacetOption>;
  readonly brands: ReadonlyArray<PublicFacetOption>;
  readonly styles: ReadonlyArray<PublicFacetOption>;
  readonly room_types: ReadonlyArray<PublicFacetOption>;
  readonly retailers: ReadonlyArray<PublicFacetOption>;
  readonly availabilities: ReadonlyArray<PublicFacetOption>;
  readonly colors: ReadonlyArray<PublicFacetOption>;
  readonly attributes: ReadonlyArray<PublicDynamicAttributeFacet>;
  readonly price_min?: string | null;
  readonly price_max?: string | null;
  readonly width_mm_min?: number | null;
  readonly width_mm_max?: number | null;
  readonly depth_mm_min?: number | null;
  readonly depth_mm_max?: number | null;
  readonly height_mm_min?: number | null;
  readonly height_mm_max?: number | null;
}

export interface PublicSearchProductItem {
  readonly product: PublicProductCard;
  readonly matched_variant_id?: string | null;
  readonly matched_variant_name?: string | null;
}

export interface PublicSearchResponse {
  readonly items: ReadonlyArray<PublicSearchProductItem>;
  readonly query?: string | null;
  readonly applied_filters: {
    readonly q?: string | null;
    readonly categories: ReadonlyArray<string>;
    readonly brands: ReadonlyArray<string>;
    readonly styles: ReadonlyArray<string>;
    readonly room_types: ReadonlyArray<PublicRoomType>;
    readonly retailers: ReadonlyArray<string>;
    readonly availabilities: ReadonlyArray<AvailabilityStatus>;
    readonly colors: ReadonlyArray<string>;
    readonly currency: SupportedPublicCurrency;
    readonly min_price?: string | null;
    readonly max_price?: string | null;
    readonly min_width_mm?: number | null;
    readonly max_width_mm?: number | null;
    readonly min_depth_mm?: number | null;
    readonly max_depth_mm?: number | null;
    readonly min_height_mm?: number | null;
    readonly max_height_mm?: number | null;
    readonly attrs: Readonly<Record<string, ReadonlyArray<string>>>;
    readonly min_attrs: Readonly<Record<string, string>>;
    readonly max_attrs: Readonly<Record<string, string>>;
  };
  readonly facets: PublicSearchFacetsResponse;
  readonly pagination: {
    readonly total: number;
    readonly page: number;
    readonly limit: number;
    readonly total_pages: number;
  };
  readonly sort_by: PublicCatalogueSort;
  readonly search_mode: "native_fts_and_prefix" | "browse";
}
