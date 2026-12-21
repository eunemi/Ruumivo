/**
 * Strict TypeScript contracts mirroring `api/app/ai/customization/contracts.py` (PART 14.1).
 * All editing operations default disabled pending approved image-editing providers.
 */
export type CustomizationSessionStatus = "active" | "archived";

export type DesignRevisionStatus =
  | "pending"
  | "available"
  | "review_required"
  | "rejected"
  | "failed"
  | "archived";

export type RecognitionRefreshState =
  | "not_evaluated"
  | "valid"
  | "invalidated"
  | "refresh_required";

export type CustomizationOperationType =
  | "replace_furniture"
  | "add_furniture"
  | "remove_furniture"
  | "change_color"
  | "change_material"
  | "change_texture"
  | "change_finish"
  | "adjust_furniture_placement"
  | "adjust_decor";

export interface CustomizationOperationAvailability {
  readonly operation_type: CustomizationOperationType;
  readonly label: string;
  readonly enabled: boolean;
  readonly reason: string;
}

export interface CustomizationSessionResponse {
  readonly id: string;
  readonly user_id: string;
  readonly project_id: string;
  readonly room_id: string;
  readonly base_design_id: string;
  readonly current_revision_id: string | null;
  readonly status: CustomizationSessionStatus;
  readonly version: number;
  readonly created_at: string;
  readonly updated_at: string;
  readonly archived_at: string | null;
  readonly reused_existing_session: boolean;
  readonly operation_availability: ReadonlyArray<CustomizationOperationAvailability>;
}

export interface DesignRevisionResponse {
  readonly id: string;
  readonly customization_session_id: string;
  readonly parent_revision_id: string | null;
  readonly generated_design_id: string;
  readonly edit_request_id: string | null;
  readonly revision_number: number;
  readonly revision_status: DesignRevisionStatus;
  readonly is_initial_revision: boolean;
  readonly recognition_state: RecognitionRefreshState;
  readonly created_by: string;
  readonly created_at: string;
}

export interface DesignRevisionListResponse {
  readonly session_id: string;
  readonly current_revision_id: string | null;
  readonly items: ReadonlyArray<DesignRevisionResponse>;
}

export const DEFAULT_UNAVAILABLE_OPERATIONS: ReadonlyArray<CustomizationOperationAvailability> =
  [
    {
      operation_type: "replace_furniture",
      label: "Replace Furniture",
      enabled: false,
      reason: "Disabled pending approved image-editing provider and mask-editing verification.",
    },
    {
      operation_type: "add_furniture",
      label: "Add Furniture",
      enabled: false,
      reason: "Disabled pending approved image-editing provider and placement verification.",
    },
    {
      operation_type: "remove_furniture",
      label: "Remove Furniture",
      enabled: false,
      reason: "Disabled pending approved inpainting/removal provider verification.",
    },
    {
      operation_type: "change_color",
      label: "Change Color",
      enabled: false,
      reason: "Disabled pending material/color preservation provider approval.",
    },
    {
      operation_type: "change_material",
      label: "Change Material",
      enabled: false,
      reason: "Disabled pending material replacement capability verification.",
    },
    {
      operation_type: "change_texture",
      label: "Change Texture",
      enabled: false,
      reason: "Disabled pending texture editing capability verification.",
    },
    {
      operation_type: "change_finish",
      label: "Change Finish",
      enabled: false,
      reason: "Disabled pending finish editing capability verification.",
    },
    {
      operation_type: "adjust_furniture_placement",
      label: "Adjust Placement",
      enabled: false,
      reason: "Disabled pending spatial placement editing verification.",
    },
    {
      operation_type: "adjust_decor",
      label: "Adjust Decor",
      enabled: false,
      reason: "Disabled pending approved image-editing provider.",
    },
  ];
