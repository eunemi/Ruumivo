import type {
  AllowedDesignMime,
  GeneratedDesignDetailResponse,
  GeometryValidationStatus,
} from "@/types/designer";

export type ComparisonMode =
  | "slider"
  | "side_by_side"
  | "original"
  | "generated";

export type SourceAvailabilityStatus = "available" | "unavailable";

export type GeometryCategoryKey =
  | "openings"
  | "wall_boundaries"
  | "camera_perspective"
  | "ceiling_and_floor"
  | "fixed_architecture";

export type GeometryCategoryFindingStatus =
  | "verified"
  | "deviation_detected"
  | "insufficient_evidence"
  | "not_evaluated";

export interface ComparisonSourceImageSummary {
  readonly version_id: string;
  readonly version_number: number | null;
  readonly availability: SourceAvailabilityStatus;
  readonly unavailable_reason: string | null;
  readonly width: number | null;
  readonly height: number | null;
  readonly content_type: AllowedDesignMime | null;
  readonly created_at: string | null;
  readonly signed_url: string | null;
  readonly expires_in_seconds: number | null;
}

export interface GeometryCategoryFinding {
  readonly category: GeometryCategoryKey;
  readonly label: string;
  readonly status: GeometryCategoryFindingStatus;
  readonly summary: string;
}

export interface ComparisonGeometrySummary {
  readonly acceptance_status: GeometryValidationStatus;
  readonly evaluation_method: string;
  readonly evaluated_at: string | null;
  readonly perspective_status: string | null;
  readonly aspect_ratio_compatible: boolean | null;
  readonly orientation_consistent: boolean | null;
  readonly suspected_cropping: boolean | null;
  readonly suspected_stretching: boolean | null;
  readonly categories: ReadonlyArray<GeometryCategoryFinding>;
  readonly warnings: ReadonlyArray<string>;
  readonly limitations: ReadonlyArray<string>;
  readonly disclaimer: string;
}

export interface DesignComparisonResponse {
  readonly design: GeneratedDesignDetailResponse;
  readonly redesign_intensity: string | null;
  readonly source_image: ComparisonSourceImageSummary;
  readonly geometry: ComparisonGeometrySummary;
}

export interface DesignSourceImageUrlResponse {
  readonly design_id: string;
  readonly source_image_version_id: string;
  readonly signed_url: string;
  readonly content_type: AllowedDesignMime;
  readonly expires_in_seconds: number;
}

export interface ImageAlignmentResult {
  readonly overlaySupported: boolean;
  readonly reason: string | null;
  readonly originalAspectRatio: number | null;
  readonly generatedAspectRatio: number | null;
  readonly relativeDelta: number | null;
  readonly containerAspectRatio: string;
}

export interface DesignComparisonPageData {
  readonly projectId: string;
  readonly projectTitle: string;
  readonly projectStatus: "draft" | "active" | "archived";
  readonly roomId: string;
  readonly roomName: string;
  readonly designId: string;
  readonly backendConfigured: boolean;
}
