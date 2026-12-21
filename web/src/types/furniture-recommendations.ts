import type {
  AvailabilityStatus,
  FreshnessState,
} from "./attributes-offers";
import type {
  DetectedFurnitureObject,
  NormalizedBoundingBox,
  RankedFurnitureMatch,
} from "./furniture-recognition";
import type { SupportedPublicCurrency } from "./public-catalogue";

/**
 * Strict TypeScript contracts mirroring `api/app/ai/furniture_recognition/recommendations.py`.
 * Never trusts client-submitted prices, discounts, or similarity percentages.
 */
export type RecommendationView =
  | "best_match"
  | "budget_friendly"
  | "similar_style"
  | "similar_color"
  | "available_products";

export type PriceIssueCode =
  | "none"
  | "unknown_price"
  | "stale_price"
  | "currency_mismatch"
  | "ineligible_offer"
  | "ineligible_product"
  | "ineligible_variant"
  | "unrecognized_object";

export interface HotspotAnchor {
  readonly object_id: string;
  readonly anchor_x: number;
  readonly anchor_y: number;
  readonly bounding_box: NormalizedBoundingBox;
}

export interface RecommendationViewOption {
  readonly view: RecommendationView;
  readonly label: string;
  readonly enabled: boolean;
  readonly count: number;
  readonly disabled_reason: string | null;
}

export interface FurnitureObjectRecommendationItem {
  readonly object: DetectedFurnitureObject;
  readonly hotspot: HotspotAnchor | null;
  readonly available_views: ReadonlyArray<RecommendationViewOption>;
  readonly active_view: RecommendationView;
  readonly matches: ReadonlyArray<RankedFurnitureMatch>;
  readonly has_suitable_match: boolean;
  readonly no_match_reason: string | null;
  readonly classification_note: string;
}

export interface DesignFurnitureRecommendationsResponse {
  readonly design_id: string;
  readonly recognition_status: string;
  readonly source_image_identity: string;
  readonly currency: SupportedPublicCurrency;
  readonly max_budget: string | number | null;
  readonly ranking_policy_version: string;
  readonly recommendation_policy_version: string;
  readonly classification_note: string;
  readonly object_count: number;
  readonly objects_with_matches: number;
  readonly objects_without_matches: number;
  readonly items: ReadonlyArray<FurnitureObjectRecommendationItem>;
  readonly analysis_limitations: ReadonlyArray<string>;
}

export interface FurnitureSelectionItemInput {
  readonly object_id: string;
  readonly product_id: string;
  readonly variant_id: string;
  readonly retailer_offer_id?: string | null;
}

export interface DesignFurnishingSummaryRequest {
  readonly currency: SupportedPublicCurrency;
  readonly max_budget?: string | null;
  readonly selections: ReadonlyArray<FurnitureSelectionItemInput>;
}

export interface ResolvedFurnishingSelection {
  readonly object_id: string;
  readonly object_label: string | null;
  readonly eligible: boolean;
  readonly ineligible_reason: string | null;
  readonly product_id: string;
  readonly product_slug: string | null;
  readonly product_name: string | null;
  readonly variant_id: string;
  readonly variant_name: string | null;
  readonly retailer_offer_id: string | null;
  readonly retailer_name: string | null;
  readonly currency: SupportedPublicCurrency;
  readonly unit_price: string | number | null;
  readonly price_freshness: FreshnessState | null;
  readonly availability_status: AvailabilityStatus | null;
  readonly availability_freshness: FreshnessState | null;
  readonly included_in_subtotal: boolean;
  readonly price_issue: PriceIssueCode;
}

export interface DesignFurnishingSummaryResponse {
  readonly design_id: string;
  readonly currency: SupportedPublicCurrency;
  readonly max_budget: string | number | null;
  readonly recognized_object_count: number;
  readonly objects_with_matches_count: number;
  readonly objects_without_matches_count: number;
  readonly selected_count: number;
  readonly priced_selection_count: number;
  readonly unknown_or_stale_price_count: number;
  readonly ineligible_selection_count: number;
  readonly estimated_subtotal: string | number;
  readonly is_subtotal_incomplete: boolean;
  readonly remaining_budget: string | number | null;
  readonly is_over_budget: boolean;
  readonly selections: ReadonlyArray<ResolvedFurnishingSelection>;
  readonly exclusions_note: string;
}
