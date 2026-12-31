import type { RoomType } from "@/types/designer";

/**
 * Strict TypeScript contracts for the Unified Design-to-Shop Room Workspace.
 * Mirrors `api/app/schemas/room_workspace.py`.
 * Never stores private room photos, tokens, budgets, or authoritative records in browser storage.
 */

export type ModuleHealthState =
  | "ready"
  | "unavailable"
  | "disabled"
  | "not_implemented"
  | "error";

export type JourneyStepStatus =
  | "completed"
  | "in_progress"
  | "available"
  | "unavailable"
  | "not_implemented"
  | "blocked";

export type RoomWorkspaceSectionId =
  | "overview"
  | "room_photo"
  | "ai_designer"
  | "saved_designs"
  | "customize"
  | "furniture_discovery"
  | "budget_planner"
  | "shopping_list";

export interface ModuleAvailabilityState {
  readonly state: ModuleHealthState;
  readonly message: string;
}

export interface WorkspaceRoomSummary {
  readonly project_id: string;
  readonly project_title: string;
  readonly project_status: "draft" | "active" | "archived";
  readonly room_id: string;
  readonly room_name: string;
  readonly room_type: RoomType;
  readonly preferred_style_id: string | null;
  readonly preferred_style_name: string | null;
  readonly budget_min: string | null;
  readonly budget_max: string | null;
  readonly currency: string;
  readonly has_design_notes: boolean;
  readonly updated_at: string;
}

export interface WorkspaceSourceImageSummary {
  readonly has_image: boolean;
  readonly version_id: string | null;
  readonly uploaded_at: string | null;
  readonly availability_status: "available" | "missing" | "unavailable";
}

export interface WorkspaceDesignSummary {
  readonly total_generations: number;
  readonly available_design_count: number;
  readonly latest_design_id: string | null;
  readonly selected_design_id: string | null;
  readonly selected_design_status: string | null;
  readonly has_variations: boolean;
}

export interface WorkspaceCustomizationSummary {
  readonly session_count: number;
  readonly active_session_id: string | null;
  readonly current_revision_id: string | null;
  readonly current_revision_number: number | null;
  readonly revision_count: number;
  readonly can_undo: boolean;
  readonly can_redo: boolean;
  readonly stale_selection_warning: boolean;
  readonly stale_context_reasons: ReadonlyArray<string>;
}

export interface WorkspaceFurnitureDiscoverySummary {
  readonly recognition_status: string | null;
  readonly source_revision_id: string | null;
  readonly recognized_object_count: number;
  readonly matched_object_count: number;
  readonly selected_revision_matches_current: boolean | null;
  readonly outdated_association_count: number;
}

export interface WorkspaceBudgetSummary {
  readonly has_budget_plan: boolean;
  readonly budget_plan_id: string | null;
  readonly currency: string | null;
  readonly total_budget: string | null;
  readonly contingency_amount: string | null;
  readonly projected_total_expenditure: string | null;
  readonly confirmed_actual_expenditure: string | null;
  readonly remaining_budget: string | null;
  readonly item_count: number;
  readonly over_budget: boolean;
  readonly has_unknown_prices: boolean;
}

export interface WorkspaceWishlistSummary {
  readonly wishlist_count: number;
  readonly total_saved_items: number;
  readonly room_linked_items: number;
}

export interface WorkspaceShoppingSummary {
  readonly has_shopping_list: boolean;
  readonly shopping_list_id: string | null;
  readonly currency: string | null;
  readonly total_items: number;
  readonly planned_quantity: number;
  readonly purchased_quantity: number;
  readonly remaining_quantity: number;
  readonly completion_percentage: string | null;
  readonly projected_remaining_cost: string | null;
  readonly confirmed_actual_spend: string | null;
  readonly linked_to_budget_plan: boolean;
  readonly outdated_offer_count: number;
}

export interface WorkspaceActiveJobSummary {
  readonly job_id: string;
  readonly job_type: string;
  readonly status: string;
  readonly created_at: string;
  readonly updated_at: string;
}

export interface WorkspaceJourneyStep {
  readonly id: string;
  readonly step_number: number;
  readonly label: string;
  readonly optional: boolean;
  readonly status: JourneyStepStatus;
  readonly href: string | null;
  readonly reason: string | null;
}

export interface WorkspaceAction {
  readonly id: string;
  readonly label: string;
  readonly description: string;
  readonly enabled: boolean;
  readonly href: string | null;
  readonly reason: string | null;
  readonly requires_confirmation: boolean;
  readonly paid_ai_operation: boolean;
}

export interface RoomWorkspaceSummaryResponse {
  readonly room: WorkspaceRoomSummary;
  readonly source_image: WorkspaceSourceImageSummary | null;
  readonly design_summary: WorkspaceDesignSummary | null;
  readonly customization_summary: WorkspaceCustomizationSummary | null;
  readonly furniture_discovery_summary: WorkspaceFurnitureDiscoverySummary | null;
  readonly budget_summary: WorkspaceBudgetSummary | null;
  readonly wishlist_summary: WorkspaceWishlistSummary | null;
  readonly shopping_summary: WorkspaceShoppingSummary | null;
  readonly active_jobs: ReadonlyArray<WorkspaceActiveJobSummary>;
  readonly journey_steps: ReadonlyArray<WorkspaceJourneyStep>;
  readonly available_actions: ReadonlyArray<WorkspaceAction>;
  readonly module_availability: Readonly<Record<string, ModuleAvailabilityState>>;
  readonly generated_at: string;
  readonly paid_ai_triggered: boolean;
}

export interface RoomWorkspacePageData {
  readonly summary: RoomWorkspaceSummaryResponse;
  readonly backendConnected: boolean;
  readonly liveSummaryUnavailableReason: string | null;
}
