/**
 * Strict TypeScript contracts mirroring `api/app/ai/customization/history.py` (PART 14.6).
 * Never caches private signed image URLs in browser storage or fabricates history records.
 */
import type {
  CustomizationOperationType,
  CustomizationSessionResponse,
  CustomizationSessionStatus,
  DesignRevisionStatus,
  RecognitionRefreshState,
} from "@/types/customization";

export type NavigationEventType =
  | "revision_undone"
  | "revision_redone"
  | "revision_restored";

export interface RevisionHistoryItem {
  readonly id: string;
  readonly customization_session_id: string;
  readonly parent_revision_id: string | null;
  readonly generated_design_id: string;
  readonly edit_request_id: string | null;
  readonly revision_number: number;
  readonly operation_type: CustomizationOperationType | null;
  readonly operation_description: string;
  readonly revision_status: DesignRevisionStatus;
  readonly is_initial_revision: boolean;
  readonly recognition_state: RecognitionRefreshState;
  readonly image_available: boolean;
  readonly geometry_evaluation_status: string;
  readonly edit_quality_status: string;
  readonly eligible_child_ids: ReadonlyArray<string>;
  readonly created_by: string;
  readonly created_at: string;
}

export interface RevisionTreeNode {
  readonly revision: RevisionHistoryItem;
  readonly depth: number;
  readonly child_count: number;
  readonly has_more_children: boolean;
  readonly children: ReadonlyArray<RevisionTreeNode>;
}

export interface RevisionTreeResponse {
  readonly session_id: string;
  readonly current_revision_id: string | null;
  readonly session_version: number;
  readonly root_nodes: ReadonlyArray<RevisionTreeNode>;
  readonly total_nodes: number;
  readonly truncated: boolean;
  readonly paid_ai_triggered: boolean;
}

export interface RevisionNavigationStateResponse {
  readonly session_id: string;
  readonly session_status: CustomizationSessionStatus;
  readonly session_version: number;
  readonly current_revision_id: string | null;
  readonly parent_revision_id: string | null;
  readonly eligible_child_revisions: ReadonlyArray<RevisionHistoryItem>;
  readonly undo_available: boolean;
  readonly redo_available: boolean;
  readonly redo_target_revision_id: string | null;
  readonly redo_ambiguous: boolean;
  readonly paid_ai_triggered: boolean;
}

export interface RevisionNavigationResult {
  readonly session: CustomizationSessionResponse;
  readonly navigation_state: RevisionNavigationStateResponse;
  readonly previous_revision_id: string;
  readonly event_type: NavigationEventType;
  readonly paid_ai_triggered: boolean;
  readonly credits_refunded: boolean;
}

export function isEditableKeyboardTarget(target: EventTarget | null): boolean {
  if (!(target instanceof HTMLElement)) return false;
  const tag = target.tagName.toLowerCase();
  if (tag === "input" || tag === "textarea" || tag === "select") return true;
  if (target.isContentEditable) return true;
  return Boolean(target.closest('[contenteditable="true"]'));
}
