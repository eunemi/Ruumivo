import type {
  DesignAvailability,
  GeometryValidationStatus,
  JobStatus,
  WorkflowStage,
} from "@/types/designer";

export type SemanticBadgeTone =
  | "neutral"
  | "primary"
  | "accent"
  | "success"
  | "warning"
  | "error";

export interface StagePresentationMeta {
  readonly stage: WorkflowStage;
  readonly label: string;
  readonly description: string;
  readonly order: number;
}

export const WORKFLOW_STAGE_ORDER: ReadonlyArray<WorkflowStage> = [
  "awaiting_worker",
  "validating_source",
  "analyzing_room",
  "constructing_prompt",
  "generating_image",
  "validating_image",
  "evaluating_geometry",
  "persisting_design",
  "finalizing",
  "completed",
];

export const WORKFLOW_STAGE_META: Readonly<
  Record<WorkflowStage, StagePresentationMeta>
> = {
  awaiting_worker: {
    stage: "awaiting_worker",
    label: "Request queued",
    description: "Waiting for an available background worker to claim the request.",
    order: 0,
  },
  validating_source: {
    stage: "validating_source",
    label: "Validating room photograph",
    description: "Verifying room ownership and the pinned source photograph revision.",
    order: 1,
  },
  analyzing_room: {
    stage: "analyzing_room",
    label: "Understanding your room",
    description: "Reviewing room structure, lighting, and existing features.",
    order: 2,
  },
  constructing_prompt: {
    stage: "constructing_prompt",
    label: "Planning your interior",
    description: "Building your interior design direction with preservation rules.",
    order: 3,
  },
  generating_image: {
    stage: "generating_image",
    label: "Creating your design",
    description: "Generating your interior design concept from the room photograph.",
    order: 4,
  },
  validating_image: {
    stage: "validating_image",
    label: "Validating generated image",
    description: "Checking image format, resolution, and technical quality.",
    order: 5,
  },
  evaluating_geometry: {
    stage: "evaluating_geometry",
    label: "Checking architectural consistency",
    description: "Evaluating visual structural consistency against your original room.",
    order: 6,
  },
  persisting_design: {
    stage: "persisting_design",
    label: "Saving your design",
    description: "Storing your concept securely in private storage.",
    order: 7,
  },
  finalizing: {
    stage: "finalizing",
    label: "Finalizing",
    description: "Updating final availability and generation records.",
    order: 8,
  },
  completed: {
    stage: "completed",
    label: "Completed",
    description: "Workflow finished.",
    order: 9,
  },
};

export const GROUP_STATUS_META: Readonly<
  Record<
    string,
    { readonly label: string; readonly variant: SemanticBadgeTone }
  >
> = {
  queued: { label: "Queued", variant: "neutral" },
  running: { label: "Generating", variant: "primary" },
  completed: { label: "All Concepts Ready", variant: "success" },
  partially_completed: { label: "Partially Completed", variant: "warning" },
  failed: { label: "Failed", variant: "error" },
  cancelled: { label: "Cancelled", variant: "neutral" },
  reconciliation_required: { label: "Reconciliation Required", variant: "warning" },
};

export const VARIATION_EXECUTION_STATUS_META: Readonly<
  Record<
    string,
    { readonly label: string; readonly variant: SemanticBadgeTone }
  >
> = {
  queued: { label: "Queued", variant: "neutral" },
  running: { label: "In Progress", variant: "primary" },
  succeeded: { label: "Executed", variant: "success" },
  failed: { label: "Failed", variant: "error" },
  cancelled: { label: "Cancelled", variant: "neutral" },
};

export const JOB_STATUS_META: Readonly<
  Record<
    JobStatus,
    { readonly label: string; readonly variant: SemanticBadgeTone }
  >
> = {
  queued: { label: "Queued", variant: "neutral" },
  running: { label: "In Progress", variant: "primary" },
  retrying: { label: "Retrying", variant: "warning" },
  succeeded: { label: "Completed", variant: "success" },
  failed: { label: "Failed", variant: "error" },
  cancelled: { label: "Cancelled", variant: "neutral" },
};

export const DESIGN_AVAILABILITY_META: Readonly<
  Record<
    DesignAvailability,
    {
      readonly label: string;
      readonly variant: SemanticBadgeTone;
      readonly description: string;
    }
  >
