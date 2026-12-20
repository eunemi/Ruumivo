import type {
  AvailabilityStatus,
  FreshnessState,
  ReferencePriceType,
} from "@/types/attributes-offers";

export type SupportedPublicCurrency = "INR" | "USD" | "EUR" | "GBP";

export type PublicCatalogueSort =
  | "relevance"
  | "newest"
  | "price_asc"
  | "price_desc"
  | "name_asc"
  | "name_desc";

export type PublicBudgetRangeKey =
  | "under-5000"
  | "5000-15000"
  | "15000-30000"
  | "30000-50000"
  | "50000-plus";

export type PublicRoomType =
  | "living_room"
  | "bedroom"
  | "kitchen"
  | "dining_room"
  | "home_office"
  | "bathroom"
  | "balcony"
  | "other";

export interface PublicMediaAsset {
  readonly id?: string | null;
  readonly alt_text: string;
  readonly width?: number | null;
  readonly height?: number | null;
  readonly thumbnail_url?: string | null;
  readonly card_url?: string | null;
  readonly detail_url?: string | null;
  readonly full_url: string;
  readonly expires_in: number;
}

export interface PublicCategoryRef {
  readonly id: string;
  readonly slug: string;
  readonly name: string;
}

export interface PublicCategorySummary {
  readonly id: string;
  readonly slug: string;
  readonly name: string;
  readonly description?: string | null;
  readonly parent_id?: string | null;
  readonly depth: number;
  readonly sort_order: number;
  readonly eligible_product_count: number;
  readonly image?: PublicMediaAsset | null;
  readonly children: ReadonlyArray<PublicCategorySummary>;
}

export interface PublicCategoryListResponse {
  readonly items: ReadonlyArray<PublicCategorySummary>;
}

export interface PublicCategoryDetailResponse {
  readonly category: PublicCategorySummary;
  readonly breadcrumbs: ReadonlyArray<PublicCategoryRef>;
  readonly children: ReadonlyArray<PublicCategorySummary>;
}

export interface PublicBrandRef {
  readonly id: string;
  readonly slug: string;
  readonly name: string;
  readonly country_code?: string | null;
}

export interface PublicBrandSummary {
  readonly id: string;
  readonly slug: string;
  readonly name: string;
  readonly description?: string | null;
  readonly country_code?: string | null;
  readonly logo_url?: string | null;
  readonly logo_alt_text?: string | null;
  readonly logo_width?: number | null;
  readonly logo_height?: number | null;
  readonly logo_expires_in?: number | null;
  readonly eligible_product_count: number;
}

export interface PublicBrandListResponse {
  readonly items: ReadonlyArray<PublicBrandSummary>;
}

export interface PublicStyleRef {
  readonly id: string;
  readonly slug: string;
  readonly name: string;
}

export interface PublicStyleSummary {
  readonly id: string;
  readonly slug: string;
  readonly name: string;
  readonly description: string;
  readonly category: string;
  readonly sort_order: number;
  readonly eligible_product_count: number;
}

export interface PublicStyleListResponse {
  readonly items: ReadonlyArray<PublicStyleSummary>;
}

export interface PublicRoomTypeSummary {
  readonly room_type: PublicRoomType;
  readonly label: string;
  readonly eligible_product_count: number;
}

export interface PublicVariantSummary {
  readonly id: string;
  readonly variant_name: string;
  readonly is_default: boolean;
  readonly color_name?: string | null;
  readonly color_hex?: string | null;
  readonly width_mm?: number | null;
  readonly depth_mm?: number | null;
  readonly height_mm?: number | null;
  readonly weight_grams?: number | null;
}

export interface PublicAttributeSummary {
  readonly code: string;
  readonly name: string;
  readonly unit?: string | null;
  readonly display_value: string;
}

export interface PublicRetailerSummary {
  readonly id: string;
  readonly slug: string;
  readonly name: string;
  readonly country_code?: string | null;
  readonly logo_url?: string | null;
  readonly logo_alt_text?: string | null;
}

export interface PublicCurrencyPriceSummary {
  readonly currency: SupportedPublicCurrency;
  readonly minimum_eligible_price?: string | null;
  readonly maximum_eligible_price?: string | null;
  readonly eligible_offer_count: number;
  readonly eligible_retailer_count: number;
  readonly availability_summary: Readonly<Record<string, number>>;
  readonly price_freshness: FreshnessState;
  readonly last_observed_at?: string | null;
  readonly is_purchasable: boolean;
  readonly price_kind: "observed_retailer_price";
}

