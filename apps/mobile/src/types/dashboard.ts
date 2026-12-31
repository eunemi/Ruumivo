/**
 * Strict mobile dashboard data models mirroring existing FastAPI contracts.
 * Zero fabricated metrics, completion percentages, discounts, or inventory values.
 */

export type ProjectLifecycleStatus = "draft" | "active" | "archived";

export type RoomType =
  | "living_room"
  | "bedroom"
  | "kitchen"
  | "dining_room"
  | "home_office"
  | "bathroom"
  | "balcony"
  | "other";

export type FreshnessState = "fresh" | "stale" | "unknown";

export interface ApiPagination {
  readonly page: number;
  readonly limit: number;
  readonly total: number;
  readonly total_pages: number;
  readonly has_next: boolean;
  readonly has_previous: boolean;
}

export interface ApiProject {
  readonly id: string;
  readonly user_id: string;
  readonly title: string;
  readonly description: string | null;
  readonly status: ProjectLifecycleStatus;
  readonly created_at: string;
  readonly updated_at: string;
}

export interface ApiProjectListResponse {
  readonly items: ReadonlyArray<ApiProject>;
  readonly pagination: ApiPagination;
}

export interface ApiRoom {
  readonly id: string;
  readonly project_id: string;
  readonly name: string;
  readonly room_type: RoomType;
  readonly original_image_path: string | null;
  readonly preferred_style_id: string | null;
  readonly currency: string;
  readonly created_at: string;
  readonly updated_at: string;
}

export interface ApiRoomListResponse {
  readonly items: ReadonlyArray<ApiRoom>;
  readonly pagination: ApiPagination;
}

export interface ApiRoomImageUrlResponse {
  readonly room_id: string;
  readonly image_url: string;
  readonly expires_in: number;
}

export interface ApiDesignSummary {
  readonly design_id: string;
  readonly generation_id: string;
  readonly source_image_version_id: string;
  readonly interior_style: string | null;
  readonly width: number;
  readonly height: number;
  readonly content_type: string;
  readonly geometry_validation_status: string;
  readonly availability_status: string;
  readonly is_saved: boolean;
  readonly created_at: string;
}

export interface ApiDesignListResponse {
  readonly items: ReadonlyArray<ApiDesignSummary>;
  readonly pagination: ApiPagination;
}

export interface ApiDesignImageUrlResponse {
  readonly design_id: string;
  readonly signed_url: string;
  readonly content_type: string;
  readonly expires_in_seconds: number;
  readonly availability_status: string;
}

export interface ApiPublicStyle {
  readonly id: string;
  readonly slug: string;
  readonly name: string;
  readonly description: string;
  readonly category: string;
  readonly sort_order: number;
  readonly eligible_product_count: number;
}

export interface ApiPublicStyleListResponse {
  readonly items: ReadonlyArray<ApiPublicStyle>;
}

export interface ApiPublicMediaAsset {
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

export interface ApiCurrencyPriceSummary {
  readonly currency: string;
  readonly minimum_eligible_price: string | number | null;
  readonly maximum_eligible_price: string | number | null;
  readonly eligible_offer_count: number;
  readonly eligible_retailer_count: number;
  readonly price_freshness: FreshnessState;
  readonly last_observed_at: string | null;
  readonly is_purchasable: boolean;
}

export interface ApiPublicProductCard {
  readonly id: string;
  readonly slug: string;
  readonly name: string;
  readonly short_description?: string | null;
  readonly category: { readonly id: string; readonly slug: string; readonly name: string };
  readonly brand?: { readonly id: string; readonly slug: string; readonly name: string } | null;
  readonly primary_image?: ApiPublicMediaAsset | null;
  readonly price_summary?: ApiCurrencyPriceSummary | null;
  readonly availability_summary: {
    readonly status: string;
    readonly freshness: FreshnessState;
    readonly eligible_offer_count: number;
    readonly eligible_retailer_count: number;
    readonly last_observed_at: string | null;
  };
  readonly primary_offer?: {
    readonly product_url?: string | null;
    readonly retailer?: { readonly name?: string | null } | null;
  } | null;
  readonly updated_at: string;
}

export interface ApiPublicProductListResponse {
  readonly items: ReadonlyArray<ApiPublicProductCard>;
  readonly total: number;
  readonly page: number;
  readonly limit: number;
  readonly total_pages: number;
  readonly currency: string;
}

export type DashboardSectionStatus =
  | "idle"
  | "loading"
  | "ready"
  | "empty"
  | "error"
  | "offline"
  | "unconfigured";

export interface DashboardSectionState<T> {
  readonly status: DashboardSectionStatus;
  readonly items: ReadonlyArray<T>;
  readonly message: string | null;
  readonly partialNote?: string | null;
}

export interface RecentProjectItem {
  readonly id: string;
  readonly title: string;
  readonly description: string | null;
  readonly status: ProjectLifecycleStatus;
  readonly updatedAt: string;
  /** Server-authoritative room total when queried; null if unqueried or failed (never fabricated 0). */
  readonly roomCount: number | null;
  readonly thumbnailUrl: string | null;
}

export interface ContinueDesigningItem {
  readonly roomId: string;
  readonly roomName: string;
  readonly projectId: string;
  readonly projectTitle: string;
  readonly projectStatus: ProjectLifecycleStatus;
  readonly roomType: RoomType;
  readonly roomTypeLabel: string;
  readonly workflowStatusLabel: string;
  readonly updatedAt: string;
  readonly hasImage: boolean;
  readonly thumbnailUrl: string | null;
  readonly designCount: number | null;
}

export interface InteriorStyleItem {
  readonly id: string;
  readonly slug: string;
  readonly name: string;
  readonly description: string;
  readonly category: string;
  readonly categoryLabel: string;
  readonly sortOrder: number;
  readonly eligibleProductCount: number;
  readonly imageUrl: string | null;
}

export interface SavedDesignItem {
  readonly designId: string;
  readonly projectId: string;
  readonly roomId: string;
  readonly roomName: string;
  readonly projectTitle: string;
  readonly interiorStyle: string | null;
  readonly geometryValidationStatus: string;
  readonly createdAt: string;
  readonly thumbnailUrl: string | null;
}

export interface FurnitureDiscoveryItem {
  readonly id: string;
  readonly slug: string;
  readonly name: string;
  readonly categoryName: string;
  readonly brandName: string | null;
  readonly imageUrl: string | null;
  readonly imageAlt: string;
  readonly currency: string | null;
  readonly minimumPrice: string | null;
  readonly maximumPrice: string | null;
  readonly priceFreshness: FreshnessState;
  readonly lastObservedAt: string | null;
  readonly availabilityStatus: string;
  readonly availabilityFreshness: FreshnessState;
  readonly primaryOfferUrl: string | null;
  readonly retailerName: string | null;
}

export interface MobileDashboardSnapshot {
  readonly ownerUserId: string | null;
  readonly fetchedAt: string | null;
  readonly isOffline: boolean;
  readonly sessionExpired: boolean;
  readonly recentProjects: DashboardSectionState<RecentProjectItem>;
  readonly continueDesigning: DashboardSectionState<ContinueDesigningItem>;
  readonly interiorStyles: DashboardSectionState<InteriorStyleItem>;
  readonly savedDesigns: DashboardSectionState<SavedDesignItem>;
  readonly furnitureDiscovery: DashboardSectionState<FurnitureDiscoveryItem>;
}
