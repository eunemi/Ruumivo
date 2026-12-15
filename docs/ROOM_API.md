# Ruumivo Room Management API (`docs/ROOM_API.md`)

> **Status:** Implemented in `api/` (`CONDITIONAL PASS` — unit/security tests verified offline with PostgREST/JWKS mocks; live Supabase PostgreSQL trigger/RPC verification via `20261215000100_room_integrity_and_safe_ops.sql` remains pending hosted DB execution). Room photo uploads, EXIF stripping, Storage buckets, AI redesign generation, and Next.js frontend integration remain **deferred** to later milestones.

---

## 1. Endpoints Overview (`/api/v1/projects/{project_id}/rooms*`)

All routes require a verified user JWT (`Authorization: Bearer <supabase_access_token>`), enforce PostgreSQL Row Level Security via parent project ownership (`projects.user_id = auth.uid()`), return `Cache-Control: private, no-store`, and scope queries strictly to `project_id`.

| Method | Path | Success | Purpose |
| :--- | :--- | :--- | :--- |
| `POST` | `/api/v1/projects/{project_id}/rooms` | `201 Created` | Create a room inside an owned `draft` or `active` project |
| `GET` | `/api/v1/projects/{project_id}/rooms` | `200 OK` | List paginated, filtered, sorted rooms in an owned project (`draft`, `active`, or `archived`) |
| `GET` | `/api/v1/projects/{project_id}/rooms/{room_id}` | `200 OK` | Fetch one room belonging to an owned project (`404` on missing, foreign user, or mismatched parent project) |
| `PATCH` | `/api/v1/projects/{project_id}/rooms/{room_id}` | `200 OK` | Partially update room attributes while preserving omitted fields and allowing `null` clears on nullable fields |
| `DELETE` | `/api/v1/projects/{project_id}/rooms/{room_id}` | `204 No Content` | Atomically delete an eligible room (`original_image_path IS NULL`) in a non-archived project |

---

## 2. Schema, Validation & Precision Rules

### 2.1 Permitted Request Fields (`extra="forbid"`)
| Field | Nullable | Constraints |
| :--- | :--- | :--- |
| `name` | No | String trimmed (`1..120` chars), NUL (`\x00`) rejected, Unicode supported |
| `room_type` | No | `living_room`, `bedroom`, `kitchen`, `dining_room`, `home_office`, `bathroom`, `balcony`, `other` |
| `preferred_style_id` | Yes | Valid UUID referencing an active `public.interior_styles` row (`is_active = true`) |
| `budget_min` | Yes | Fixed-point `Decimal` (`NUMERIC(12, 2)`): `0 <= value <= 9999999999.99`, max 2 decimal places |
| `budget_max` | Yes | Fixed-point `Decimal` (`NUMERIC(12, 2)`): `0 <= value <= 9999999999.99`, max 2 decimal places |
| `currency` | No | `INR` (default on `POST`), `USD`, `EUR`, `GBP`, `AED`, `SGD` |
| `design_notes` | Yes | String trimmed (`<= 2000` chars; whitespace-only normalized to `null`), NUL (`\x00`) rejected |

- **Server-Owned Fields Rejected (`422`):** `id`, `project_id`, `user_id`, `original_image_path`, `created_at`, `updated_at`, and any unknown properties.
- **Partial `PATCH` Semantics:**
  - Empty JSON body `{}` is rejected (`422`).
  - Explicit `null` on non-nullable fields (`name`, `room_type`, `currency`) is rejected (`422`).
  - Explicit `null` on nullable fields (`preferred_style_id`, `budget_min`, `budget_max`, `design_notes`) clears them cleanly.
  - Budget range (`budget_max >= budget_min`) is evaluated against the **merged** `(effective_budget_min, effective_budget_max)` state using `decimal.Decimal` — never binary `float` arithmetic. Non-finite (`NaN`, `Infinity`), boolean, or `> 2` decimal place inputs fail with `422`.
  - **Historical Style Preservation:** If an existing room references an interior style later marked `is_active = false`, unrelated updates or re-submitting that unchanged UUID preserve it without failure; assigning a *new* `preferred_style_id` requires `is_active = true` (`422 invalid_interior_style` otherwise).

---

## 3. Listing Query Parameters (`GET /api/v1/projects/{project_id}/rooms`)

