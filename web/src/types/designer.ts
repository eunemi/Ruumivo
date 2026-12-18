/**
 * Strict TypeScript contracts mirroring Ruumivo FastAPI schemas:
 * - api/app/schemas/rooms.py
 * - api/app/schemas/room_images.py
 * - api/app/schemas/generations.py
 * - api/app/schemas/designs.py
 * - api/app/ai/prompt_engine/schemas.py
 */

export type RoomType =
  | "living_room"
  | "bedroom"
  | "kitchen"
  | "dining_room"
  | "home_office"
  | "bathroom"
  | "balcony"
  | "other";

export type DesignerCurrency = "INR" | "USD" | "EUR" | "GBP" | "AED" | "SGD";

export type StyleCategory = "Indian" | "International" | "Aesthetic";

export type RedesignIntensity =
  | "light_refresh"
  | "balanced_makeover"
  | "complete_restyle";

export type JobStatus =
  | "queued"
  | "running"
  | "retrying"
  | "succeeded"
  | "failed"
  | "cancelled";

export type WorkflowStage =
  | "awaiting_worker"
  | "validating_source"
  | "analyzing_room"
  | "constructing_prompt"
  | "generating_image"
  | "validating_image"
  | "evaluating_geometry"
  | "persisting_design"
  | "finalizing"
  | "completed";

export type ProgressType = "application_stage_estimate" | "indeterminate";

export type DesignAvailability =
  | "none"
  | "pending"
  | "available"
  | "review_required"
  | "rejected"
  | "unavailable";

export type VariationMode = "single" | "same_style" | "different_styles";

export type VariationExecutionStatus =
  | "queued"
  | "running"
  | "succeeded"
  | "failed"
  | "cancelled";

export type GroupExecutionStatus =
  | "queued"
  | "running"
  | "completed"
  | "partially_completed"
  | "failed"
  | "cancelled"
  | "reconciliation_required";

export interface GroupProgressCounts {
  readonly requested_count: number;
  readonly queued_count: number;
  readonly running_count: number;
  readonly terminal_count: number;
  readonly available_design_count: number;
  readonly failed_count: number;
  readonly cancelled_count: number;
  readonly unresolved_count: number;
}

export interface VariationSummaryItem {
  readonly variation_id: string;
  readonly variation_index: number;
  readonly variation_label: string | null;
  readonly interior_style_id: string | null;
  readonly interior_style: string | null;
  readonly execution_status: VariationExecutionStatus;
  readonly current_stage: WorkflowStage;
  readonly progress: number | null;
  readonly design_availability: DesignAvailability;
  readonly design_id: string | null;
  readonly geometry_validation_status: GeometryValidationStatus;
  readonly outcome_uncertain: boolean;
  readonly user_safe_error: GenerationErrorSummary | null;
}

export type GeometryValidationStatus =
  | "accepted"
  | "review_required"
  | "rejected"
  | "not_evaluated"
  | string;

export type PublicationStatus =
  | "pending_storage"
  | "private_review"
  | "available"
  | "rejected"
  | "deletion_pending"
  | "deleted";

export type AllowedDesignMime = "image/jpeg" | "image/png" | "image/webp";

export interface ColorPalettePreference {
  readonly primary_color?: string | null;
  readonly secondary_colors?: ReadonlyArray<string>;
  readonly accent_colors?: ReadonlyArray<string>;
  readonly neutral_colors?: ReadonlyArray<string>;
  readonly preferred_material_tones?: ReadonlyArray<string>;
}

export interface RoomImageUploadResponse {
  readonly room_id: string;
  readonly has_image: true;
  readonly width: number;
  readonly height: number;
  readonly content_type: "image/jpeg";
  readonly size_bytes: number;
  readonly updated_at: string;
}

export interface RoomImageUrlResponse {
  readonly room_id: string;
  readonly image_url: string;
  readonly expires_in: number;
}

export interface RoomPatchResponse {
  readonly id: string;
  readonly project_id: string;
  readonly name: string;
  readonly room_type: RoomType;
  readonly original_image_path: string | null;
  readonly preferred_style_id: string | null;
  readonly budget_min: string | number | null;
  readonly budget_max: string | number | null;
  readonly currency: DesignerCurrency;
  readonly design_notes: string | null;
  readonly updated_at: string;
}

export interface GenerationSubmitPayload {
  readonly interior_style_id?: string | null;
  readonly variation_mode?: VariationMode;
  readonly variation_count?: number;
  readonly interior_style_ids?: ReadonlyArray<string>;
  readonly color_palette?: ColorPalettePreference | null;
  readonly budget_min?: string | null;
  readonly budget_max?: string | null;
  readonly currency: DesignerCurrency;
  readonly redesign_intensity: RedesignIntensity;
  readonly items_to_preserve: ReadonlyArray<string>;
  readonly items_to_replace: ReadonlyArray<string>;
  readonly design_notes?: string | null;
  readonly consent_confirmed: true;
  readonly consent_policy_version: string;
}

export interface GenerationErrorSummary {
  readonly code: string;
  readonly message: string;
}

export interface GenerationSubmitResponse {
  readonly generation_id: string;
  readonly job_id: string;
  readonly variation_mode?: VariationMode;
  readonly requested_count?: number;
  readonly status: JobStatus;
  readonly stage: WorkflowStage;
  readonly dispatch_state: "enqueued" | "pending_enqueue" | "dispatch_failed";
  readonly created_at: string;
  readonly status_url: string;
}

