import type {
  CustomizationOperationAvailability,
  CustomizationOperationType,
} from "./customization";
import type { NormalizedBoundingBox } from "./furniture-recognition";

/**
 * Strict TypeScript contracts mirroring `FurnitureSelectionContext` (`PART 14.2`).
 * Temporary client state only — never stores private URLs or images in browser storage.
 */
export type SelectionType = "recognized_object" | "manual_region";

export type SelectionInteractionMode = "select" | "draw_manual" | "pan";

export type ManualResizeHandle = "nw" | "ne" | "sw" | "se";

export interface FurnitureSelectionValidationRequest {
  readonly source_revision_id: string;
  readonly generated_design_id: string;
  readonly source_image_identity: string;
  readonly selection_type: SelectionType;
  readonly recognized_object_id?: string | null;
  readonly normalized_bounding_box?: NormalizedBoundingBox | null;
  readonly selected_product_id?: string | null;
  readonly selected_variant_id?: string | null;
  readonly selected_reference_image_id?: string | null;
  readonly requested_operation?: CustomizationOperationType | null;
}

export interface FurnitureSelectionContext {
  readonly schema_version: string;
  readonly customization_session_id: string;
  readonly source_revision_id: string;
  readonly generated_design_id: string;
  readonly source_image_identity: string;
  readonly selection_type: SelectionType;
  readonly recognized_object_id: string | null;
  readonly normalized_bounding_box: NormalizedBoundingBox | null;
  readonly selected_product_id: string | null;
  readonly selected_variant_id: string | null;
  readonly selected_reference_image_id: string | null;
  readonly requested_operation: CustomizationOperationType | null;
  readonly created_at: string;
}

export interface FurnitureSelectionValidationResponse {
  readonly valid: boolean;
  readonly selection_context: FurnitureSelectionContext;
  readonly operation_availability: ReadonlyArray<CustomizationOperationAvailability>;
  readonly warnings: ReadonlyArray<string>;
  readonly stale_reasons: ReadonlyArray<string>;
  readonly paid_ai_triggered: boolean;
}
