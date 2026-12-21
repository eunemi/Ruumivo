# Design Revision Architecture (`PART 14.1`)

## 1. New Versioned Database Entities
Migration: [20261221000100_room_customization_foundation.sql](file:///home/rudra/Music/arya%20yadav%20project/supabase/migrations/20261221000100_room_customization_foundation.sql) *(NOT executed in this workspace — no live PostgreSQL / `supabase` CLI)*.

| Entity | Purpose | Justification (No Duplication) |
| --- | --- | --- |
| `public.customization_sessions` | Editable workspace anchored to immutable `base_design_id` (`active`/`archived`, OCC `version`) | Distinct from `generated_designs` outputs |
| `public.design_edit_requests` | Versioned typed edit instructions (`cust-op-v1.0.0`, `cust-policy-v1.0.0`, SHA-256 fingerprint, idempotency key) | Reuses `background_jobs` & `ai_usage_records` via nullable FKs |
| `public.design_revisions` | Immutable branching DAG of design revisions (`parent_revision_id`, `revision_number`, `recognition_state`) | Preserves original generated images; supports branching |
| `public.design_revision_events` | Append-only end-user revision lifecycle log (`session_created`, `edit_requested`, `revision_created`, `revision_selected`, `session_archived`) | `admin_audit_logs` is admin-only; `ai_usage_records` is cost-only |

## 2. Composite Integrity, Branching & Concurrency
- Additive composite `UNIQUE` targets on `projects(id, user_id)`, `rooms(id, project_id)`, and `generated_designs(id, room_id, project_id, user_id)` prevent cross-user, cross-project, and cross-room references.
- Composite FKs `fk_cs_current_revision_same_session`, `fk_dr_parent_same_session`, `fk_dr_edit_same_session`, `fk_der_source_revision_same_session`, and `fk_dre_*_same_session` enforce strict same-session membership.
- Triggers block destructive `UPDATE`/`DELETE` on `design_revisions`, identity changes on `customization_sessions`, any mutation on `design_revision_events`, and ancestor cycles (bounded 200-hop walk).
- Advisory-locked RPCs (`SET search_path = ''`, `service_role`-only):
  - `create_customization_session_atomic`: idempotently creates or reuses the active session + initial Revision `1` (`is_initial_revision = true`).
  - `create_design_revision_atomic`: assigns `MAX(revision_number) + 1`, sets `recognition_state = 'refresh_required'`, and advances `current_revision_id` **only** if `current_revision_id = p_parent_revision_id` (stale async edits are preserved without overwriting newer user selections!).
  - `select_customization_current_revision_atomic` & `archive_customization_session_atomic`: enforce optimistic concurrency via `p_expected_version` (`40001` conflict on mismatch).
- RLS enabled on all 4 tables with `SELECT`-only grant for `authenticated` (`auth.uid() = user_id`), zero `anon`/`PUBLIC` access, and zero public customization Storage buckets.