> = {
  none: {
    label: "No Output",
    variant: "neutral",
    description: "No generated design is attached to this request.",
  },
  pending: {
    label: "Pending",
    variant: "neutral",
    description: "Design processing has not finished yet.",
  },
  available: {
    label: "Available",
    variant: "success",
    description: "Ready to view privately.",
  },
  review_required: {
    label: "Review Required",
    variant: "warning",
    description:
      "Some architectural features could not be verified confidently. This output is held privately for review.",
  },
  rejected: {
    label: "Rejected",
    variant: "error",
    description:
      "This generated output did not satisfy structural or technical validation policy and is not displayed.",
  },
  unavailable: {
    label: "Unavailable",
    variant: "warning",
    description: "The generated design could not be retrieved or saved.",
  },
};

export const GEOMETRY_STATUS_META: Readonly<
  Record<
    string,
    {
      readonly label: string;
      readonly variant: SemanticBadgeTone;
      readonly description: string;
    }
  >
> = {
  accepted: {
    label: "Accepted",
    variant: "success",
    description:
      "Design passed the configured visual structural consistency checks. Exact physical dimensions are not verified.",
  },
  review_required: {
    label: "Review Required",
    variant: "warning",
    description:
      "Some architectural features could not be verified confidently.",
  },
  rejected: {
    label: "Rejected",
    variant: "error",
    description:
      "The generated design did not satisfy the configured structural consistency policy.",
  },
  not_evaluated: {
    label: "Not Evaluated",
    variant: "neutral",
    description: "Structural comparison has not been completed yet.",
  },
};

export function getGeometryStatusPresentation(
  status: GeometryValidationStatus | null | undefined,
) {
  if (!status) {
    return GEOMETRY_STATUS_META.not_evaluated;
  }
  return GEOMETRY_STATUS_META[status] ?? GEOMETRY_STATUS_META.not_evaluated;
}

export interface DesignerErrorPresentation {
  readonly title: string;
  readonly message: string;
  readonly blockAutoRetry: boolean;
}

const KNOWN_ERROR_PRESENTATIONS: Readonly<
  Record<string, DesignerErrorPresentation>
