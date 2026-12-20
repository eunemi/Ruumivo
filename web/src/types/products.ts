/**
 * TypeScript contracts for Furniture Product & Variant Management (`PART 13.5`).
 * Mirrors `api/app/schemas/products.py`.
 */

export const PRODUCT_NAME_MIN_LEN = 2;
export const PRODUCT_NAME_MAX_LEN = 180;
export const PRODUCT_SLUG_MIN_LEN = 2;
export const PRODUCT_SLUG_MAX_LEN = 120;
export const PRODUCT_SHORT_DESC_MAX_LEN = 320;
export const PRODUCT_DESC_MAX_LEN = 5000;
export const PRODUCT_MODEL_MAX_LEN = 120;
export const MAX_DIMENSION_MM = 50_000;
export const MAX_WEIGHT_GRAMS = 5_000_000;

export type PublicationStatus = "draft" | "published" | "archived";

export interface ReadinessIssue {
  readonly code: string;
  readonly message: string;
}

export interface PublicationReadiness {
  readonly is_ready: boolean;
  readonly blocking_issues: ReadonlyArray<ReadinessIssue>;
  readonly warnings: ReadonlyArray<ReadinessIssue>;
  readonly validation_policy_version: string;
}

export interface ProductVariant {
  readonly id: string;
  readonly product_id: string;
  readonly sku: string;
  readonly variant_name: string;
  readonly is_default: boolean;
  readonly manufacturer_variant_identifier: string | null;
  readonly color_name: string | null;
  readonly color_hex: string | null;
  readonly width_mm: number | null;
  readonly depth_mm: number | null;
  readonly height_mm: number | null;
  readonly weight_grams: number | null;
  readonly is_active: boolean;
  readonly created_at: string;
  readonly updated_at: string;
}

export interface ProductSummary {
  readonly id: string;
  readonly name: string;
  readonly slug: string;
  readonly category_id: string;
  readonly category_name: string;
  readonly brand_id: string | null;
  readonly brand_name: string | null;
  readonly manufacturer_model_number: string | null;
  readonly publication_status: PublicationStatus;
  readonly variant_count: number;
  readonly active_variant_count: number;
  readonly primary_image_path: string | null;
  readonly primary_image_alt: string | null;
  readonly style_ids: ReadonlyArray<string>;
  readonly room_types: ReadonlyArray<string>;
  readonly published_at: string | null;
  readonly archived_at: string | null;
  readonly created_at: string;
  readonly updated_at: string;
}

export interface ProductDetail extends ProductSummary {
  readonly short_description: string | null;
  readonly description: string | null;
  readonly variants: ReadonlyArray<ProductVariant>;
  readonly media_count: number;
  readonly attribute_count: number;
  readonly active_offer_count: number;
  readonly readiness: PublicationReadiness;
}

export interface ProductStats {
  readonly total_products: number;
  readonly draft_products: number;
  readonly published_products: number;
  readonly archived_products: number;
}

export interface ProductListResponse {
  readonly items: ReadonlyArray<ProductSummary>;
  readonly total: number;
  readonly page: number;
  readonly limit: number;
  readonly total_pages: number;
  readonly stats: ProductStats;
}

export interface ProductLookupOptions {
  readonly categories: ReadonlyArray<{
    readonly id: string;
    readonly slug: string;
    readonly name: string;
    readonly parent_id: string | null;
    readonly is_active: boolean;
  }>;
  readonly brands: ReadonlyArray<{
    readonly id: string;
    readonly slug: string;
    readonly name: string;
  }>;
  readonly styles: ReadonlyArray<{
    readonly id: string;
    readonly slug: string;
    readonly name: string;
    readonly category: string;
  }>;
  readonly room_types: ReadonlyArray<string>;
}
