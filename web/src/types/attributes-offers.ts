export type AttributeDataType =
  | "text"
  | "integer"
  | "decimal"
  | "boolean"
  | "enum"
  | "multi_enum";

export type AttributeScope = "product" | "variant" | "both";
export type SupportedCurrency = "INR" | "USD" | "EUR" | "GBP";
export type AvailabilityStatus = "in_stock" | "out_of_stock" | "preorder" | "unknown";
export type OfferStatus = "active" | "inactive" | "expired";
export type FreshnessState = "fresh" | "stale" | "unknown";
export type ReferencePriceType = "unverified" | "mrp_verified" | "list_price_verified";

export const SUPPORTED_CURRENCIES: ReadonlyArray<SupportedCurrency> = ["INR", "USD", "EUR", "GBP"];
export const ATTRIBUTE_DATA_TYPES: ReadonlyArray<AttributeDataType> = [
  "text",
  "integer",
  "decimal",
  "boolean",
  "enum",
  "multi_enum",
];

export interface AttributeDefinition {
  readonly id: string;
  readonly code: string;
  readonly name: string;
  readonly description: string | null;
  readonly data_type: AttributeDataType;
  readonly unit: string | null;
  readonly scope: AttributeScope;
  readonly allowed_options: ReadonlyArray<string> | null;
  readonly validation_rules: Readonly<Record<string, unknown>>;
  readonly is_filterable: boolean;
  readonly is_active: boolean;
  readonly sort_order: number;
  readonly created_at: string;
  readonly updated_at: string;
}

export interface AttributeDefinitionListResponse {
  readonly items: ReadonlyArray<AttributeDefinition>;
  readonly total: number;
  readonly page: number;
  readonly limit: number;
  readonly total_pages: number;
}

export interface EffectiveCategoryAttribute {
  readonly attribute_id: string;
  readonly source_category_id: string;
  readonly is_inherited: boolean;
  readonly is_required: boolean;
  readonly sort_order: number;
  readonly definition: AttributeDefinition;
}

export interface AttributeValueRecord {
  readonly attribute_id: string;
  readonly value_text: string | null;
  readonly value_integer: number | null;
  readonly value_decimal: string | null;
  readonly value_boolean: boolean | null;
  readonly value_enum: string | null;
  readonly value_multi_enum: ReadonlyArray<string> | null;
  readonly updated_at: string | null;
}

export interface RetailerOffer {
  readonly id: string;
  readonly variant_id: string;
  readonly product_id: string | null;
  readonly product_name: string | null;
  readonly variant_name: string | null;
  readonly retailer_id: string;
  readonly retailer_name: string | null;
  readonly external_product_identifier: string;
  readonly product_url: string;
  readonly currency: SupportedCurrency;
  readonly current_price: string | null;
  readonly reference_price: string | null;
  readonly reference_price_type: ReferencePriceType | null;
  readonly discount_amount: string | null;
  readonly discount_percentage: string | null;
  readonly availability_status: AvailabilityStatus;
  readonly offer_status: OfferStatus;
  readonly price_observed_at: string | null;
  readonly availability_observed_at: string | null;
  readonly price_freshness: FreshnessState;
  readonly availability_freshness: FreshnessState;
  readonly price_source_reference: string | null;
  readonly availability_source_reference: string | null;
  readonly created_at: string;
  readonly updated_at: string;
}

export interface RetailerOfferListResponse {
  readonly items: ReadonlyArray<RetailerOffer>;
  readonly total: number;
  readonly page: number;
  readonly limit: number;
  readonly total_pages: number;
}
