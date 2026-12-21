# Undo, Redo & Revision Branching (`PART 14.6`)

## Navigation Semantics (Zero AI Credits / Zero Refunds)
- **Undo (`POST /api/v1/customization-sessions/{session_id}/undo`):**
  - Transitions `current_revision_id` to its eligible parent revision under optimistic concurrency (`expected_version`).
  - Records `'revision_undone'` event and stores `(parent_id -> previous_current_id)` in `last_navigation_child_map` so subsequent Redo follows the active path.
  - Disabled at the initial revision or when parent image is unavailable (`400 UNDO_UNAVAILABLE`).
  - Preserves all newer revisions and alternative branches. Does **not** refund previously spent AI credits.
- **Redo (`POST /api/v1/customization-sessions/{session_id}/redo`):**
  - Uses explicit `target_revision_id` (validated against eligible child revisions — else `400 INVALID_REDO_TARGET`), sole eligible child, or active path entry from `last_navigation_child_map`.
  - When multiple eligible child branches exist with no recorded active path, returns `409 REDO_BRANCH_AMBIGUOUS` (`redo_ambiguous=true`) so the user chooses a branch explicitly in `UndoRedoToolbar`.
- **Restore (`PATCH /api/v1/customization-sessions/{session_id}/current-revision`):**
  - Moves `current_revision_id` to any eligible historical revision without duplicating images or invoking AI generation.
- **Branching on Background Completion:**
  - Editing from an earlier revision creates a new child revision under that exact source revision. `advance_current_if_parent_matches=True` ensures concurrent navigation away never gets overwritten by delayed background completions.

## Concurrency & Database Integrity
- `public.navigate_customization_session_revision(...)` (`SECURITY DEFINER`, `SET search_path = ''`, `service_role`-only) locks the session row `FOR UPDATE`, verifies ownership, `status = 'active'`, `version = p_expected_version`, same-session target revision membership, and `revision_status = 'available'`, then atomically increments `version`, updates `last_navigation_child_map`, and appends the audit event.
- Keyboard shortcuts (`Ctrl/Cmd+Z`, `Ctrl/Cmd+Shift+Z`, `Ctrl+Y`) strictly ignore editable elements (`input`, `textarea`, `select`, `contenteditable`).
