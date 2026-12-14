# Ruumivo — Project Management API Architecture & Contract

> **Status:** **Code & Deterministic Security/Lifecycle Tests Complete (`CONDITIONAL PASS`) — Live Hosted Supabase Runtime Verification Pending.**
> All 7 authenticated project endpoints (`/api/v1/projects*`), layered `service`/`repository` architecture, lifecycle validation, offset pagination, safe literal `ILIKE` search, atomic SQL `public.delete_empty_project` migration (`supabase/migrations/20261214000100_safe_project_deletion.sql`), OpenAPI documentation, and `55/55` offline backend tests are implemented and passing locally. Execution against a live Supabase PostgreSQL instance remains **pending** environment setup (`api/.env` and applied `supabase/migrations/`).

---

## 1. Architecture & Layer Separation

```text
api/app/api/v1/endpoints/projects.py  ──► HTTP routing, Query/Path validation, auth & Cache-Control: private, no-store
          │
          ▼
api/app/services/projects.py          ──► Business rules, lifecycle matrix, concurrency conflict handling, privacy-safe logs
          │
          ▼
api/app/repositories/projects.py      ──► User-scoped AsyncClient PostgREST queries, escaped ILIKE, RPC calls, error mapping
          │
          ▼
Supabase PostgreSQL (`public.projects`)  ──► RLS (`(SELECT auth.uid()) = user_id`), column grants, triggers & atomic delete RPC
```

- **Authentication & RLS:** Every endpoint uses `get_current_user` (`HTTPBearer`) + per-request `get_user_supabase_client` (`Authorization: Bearer <verified_jwt>`). Requests never accept client-supplied `user_id` or bypass RLS with `service_role`.
- **Database Schema Alignment (`public.projects`):** Uses existing columns `id`, `user_id`, `title` (trimmed `1..120` chars), `description` (nullable, `<= 2000` chars), `status` (`draft | active | archived`), `created_at`, `updated_at` (`trg_projects_set_updated_at`).

---

## 2. Endpoints Reference

All routes require `Authorization: Bearer <supabase_access_token>` and return `Cache-Control: private, no-store`, `Pragma: no-cache`, and `X-Request-ID`.

| Method & Path | Success | Purpose | Key Conflict / Error Behaviors |
| --- | --- | --- | --- |
| `POST /api/v1/projects` | `201` | Creates a new project in `draft` status owned by caller | `422` on blank/long title, long description, `user_id`, or unknown fields (`extra="forbid"`) |
| `GET /api/v1/projects` | `200` | Lists caller projects with filters, sort, and pagination | `422` on invalid `page`, `limit > 100`, `status`, `sort_by`, or `sort_order` |
| `GET /api/v1/projects/{project_id}` | `200` | Retrieves permitted fields for one caller project | `404 project_not_found` when missing or owned by another user; `422` on invalid UUID |
| `PATCH /api/v1/projects/{project_id}` | `200` | Partially updates `title`, `description`, and/or `status` | `422` on empty `{}`, `title: null`, `status: null`, `user_id`; `409` on archived edit or invalid transition |
| `POST /api/v1/projects/{project_id}/archive` | `200` | Transitions `draft` or `active` -> `archived`; preserves rooms | Idempotent (`200`) if already `archived`; `404` if missing or another user's |
| `POST /api/v1/projects/{project_id}/restore` | `200` | Restores `archived` -> `active` preserving rooms | `409 project_state_conflict` if project is `draft` or `active`; `404` if inaccessible |
| `DELETE /api/v1/projects/{project_id}` | `204` | Atomically deletes empty project via `delete_empty_project` | `409 project_has_dependencies` if rooms exist (recommends archiving); `404` if inaccessible |

---

## 3. Request & Response Examples

### Create Project (`POST /api/v1/projects` -> `201 Created`)
```json
// Request
{
  "title": "My Living Room Makeover",
  "description": "A warm Modern Indian living room redesign."
}

// Response
{
  "id": "3fa85f64-5717-4562-b3fc-2c963f66afa6",
  "user_id": "11111111-1111-4111-8111-111111111111",
  "title": "My Living Room Makeover",
  "description": "A warm Modern Indian living room redesign.",
  "status": "draft",
  "created_at": "2026-12-14T10:00:01Z",
  "updated_at": "2026-12-14T10:00:01Z"
}
```

### Partial Update Distinction (`PATCH /api/v1/projects/{project_id}`)
- **Omitted `description`:** Keeps existing DB `description` unchanged (`"description" not in model_fields_set`).
- **Explicit `"description": null`:** Clears DB `description` to SQL `NULL`.
- **Forbidden `null` fields:** `"title": null` and `"status": null` are rejected (`422`), matching SQL `NOT NULL` constraints.
- **Mass-assignment resistance:** `ConfigDict(extra="forbid")` rejects `id`, `user_id`, `created_at`, `updated_at`, or privileged fields (`422`).

---

## 4. Project Lifecycle & Concurrency Strategy

```text
[draft] ──(PATCH status="active")──► [active]
   │                                    │
   └──(PATCH or POST /archive)──────────┴──► [archived] ──(POST /restore)──► [active]
```

- **Archived Read-Only Rule:** Ordinary `PATCH` requests targeting an `archived` project fail with `409 project_state_conflict`. Callers must restore first via `POST /api/v1/projects/{id}/restore`.
- **Restore Destination Decision:** Because `public.projects` stores only the current `status` without historical status columns, `POST /restore` deterministically transitions `archived` -> `active`.
- **No Premature AI Statuses:** Generation statuses (`generating`, `completed`, `failed`) remain deferred to future `redesign_jobs` entities.
- **Optimistic Conditional `UPDATE`:** Updates filter simultaneously by `id`, `user_id`, and expected prior `status` in PostgreSQL so concurrent lifecycle changes return `409 project_state_conflict` instead of overwriting newer state.
- **Repeated Archive Calls:** Calling `POST /archive` on an already `archived` project safely returns `200 OK` with the existing project while leaving rooms untouched.

