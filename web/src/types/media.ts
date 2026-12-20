export type ImageRole =
  | "primary"
  | "gallery"
  | "detail"
  | "lifestyle"
  | "dimension_reference";

export type ImageRightsStatus =
  | "pending_verification"
  | "licensed"
  | "manufacturer_authorized"
  | "owned"
  | "restricted"
  | "rejected";

export type MediaStatus = "ready" | "unavailable" | "deleted";

export const CATALOGUE_IMAGE_MAX_BYTES = 15 * 1024 * 1024;
export const CATALOGUE_ALLOWED_MIME_TYPES = [
  "image/jpeg",
  "image/png",
  "image/webp",
] as const;
export const PRODUCT_GALLERY_LIMIT = 12;
export const VARIANT_GALLERY_LIMIT = 6;

export const IMAGE_ROLES: ReadonlyArray<ImageRole> = [
  "primary",
  "gallery",
  "detail",
  "lifestyle",
  "dimension_reference",
];

export interface AdminProductImage {
  readonly id: string;
  readonly product_id: string;
  readonly variant_id: string | null;
  readonly revision_id: string | null;
  readonly storage_path: string;
  readonly thumbnail_path: string | null;
  readonly card_path: string | null;
  readonly detail_path: string | null;
  readonly alt_text: string;
  readonly image_role: ImageRole;
  readonly sort_order: number;
  readonly width: number | null;
  readonly height: number | null;
  readonly size_bytes: number | null;
  readonly content_type: string | null;
  readonly content_sha256: string | null;
  readonly rights_status: ImageRightsStatus;
  readonly source_reference: string | null;
  readonly source_attribution: string | null;
  readonly license_reference: string | null;
  readonly usage_restrictions: string | null;
  readonly rights_verified_at: string | null;
  readonly is_public_eligible: boolean;
  readonly media_status: MediaStatus;
  readonly uploaded_by: string | null;
  readonly preview_url: string | null;
  readonly thumbnail_url: string | null;
  readonly expires_in: number | null;
  readonly created_at: string;
  readonly updated_at: string;
}

export interface ProductImageUploadItemResult {
  readonly filename: string;
  readonly status: "succeeded" | "failed";
  readonly image: AdminProductImage | null;
  readonly error_code: string | null;
  readonly error_message: string | null;
}

export interface ProductImageUploadBatchResponse {
  readonly succeeded_count: number;
  readonly failed_count: number;
  readonly results: ReadonlyArray<ProductImageUploadItemResult>;
}

export interface CategoryImage {
  readonly category_id: string;
  readonly has_image: boolean;
  readonly media_id: string | null;
  readonly revision_id: string | null;
  readonly image_path: string | null;
  readonly thumbnail_path: string | null;
  readonly alt_text: string | null;
  readonly width: number | null;
  readonly height: number | null;
  readonly size_bytes: number | null;
  readonly content_type: string | null;
  readonly content_sha256: string | null;
  readonly rights_status: ImageRightsStatus;
  readonly source_reference: string | null;
  readonly source_attribution: string | null;
  readonly license_reference: string | null;
  readonly usage_restrictions: string | null;
  readonly is_public_eligible: boolean;
  readonly media_status: "ready" | "unavailable";
  readonly preview_url: string | null;
  readonly thumbnail_url: string | null;
  readonly expires_in: number | null;
  readonly updated_at: string | null;
}

export interface MediaLibraryItem {
  readonly id: string;
  readonly entity_type: "product" | "category";
  readonly entity_id: string;
  readonly entity_name: string;
  readonly product_id: string | null;
  readonly variant_id: string | null;
  readonly image_role: string | null;
  readonly alt_text: string | null;
  readonly width: number | null;
  readonly height: number | null;
  readonly size_bytes: number | null;
  readonly rights_status: ImageRightsStatus;
  readonly is_public_eligible: boolean;
  readonly media_status: string;
  readonly thumbnail_url: string | null;
  readonly preview_url: string | null;
  readonly expires_in: number | null;
  readonly updated_at: string;
}

export interface MediaLibraryListResponse {
  readonly items: ReadonlyArray<MediaLibraryItem>;
  readonly total: number;
  readonly page: number;
  readonly limit: number;
  readonly total_pages: number;
}
