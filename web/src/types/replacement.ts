/**
 * Strict TypeScript contracts mirroring `api/app/ai/customization/replacement.py` (PART 14.3).
 * Never fabricates cost estimates, ETAs, similarity percentages, or segmentation masks.
 */
export const REPLACEMENT_STAGES = [
  "validating_request",
  "preparing_source_image",
  "preparing_reference_image",
  "preparing_edit_region",
  "constructing_prompt",
  "editing_image",
  "validating_output",
  "evaluating_geometry",
  "evaluating_replacement",
  "persisting_revision",
  "completed",
] as const;

export type ReplacementStage = (typeof REPLACEMENT_STAGES)[number];

export type ReplacementQualityOutcome =
  | "accepted"
  | "review_required"
  | "rejected"
  | "not_evaluated";

export type EditRequestStatus =
  | "draft"
  | "pending_validation"
  | "queued"
  | "processing"
  | "succeeded"
  | "failed"
  | "cancelled"
  | "rejected"
  | "reconciliation_required";

export interface FurnitureReplacementEstimateResponse {
  readonly operation_type: "replace_furniture";
  readonly replacement_enabled: boolean;
  readonly provider_ready: boolean;
  readonly credit_cost: number | null;
  readonly pricing_note: string;
  readonly estimated_duration_note: string;
  readonly warnings: ReadonlyArray<string>;
}

export interface FurnitureReplacementEditResponse {
  readonly edit_id: string;
  readonly customization_session_id: string;
  readonly source_revision_id: string;
  readonly resulting_revision_id: string | null;
  readonly resulting_generated_design_id: string | null;
  readonly operation_type: "replace_furniture";
  readonly replacement_product_id: string;
  readonly replacement_variant_id: string;
  readonly reference_image_id: string;
  readonly status: EditRequestStatus;
  readonly stage: ReplacementStage;
  readonly stage_history: ReadonlyArray<string>;
  readonly technical_validation_status: "passed" | "failed" | "not_evaluated";
  readonly geometry_validation_status: ReplacementQualityOutcome;
  readonly replacement_quality_status: ReplacementQualityOutcome;
  readonly mask_semantics: "rectangular_region_only";
  readonly reconciliation_required: boolean;
  readonly paid_ai_triggered: boolean;
  readonly reused_idempotent_result: boolean;
  readonly error_code: string | null;
  readonly error_message: string | null;
  readonly created_at: string;
  readonly completed_at: string | null;
}
