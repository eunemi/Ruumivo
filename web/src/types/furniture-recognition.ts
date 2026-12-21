import type {
  PublicProductCard,
  SupportedPublicCurrency,
} from "./public-catalogue";

/**
 * Strict TypeScript contracts mirroring `api/app/ai/furniture_recognition/contracts.py`.
 * Attribute-based catalogue matching — never exact identification or embedding similarity.
 */
export type RecognitionStatus =
  | "queued"
  | "processing"
  | "completed"
  | "partial"
  | "failed"
  | "cancelled";

export type RecognitionRunDisplayStatus =
  | RecognitionStatus
  | "unavailable"
  | "not_started";

export type VisibilityStatus = "visible" | "partial" | "uncertain";

export type OcclusionStatus = "none" | "partial" | "heavy" | "unknown";

export type MatchClassification =
  | "strong_candidate"
  | "similar_candidate"
  | "alternative_candidate"
  | "insufficient_evidence";

export type MatchExplanationStatus = "matched" | "partial" | "missing" | "warning";

export interface NormalizedBoundingBox {
  readonly x: number;
  readonly y: number;
  readonly width: number;
  readonly height: number;
}

export interface DetectedFurnitureObject {
  readonly object_id: string;
  readonly object_label: string;
  readonly category_id: string | null;
  readonly category_candidates: ReadonlyArray<string>;
  readonly object_description: string | null;
  readonly dominant_colors: ReadonlyArray<string>;
  readonly material_candidates: ReadonlyArray<string>;
  readonly finish_candidates: ReadonlyArray<string>;
  readonly shape: string | null;
  readonly design_style_candidates: ReadonlyArray<string>;
  readonly relative_size: "compact" | "medium" | "large" | "unknown";
  readonly bounding_box: NormalizedBoundingBox | null;
  readonly visibility_status: VisibilityStatus;
  readonly occlusion_status: OcclusionStatus;
  readonly uncertainty_notes: ReadonlyArray<string>;
}

export interface MatchExplanation {
  readonly factor: string;
  readonly status: MatchExplanationStatus;
  readonly detail: string;
}

export interface RankedFurnitureMatch {
  readonly product: PublicProductCard;
  readonly variant_id: string;
  readonly retailer_offer_id: string | null;
  readonly ranking_policy_version: string;
  readonly compatibility_score: string | number;
  readonly evidence_coverage: string | number;
  readonly match_classification: MatchClassification;
  readonly explanations: ReadonlyArray<MatchExplanation>;
  readonly rank: number;
  readonly matched_at: string;
}

export interface FurnitureRecognitionRunResponse {
  readonly run_id: string | null;
  readonly design_id: string;
  readonly status: RecognitionRunDisplayStatus;
  readonly provider: string | null;
  readonly model: string | null;
  readonly recognition_policy_version: string;
  readonly object_count: number;
  readonly analysis_limitations: ReadonlyArray<string>;
  readonly reused_cached_run: boolean;
  readonly created_at: string | null;
  readonly completed_at: string | null;
}

export interface FurnitureObjectMatchesResponse {
  readonly design_id: string;
  readonly object: DetectedFurnitureObject;
  readonly matches: ReadonlyArray<RankedFurnitureMatch>;
  readonly classification_note: string;
}

export interface FurnitureRecognitionRequest {
  readonly consent_accepted: boolean;
  readonly idempotency_key?: string;
}

export interface FurnitureMatchesRefreshRequest {
  readonly currency: SupportedPublicCurrency;
  readonly max_budget?: string | null;
  readonly preferred_style_slugs?: ReadonlyArray<string>;
}