---

## 5. Pagination, Filtering & Title Search

- **Query Parameters (`GET /api/v1/projects`):**
  - `page` (`1..10000`, default `1`), `limit` (`1..100`, default `20`)
  - `status` (`draft | active | archived`, optional)
  - `search` (max `120` chars, optional)
  - `sort_by` (`updated_at` | `created_at` | `title`, default `updated_at`)
  - `sort_order` (`asc` | `desc`, default `desc`)
- **Deterministic Ordering:** Primary sort column plus secondary `.order("id", desc=...)` prevents duplicate/skipped rows across page boundaries when timestamps or titles tie.
- **Count Accuracy & Out-of-Range Pages:** Counts (`CountMethod.exact`) apply identical caller/status/search filters; requesting `page > total_pages` returns `200 OK` with `items: []` and real `total`/`total_pages`/`has_previous` values (handling both PostgREST `?offset=&limit=` empty slices and legacy `416 PGRST103`).
- **Title Search Behavior & Limitations:** `escape_ilike_pattern` escapes `\`, `%`, and `_` before wrapping `%{escaped}%` inside `.ilike("title", ...)`, ensuring literal substring searches (`"100%"`, `"room_1"`) without raw SQL interpolation. Search applies to `title` only (not descriptions/rooms) and performs case-insensitive `ILIKE` matching using existing user-scoped indexes (`idx_projects_user_id_updated_at`, `idx_projects_user_id_status`).
- **Pagination Strategy:** Uses offset pagination for MVP simplicity; cursor-based pagination can be introduced in later phases if project lists grow substantially per user.

---

## 6. Atomic Empty-Project Deletion Safety

Because `supabase/migrations/20261210000100_initial_schema.sql` defines `rooms.project_id REFERENCES public.projects(id) ON DELETE CASCADE`, an application-level `SELECT COUNT(*) FROM rooms` followed by `DELETE FROM projects` would have a race window against concurrent room inserts, silently cascade-deleting rooms and orphaning private Storage files.

Forward migration [supabase/migrations/20261214000100_safe_project_deletion.sql](../supabase/migrations/20261214000100_safe_project_deletion.sql) resolves this cleanly:
1. Adds `public.delete_empty_project(p_project_id UUID) RETURNS TEXT` as `SECURITY INVOKER` (`SET search_path = ''`, granted strictly to `authenticated`).
2. Locks the caller's row via `SELECT ... FROM public.projects WHERE id = p_project_id AND user_id = (SELECT auth.uid()) FOR UPDATE`. Because child `INSERT INTO public.rooms` requires a `FOR KEY SHARE` FK lock on the parent row, PostgreSQL serializes concurrent room creation cleanly in the same transaction.
3. Checks `EXISTS (SELECT 1 FROM public.rooms WHERE project_id = p_project_id)` -> returns `'has_dependencies'` -> API responds `409 project_has_dependencies` recommending archiving (`POST /archive`).
4. Otherwise deletes the row and returns `'deleted'` -> API responds `204 No Content`.
5. If the RPC function is absent (`PGRST202` before migrations run), the repository **fails safe** (`409 project_state_conflict`) instead of issuing a bare `DELETE`.
6. **Future Cascade Lifecycle (Deferred):** Deleting non-empty projects (purging rooms, redesigns, and Storage buckets `room-uploads`/`redesign-outputs`) will be implemented in a dedicated storage/worker lifecycle phase.

---

## 7. Error Codes & Privacy Logging

- `404 project_not_found` — Missing UUID or project owned by another user (non-enumerating).
- `409 project_state_conflict` — Invalid lifecycle transition, edit of archived project, concurrent modification conflict, or missing safe-delete RPC.
- `409 project_has_dependencies` — Project has associated rooms; archive recommended instead.
- `422 validation_error` / `invalid_project_status` / `project_validation_error` — Schema/query/UUID/database check validation failures (raw submitted input omitted).
- `503 database_service_unavailable` — Upstream PostgREST timeout or internal DB error (sanitized; zero raw SQL or credentials exposed).
- **Logging Hygiene:** Logs record non-sensitive lifecycle events (`project_id`, `status`) with `request_id` correlation; never log tokens, cookies, project `title`, `description`, or notes.

---

## 8. Future Frontend Integration Contract & Verification Status

- Future Next.js authenticated pages/actions will invoke `/api/v1/projects*` strictly with `Authorization: Bearer <supabase_access_token>` (CORS allowlisted, HTTPS in production). No Next.js project pages or modals are modified or added yet.
- **Verified Offline (`55/55` tests passing via `unittest` + `MockProjectsSupabaseBackend`):** Covers CRUD, `422`/`404`/`409`/`503`, wildcard escaping, deterministic pagination/sorting, idempotent archive, restore, race-safe delete, anonymous & cross-user IDOR blocking, concurrency isolation, and OpenAPI docs.
- **Pending Live Runtime Verification:** Requires configured `api/.env`, applied `supabase/migrations/` (including `20261214000100_safe_project_deletion.sql`), live execution of `supabase/tests/rls_verification.sql` & `supabase/tests/project_deletion_verification.sql`, and multi-user HTTP integration tests against live Supabase PostgreSQL.