| Query Param | Default | Constraints |
| :--- | :--- | :--- |
| `page` | `1` | Integer `1..10000` |
| `limit` | `20` | Integer `1..100` |
| `room_type` | `None` | Validated `RoomType` filter (`422` for unsupported values) |
| `sort_by` | `updated_at` | Allowlisted column: `updated_at`, `created_at`, or `name` (secondary tie-breaker `id`) |
| `sort_order` | `desc` | `asc` or `desc` |

Returns `RoomListResponse` (`items`, `pagination` reusing `ProjectPagination` counters and flags). Out-of-range `page` offsets hitting PostgREST `PGRST103` fall back safely to an accurate `total` count with `items: []`.

---

## 4. Database Lifecycle Integrity & Atomic Safe Deletion

Versioned forward-only migration [supabase/migrations/20261215000100_room_integrity_and_safe_ops.sql](../supabase/migrations/20261215000100_room_integrity_and_safe_ops.sql) strengthens `public.rooms` in PostgreSQL alongside service checks:

1. **Lifecycle & Immutability Trigger (`public.enforce_room_project_lifecycle`):**
   - Rejects changing `rooms.project_id` across projects (`ERRCODE = '23514'`).
   - Locks the parent `public.projects` row (`SELECT status ... FOR SHARE`) and rejects room `INSERT`, `UPDATE`, or direct `DELETE` while parent project `status = 'archived'` (`ERRCODE = '55000'`, mapped to HTTP `409 project_state_conflict`), closing concurrent archival race windows.
   - Triggered deletes wait properly on project archival state while preserving cascade cleanup when deleting an empty project via `delete_empty_project`.
2. **Atomic Safe Room Deletion (`public.delete_eligible_room(p_project_id UUID, p_room_id UUID)`):**
   - `SECURITY INVOKER` with `SET search_path = ''`, granted strictly to `authenticated`.
   - Locks parent `projects` (`FOR SHARE`) and target `rooms` (`FOR UPDATE`) under caller RLS:
     - Returns `'not_found'` if missing, owned by another user, or mismatched `project_id` -> `404` (`project_not_found` or `room_not_found`).
     - Returns `'project_archived'` if parent project is archived -> `409 project_state_conflict`.
     - Returns `'has_dependencies'` if `original_image_path IS NOT NULL` -> `409 room_has_dependencies`.
     - Deletes the room cleanly and returns `'deleted'` -> `204 No Content`.
   - Missing RPC (`PGRST202`) fails closed with HTTP `503 database_service_unavailable` rather than falling back to unsafe bare deletion.

---

## 5. Error Envelope Reference

| HTTP | `error.code` | Condition |
| :--- | :--- | :--- |
| `401` | `auth_required`, `access_token_expired`, `invalid_access_token` | Missing, expired, malformed, or `anon`/privileged token |
| `403` | `access_forbidden` | Verified JWT without `role == "authenticated"` |
| `404` | `project_not_found`, `room_not_found` | Parent project or room missing, foreign tenant, or wrong parent project |
| `409` | `project_state_conflict` | Write/delete attempted on an `archived` project (service check or concurrent DB trigger `55000`) |
| `409` | `room_has_dependencies` | Room has `original_image_path IS NOT NULL` (or concurrent upload before delete RPC) |
| `422` | `invalid_interior_style` | Non-existent or inactive `preferred_style_id` selected on create or reassignment |
| `422` | `invalid_budget_range` | Combined `budget_max < budget_min` during partial update |
| `422` | `invalid_room_type` | Unsupported room category |
| `422` | `validation_error` | FastAPI/Pydantic path, query, decimal precision/bounds, or forbidden field failures |
| `503` | `auth_service_unavailable`, `database_service_unavailable` | Supabase JWKS, PostgREST transport failure, or unapplied SQL RPC migration (`PGRST202`) |

---

## 6. Deferred Future Work
- Room image upload, EXIF stripping, signed preview URLs (`300s`), and atomic replacement/removal endpoints are now implemented separately via `room-originals` — see [docs/ROOM_IMAGE_API.md](./ROOM_IMAGE_API.md) (`20261215000200_room_originals_storage.sql` also locks `original_image_path` against direct client `UPDATE`s).
- AI redesign job orchestration & `redesigns` table endpoints (`Phase 3`)
- Furniture matching and frontend `/studio` & `/projects/[id]` integration