export interface PublicAvailabilitySummary {
  readonly status: AvailabilityStatus;
  readonly freshness: FreshnessState;
  readonly eligible_offer_count: number;
  readonly eligible_retailer_count: number;
  readonly last_observed_at?: string | null;
}

export interface PublicRetailerOfferSummary {
  readonly id: string;
  readonly variant_id: string;
  readonly variant_name: string;
  readonly retailer: PublicRetailerSummary;
  readonly product_url: string;
  readonly currency: SupportedPublicCurrency;
  readonly current_price?: string | null;
  readonly reference_price?: string | null;
  readonly reference_price_type?: ReferencePriceType | null;
  readonly discount_amount?: string | null;
  readonly discount_percentage?: string | null;
  readonly availability_status: AvailabilityStatus;
  readonly price_observed_at?: string | null;
  readonly availability_observed_at?: string | null;
  readonly price_freshness: FreshnessState;
  readonly availability_freshness: FreshnessState;
  readonly tax_included?: boolean | null;
  readonly delivery_included?: boolean | null;
  readonly installation_included?: boolean | null;
}

export interface PublicProductCard {
  readonly id: string;
  readonly slug: string;
  readonly name: string;
  readonly short_description?: string | null;
  readonly category: PublicCategoryRef;
  readonly brand?: PublicBrandRef | null;
  readonly primary_image?: PublicMediaAsset | null;
  readonly price_summary?: PublicCurrencyPriceSummary | null;
  readonly availability_summary: PublicAvailabilitySummary;
  readonly eligible_variant_count: number;
  readonly default_variant?: PublicVariantSummary | null;
  readonly primary_offer?: PublicRetailerOfferSummary | null;
  readonly styles: ReadonlyArray<PublicStyleRef>;
  readonly room_types: ReadonlyArray<PublicRoomType>;
  readonly updated_at: string;
}

export interface PublicAppliedFilters {
  readonly category?: string | null;
  readonly brand?: string | null;
  readonly style?: string | null;
  readonly room_type?: PublicRoomType | null;
  readonly currency: SupportedPublicCurrency;
  readonly budget_range?: PublicBudgetRangeKey | null;
  readonly min_price?: string | null;
  readonly max_price?: string | null;
  readonly max_price_exclusive: boolean;
}

export interface PublicProductListResponse {
  readonly items: ReadonlyArray<PublicProductCard>;
  readonly total: number;
  readonly page: number;
  readonly limit: number;
  readonly total_pages: number;
  readonly currency: SupportedPublicCurrency;
  readonly sort_by: PublicCatalogueSort;
  readonly applied_filters: PublicAppliedFilters;
  readonly available_room_types: ReadonlyArray<PublicRoomTypeSummary>;
}

export interface PublicProductSummaryResponse {
  readonly id: string;
  readonly slug: string;
  readonly name: string;
  readonly short_description?: string | null;
  readonly description?: string | null;
  readonly category: PublicCategoryRef;
  readonly brand?: PublicBrandRef | null;
  readonly gallery: ReadonlyArray<PublicMediaAsset>;
  readonly variants: ReadonlyArray<PublicVariantSummary>;
  readonly specifications: ReadonlyArray<PublicAttributeSummary>;
  readonly price_summaries: ReadonlyArray<PublicCurrencyPriceSummary>;
  readonly offers: ReadonlyArray<PublicRetailerOfferSummary>;
  readonly styles: ReadonlyArray<PublicStyleRef>;
  readonly room_types: ReadonlyArray<PublicRoomType>;
  readonly updated_at: string;
  readonly external_checkout_disclosure: string;
}

export interface PublicBudgetRangeDefinition {
  readonly key: PublicBudgetRangeKey;
  readonly label: string;
  readonly currency: "INR";
  readonly min_price: string;
  readonly max_price_exclusive?: string | null;
}

export interface PublicCollectionSummary {
  readonly slug: string;
  readonly title: string;
  readonly description: string;
  readonly selection_criteria: string;
  readonly filter_href: string;
  readonly items: ReadonlyArray<PublicProductCard>;
}

export interface PublicCatalogueCollectionsResponse {
  readonly currency: SupportedPublicCurrency;
  readonly items: ReadonlyArray<PublicCollectionSummary>;
  readonly room_types: ReadonlyArray<PublicRoomTypeSummary>;
  readonly budget_ranges: ReadonlyArray<PublicBudgetRangeDefinition>;
}