export interface GenerationStatusResponse {
  readonly generation_id: string;
  readonly job_id: string;
  readonly variation_mode?: VariationMode;
  readonly requested_count?: number;
  readonly group_status?: GroupExecutionStatus;
  readonly status: JobStatus;
  readonly current_stage: WorkflowStage;
  readonly progress: number | null;
  readonly progress_type: ProgressType;
  readonly cancellation_requested: boolean;
  readonly created_at: string;
  readonly started_at: string | null;
  readonly completed_at: string | null;
  readonly design_availability: DesignAvailability;
  readonly available_design_count?: number;
  readonly unresolved_count?: number;
  readonly available_design_ids: ReadonlyArray<string>;
  readonly counts?: GroupProgressCounts | null;
  readonly variations?: ReadonlyArray<VariationSummaryItem>;
  readonly outcome_uncertain: boolean;
  readonly error: GenerationErrorSummary | null;
}

export interface GenerationSummaryItem {
  readonly generation_id: string;
  readonly job_id: string;
  readonly source_image_version_id: string;
  readonly interior_style_id: string | null;
  readonly variation_mode?: VariationMode;
  readonly requested_count?: number;
  readonly group_status?: GroupExecutionStatus;
  readonly available_design_count?: number;
  readonly status: JobStatus;
  readonly current_stage: WorkflowStage;
  readonly design_availability: DesignAvailability;
  readonly outcome_uncertain: boolean;
  readonly cancellation_requested: boolean;
  readonly error_code: string | null;
  readonly created_at: string;
  readonly completed_at: string | null;
}

export interface ApiPagination {
  readonly page: number;
  readonly limit: number;
  readonly total: number;
  readonly total_pages: number;
  readonly has_next: boolean;
  readonly has_previous: boolean;
}

export interface GenerationListResponse {
  readonly items: ReadonlyArray<GenerationSummaryItem>;
  readonly pagination: ApiPagination;
}

export interface GeneratedDesignSummaryResponse {
  readonly design_id: string;
  readonly generation_id: string;
  readonly source_image_version_id: string;
  readonly interior_style: string | null;
  readonly width: number;
  readonly height: number;
  readonly content_type: AllowedDesignMime;
  readonly geometry_validation_status: GeometryValidationStatus;
  readonly availability_status: PublicationStatus;
  readonly is_saved: boolean;
  readonly created_at: string;
}

export interface GeneratedDesignDetailResponse
  extends GeneratedDesignSummaryResponse {
  readonly output_index: number;
  readonly size_bytes: number;
  readonly technical_validation_status: string;
  readonly is_simulated: boolean;
}

export interface GeneratedDesignListResponse {
  readonly items: ReadonlyArray<GeneratedDesignSummaryResponse>;
  readonly pagination: ApiPagination;
}

export interface GeneratedDesignImageUrlResponse {
  readonly design_id: string;
  readonly signed_url: string;
  readonly content_type: AllowedDesignMime;
  readonly expires_in_seconds: number;
  readonly availability_status: PublicationStatus;
}

export interface NormalizedApiError {
  readonly status: number;
  readonly code: string;
  readonly message: string;
  readonly requestId?: string;
  readonly retryAfterMs?: number;
  readonly uncertainNetworkOutcome?: boolean;
}

export interface DesignerStyleOption {
  readonly id: string;
  readonly slug: string;
  readonly name: string;
  readonly description: string;
  readonly category: StyleCategory;
  readonly previewImageSrc: string | null;
  readonly isActive: boolean;
  readonly sortOrder: number;
}

export interface DesignerProjectContext {
  readonly id: string;
  readonly title: string;
  readonly description: string | null;
  readonly status: "draft" | "active" | "archived";
}

export interface DesignerRoomContext {
  readonly id: string;
  readonly projectId: string;
  readonly name: string;
  readonly roomType: RoomType;
  readonly hasOriginalImage: boolean;
  readonly preferredStyleId: string | null;
  readonly budgetMin: string | null;
  readonly budgetMax: string | null;
  readonly currency: DesignerCurrency;
  readonly designNotes: string | null;
  readonly updatedAt: string;
}

export interface DesignerPageData {
  readonly project: DesignerProjectContext;
  readonly room: DesignerRoomContext;
  readonly activeStyles: ReadonlyArray<DesignerStyleOption>;
  readonly historicalSavedStyle: DesignerStyleOption | null;
  readonly stylesLoadError: string | null;
  readonly userPreferredCurrency: DesignerCurrency;
  readonly userPreferredLocale: string;
  readonly consentPolicyVersion: string;
  readonly backendConfigured: boolean;
  readonly initialRoomImage: RoomImageUrlResponse | null;
  readonly initialGenerations: GenerationListResponse | null;
  readonly initialDesigns: GeneratedDesignListResponse | null;
  readonly initialBackendError: string | null;
}

export interface DesignerRoomPickerProject {
  readonly id: string;
  readonly title: string;
  readonly status: "draft" | "active" | "archived";
  readonly rooms: ReadonlyArray<{
    readonly id: string;
    readonly name: string;
    readonly roomType: RoomType;
    readonly hasOriginalImage: boolean;
    readonly updatedAt: string;
  }>;
}

export interface DesignerRoomSelectionData {
  readonly projects: ReadonlyArray<DesignerRoomPickerProject>;
  readonly loadError: string | null;
  readonly backendConfigured: boolean;
}