> = {
  BACKEND_UNCONFIGURED: {
    title: "AI Backend Not Connected",
    message:
      "The Ruumivo generation API is not configured in this environment yet. You can review your room details while backend setup is pending.",
    blockAutoRetry: true,
  },
  AI_DISABLED: {
    title: "AI Generation Unavailable",
    message:
      "AI design generation is currently paused by platform safety controls. No request was submitted and no charge was incurred.",
    blockAutoRetry: true,
  },
  GENERATION_NOT_ALLOWED: {
    title: "Generation Not Permitted",
    message:
      "AI generation is not permitted for this project or environment right now (for example, archived projects are read-only).",
    blockAutoRetry: true,
  },
  ROOM_IMAGE_REQUIRED: {
    title: "Room Photograph Required",
    message:
      "Upload a room photograph before submitting a design generation request.",
    blockAutoRetry: true,
  },
  SOURCE_IMAGE_CHANGED: {
    title: "Room Photograph Changed",
    message:
      "The room photograph was updated or removed before processing completed. Refresh the workspace to confirm the active photograph.",
    blockAutoRetry: true,
  },
  CONSENT_REQUIRED: {
    title: "AI Processing Consent Required",
    message:
      "Review and confirm the required AI photograph processing consent before generating a design.",
    blockAutoRetry: true,
  },
  ROOM_ANALYSIS_UNSUITABLE: {
    title: "Photograph Unsuitable for Redesign",
    message:
      "The uploaded photograph could not be analyzed reliably. Try uploading a brighter, clearer interior photo.",
    blockAutoRetry: false,
  },
  DESIGN_PREFERENCE_CONFLICT: {
    title: "Conflicting Design Preferences",
    message:
      "One or more preferences conflict with preservation rules or validation limits. Adjust your inputs and try again.",
    blockAutoRetry: true,
  },
  GENERATION_LIMIT_REACHED: {
    title: "Active Generation Limit Reached",
    message:
      "You already have the maximum number of concurrent generations in progress. Wait for an active request to complete.",
    blockAutoRetry: true,
  },
  AI_BUDGET_EXCEEDED: {
    title: "Spending Authorization Unavailable",
    message:
      "AI generation spending authorization is unavailable or exhausted for this environment. No additional generation was started.",
    blockAutoRetry: true,
  },
  IDEMPOTENCY_CONFLICT: {
    title: "Submission Conflict",
    message:
      "This submission key was already used with different preferences. Review your configuration before submitting again.",
    blockAutoRetry: true,
  },
  AI_PROVIDER_UNAVAILABLE: {
    title: "AI Service Temporarily Unavailable",
    message:
      "The AI design provider could not complete this request. Try again later when service resumes.",
    blockAutoRetry: false,
  },
  AI_OUTCOME_UNKNOWN: {
    title: "Outcome Requires Reconciliation",
    message:
      "The external AI provider did not return a definitive result. To prevent duplicate charges, do not automatically resubmit this request until it is reconciled.",
    blockAutoRetry: true,
  },
  IMAGE_VALIDATION_FAILED: {
    title: "Output Validation Failed",
    message:
      "The generated image did not pass technical or safety verification and cannot be shown.",
    blockAutoRetry: false,
  },
  GEOMETRY_REJECTED: {
    title: "Architectural Preservation Check Failed",
    message:
      "The generated output altered protected architectural features and was rejected by policy.",
    blockAutoRetry: false,
  },
  DESIGN_PERSISTENCE_FAILED: {
    title: "Could Not Save Generated Design",
    message:
      "The system could not safely persist the generated image to private storage.",
    blockAutoRetry: true,
  },
  GENERATION_CANCELLED: {
    title: "Generation Cancelled",
    message: "This generation request was cancelled before completion.",
    blockAutoRetry: false,
  },
  worker_lease_expired: {
    title: "Processing Interrupted",
    message:
      "The background worker lease expired before completion. The request was stopped safely without automatic billable retry.",
    blockAutoRetry: true,
  },
  stale_worker_lease: {
    title: "Processing Ownership Changed",
    message:
      "Background execution stopped safely because job ownership changed during processing.",
    blockAutoRetry: true,
  },
  unexpected_worker_error: {
    title: "Generation Error",
    message:
      "An unexpected error interrupted this generation. Review history before starting a new request.",
    blockAutoRetry: true,
  },
  UNAUTHORIZED: {
    title: "Session Expired",
    message: "Your session expired. Sign in again to continue.",
    blockAutoRetry: true,
  },
  FORBIDDEN: {
    title: "Access Denied",
    message: "You do not have permission to perform this action.",
    blockAutoRetry: true,
  },
  invalid_interior_style: {
    title: "Interior Style Unavailable",
    message:
      "The selected interior style is missing or inactive. Choose an active style.",
    blockAutoRetry: true,
  },
  room_image_not_found: {
    title: "No Room Photograph Found",
    message: "No uploaded room photograph is currently attached to this room.",
    blockAutoRetry: true,
  },
  image_state_conflict: {
    title: "Photograph Updated Elsewhere",
    message:
      "This room photograph changed concurrently. Refresh to see the latest version.",
    blockAutoRetry: true,
  },
  image_too_large: {
    title: "File Too Large",
    message: "Room photographs must be 15 MiB or smaller.",
    blockAutoRetry: true,
  },
  unsupported_image_format: {
    title: "Unsupported Image Format",
    message: "Upload a valid JPEG, PNG, or WebP room photograph.",
    blockAutoRetry: true,
  },
  invalid_image_content: {
    title: "Unreadable Image File",
    message: "The uploaded file appears corrupted or unsupported.",
    blockAutoRetry: true,
  },
  invalid_image_dimensions: {
    title: "Image Dimensions Out of Range",
    message: "Upload a room photo between 256 px and 8192 px per side.",
    blockAutoRetry: true,
  },
  project_state_conflict: {
    title: "Project Is Archived",
    message: "Archived projects are read-only and cannot be modified.",
    blockAutoRetry: true,
  },
};

export function getDesignerErrorPresentation(
  code: string | null | undefined,
  fallbackMessage?: string,
): DesignerErrorPresentation {
  if (code) {
    const known = KNOWN_ERROR_PRESENTATIONS[code];
    if (known) {
      return known;
    }
  }
  return {
    title: "Something Went Wrong",
    message:
      fallbackMessage ??
      "We could not complete this request right now. Please check your connection and try again.",
    blockAutoRetry: true,
  };
}
