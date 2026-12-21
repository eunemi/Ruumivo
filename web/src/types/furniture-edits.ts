/**
 * Strict TypeScript contracts mirroring `api/app/ai/customization/edits.py` (PART 14.4).
 * Never fabricates cost estimates, ETAs, physical fit measurements, or segmentation masks.
 */
import type { DesignRevisionStatus } from "@/types/customization";
import type { EditRequestStatus, ReplacementQualityOutcome } from "@/types/replacement";

export const FURNITURE_EDIT_STAGES = [
  "validating_request",
  "preparing_source_image",
  "preparing_reference_image",
  "preparing_edit_region",
  "constructing_prompt",
  "editing_image",
  "validating_output",
  "evaluating_geometry",
  "evaluating_edit_quality",
  "persisting_revision",
  "completed",
] as const;

export type FurnitureEditStage = (typeof FURNITURE_EDIT_STAGES)[number];
export type FurnitureEditOperationType = "add_furniture" | "remove_furniture";
export type RelativeSizePreference = "compact" | "standard" | "generous" | "auto";
export type OrientationPreference =
  | "front"
  | "angled_left"
  | "angled_right"
  | "facing_center"
  | "against_wall"
  | "auto";

export interface BackgroundPreservationPreferences {
  readonly preserve_surrounding_furniture: boolean;
  readonly preserve_flooring_pattern: boolean;
  readonly preserve_wall_texture: boolean;
  readonly preserve_lighting_and_shadows: boolean;
  readonly preserve_perspective: boolean;
}

export interface PlacementWarning {
  readonly code: string;
  readonly severity: "warning" | "blocking";
  readonly element_label: string | null;
  readonly overlap_ratio: number | null;
  readonly message: string;
  readonly basis: "image_observation_only";
}

export interface FurnitureEditEstimateResponse {
  readonly operation_type: FurnitureEditOperationType;
  readonly operation_enabled: boolean;
  readonly provider_ready: boolean;
  readonly credit_cost: number | null;
  readonly pricing_note: string;
  readonly estimated_duration_note: string;
  readonly placement_warnings: ReadonlyArray<PlacementWarning>;
  readonly warnings: ReadonlyArray<string>;
}

export interface FurnitureEditResponse {
  readonly edit_id: string;
  readonly customization_session_id: string;
  readonly source_revision_id: string;
  readonly resulting_revision_id: string | null;
  readonly resulting_generated_design_id: string | null;
  readonly revision_status: DesignRevisionStatus | null;
  readonly operation_type: FurnitureEditOperationType;
  readonly product_id: string | null;
  readonly variant_id: string | null;
  readonly reference_image_id: string | null;
  readonly status: EditRequestStatus;
  readonly stage: FurnitureEditStage;
  readonly stage_history: ReadonlyArray<string>;
  readonly technical_validation_status: "passed" | "failed" | "not_evaluated";
  readonly geometry_validation_status: ReplacementQualityOutcome;
  readonly edit_quality_status: ReplacementQualityOutcome;
  readonly mask_semantics: "rectangular_region_only";
  readonly placement_warnings: ReadonlyArray<PlacementWarning>;
  readonly background_reconstruction_note: string | null;
  readonly reconciliation_required: boolean;
  readonly paid_ai_triggered: boolean;
  readonly provider_intent_recorded: boolean;
  readonly reused_idempotent_result: boolean;
  readonly error_code: string | null;
  readonly error_message: string | null;
  readonly created_at: string;
  readonly completed_at: string | null;
}

export const DEFAULT_BACKGROUND_PRESERVATION: BackgroundPreservationPreferences = {
  preserve_surrounding_furniture: true,
  preserve_flooring_pattern: true,
  preserve_wall_texture: true,
  preserve_lighting_and_shadows: true,
  preserve_perspective: true,
};
