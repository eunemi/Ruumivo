# Ruumivo — Asynchronous AI Generation & Design Retrieval APIs (`PART 12.8`)

> **Status:** **Implemented & Verified Offline (`CONDITIONAL PASS` — Production AI Disabled)**
> All 7 authenticated routes are mounted under `/api/v1` with `Cache-Control: private, no-store` and strict Pydantic `extra="forbid"` schemas. Live generation stays **disabled by default** (`AI_ENABLED=false`, `AI_GENERATION_ENABLED=false`, `AI_WORKFLOW_ENABLED=false`, `AI_GENERATION_EMERGENCY_DISABLE=true`) until stakeholder approval, Supabase live migration verification, and durable spending authorizations are provisioned.

---

## 1. Endpoint Inventory

| Method | Path | Status | Purpose |
|---|---|---|---|
| `POST` | `/api/v1/projects/{project_id}/rooms/{room_id}/generations` | `202 Accepted` | Preflight + durable atomic submission + best-effort Redis dispatch |
| `GET` | `/api/v1/projects/{project_id}/rooms/{room_id}/generations` | `200 OK` | Paginated owner-scoped generation history (`page`, `limit`, `status`, `sort_order`) |
| `GET` | `/api/v1/projects/{project_id}/rooms/{room_id}/generations/{generation_id}` | `200 OK` | Combined durable job status, workflow stage, progress, availability & safe error |
| `POST` | `/api/v1/projects/{project_id}/rooms/{room_id}/generations/{generation_id}/cancel` | `200 OK` | Immediate queued cancel or cooperative running cancellation request |
| `GET` | `/api/v1/projects/{project_id}/rooms/{room_id}/designs` | `200 OK` | Paginated list of publishable (`available`) generated designs for a room |
| `GET` | `/api/v1/projects/{project_id}/rooms/{room_id}/designs/{design_id}` | `200 OK` | Detailed user-safe metadata for one publishable design |
| `GET` | `/api/v1/projects/{project_id}/rooms/{room_id}/designs/{design_id}/image` | `200 OK` | On-demand short-TTL signed download URL (`300s` default, bounded `30..3600s`) |

Existing job endpoints (`GET /api/v1/jobs/{job_id}`, `POST /api/v1/jobs/{job_id}/cancel`) remain reused without duplicating authoritative job state.

---

## 2. Authentication & Security Controls
- Every route requires `Authorization: Bearer <supabase-jwt>` validated via `get_current_user` and executes user-scoped reads through `get_user_supabase_client` (PostgreSQL RLS).
- Cross-user, missing, or mismatched `(project_id, room_id, generation_id/design_id)` resources return HTTP `404`.
- All responses emit `Cache-Control: private, no-store` and `Pragma: no-cache`.
- `POST /generations` explicitly rejects unknown/privileged fields (`user_id`, `provider`, `model`, `storage_path`, `image_url`, `prompt`, `task_name`, `api_key`) via `extra="forbid"` (`422`).
- Public sharing endpoints do **not** exist in this phase.

---

## 3. Generation Submission & Preference Precedence

### Request (`GenerationSubmitRequest` + `Idempotency-Key` header)
- Header: `Idempotency-Key` (4–128 non-control characters; optional body `idempotency_key` accepted only if identical when both supplied).
- Optional overrides: `interior_style_id`, `color_palette`, `budget_min`, `budget_max`, `currency`, `redesign_intensity` (`light_refresh` / `balanced_makeover` / `complete_restyle`), `items_to_preserve`, `items_to_replace`, `design_notes`.
- Required consent flags: `consent_confirmed: true` and `consent_policy_version` matching `AI_CONSENT_POLICY_VERSION` (default `dpdp-v1`).
- **Precedence:** Explicit request override -> saved `public.rooms` preference column -> schema default.
- Output count is fixed at **`1`** per request in `PART 12.8`.

### Response (`202 Accepted` — `GenerationSubmitResponse`)
```json
{
  "generation_id": "uuid",
  "job_id": "uuid",
  "status": "queued",
  "stage": "awaiting_worker",
  "dispatch_state": "enqueued",
  "created_at": "2026-12-19T00:00:00Z",
  "status_url": "/api/v1/projects/{project_id}/rooms/{room_id}/generations/{generation_id}"
}
```
If Redis is unavailable during submission, the request remains **durably persisted** in PostgreSQL (`background_jobs.enqueue_state = 'dispatch_failed'` or `'pending_enqueue'`) and `202` reflects the actual `dispatch_state` rather than losing the request.

### Idempotency Semantics
- Scoped per `(user_id, idempotency_key)` and bound to canonical SHA-256 `request_fingerprint`.
- Identical replay returns `202` with the existing `generation_id`/`job_id` (and safely retries Redis dispatch if still `pending_enqueue`/`dispatch_failed`).
- Reusing a key with modified preferences/style/revision returns `409 Conflict` (`IDEMPOTENCY_CONFLICT`).

---

## 4. Status, History, Cancellation & Design Retrieval

### Status & Progress (`GenerationStatusResponse`)
- `status`: authoritative `public.background_jobs.status` (`queued`, `running`, `retrying`, `succeeded`, `failed`, `cancelled`).
- `current_stage`: `awaiting_worker`, `validating_source`, `analyzing_room`, `constructing_prompt`, `generating_image`, `validating_image`, `evaluating_geometry`, `persisting_design`, `finalizing`, `completed`.
- `progress` / `progress_type`: `application_stage_estimate` (monotonic milestone estimates; `100` only at terminal `completed`). Never fabricates vendor percentages.
- `design_availability`: `none`, `pending`, `available`, `review_required`, `rejected`, `unavailable`.
- `outcome_uncertain`: `true` if a billable external provider call timed out or crashed without definitive confirmation.

### Cancellation (`POST .../cancel`)
- Queued/retrying requests transition atomically to `cancelled` and trigger Redis handle removal.
- Running requests set `cancellation_requested=true`; workers check cancellation between every stage, stop subsequent billable operations, preserve already-executed usage records, and never claim instant external cancellation or guaranteed refunds.

### Generated Designs & Signed URLs
- `GET .../designs` and `GET .../designs/{design_id}` expose **only** `publication_status = 'available'` and `deleted_at IS NULL` rows (never `rejected`, `pending_storage`, `private_review`, or `deleted`).
- `GET .../designs/{design_id}/image` verifies user identity, project ownership, room membership, publication state, and storage object existence before minting a short-lived signed URL (`300s` default, clamped `30..3600s`). Signed URLs are bearer credentials for their TTL window, are never logged, and are never persisted in PostgreSQL.

---

## 5. Error Codes

| Code | HTTP / Stage | Meaning |
|---|---|---|
| `AI_DISABLED` | `503` | Emergency kill-switch active or workflow/AI flags disabled |
| `GENERATION_NOT_ALLOWED` | `403` / async | Production gate, archived project, or ineligible resource |
| `ROOM_IMAGE_REQUIRED` | `422` | Room lacks uploaded source photograph |
| `SOURCE_IMAGE_CHANGED` | `409` / async | Source photo revision changed or deleted before/during run |
| `CONSENT_REQUIRED` | `403` | Missing or outdated AI processing consent |
| `DESIGN_PREFERENCE_CONFLICT` | `422` / async | Invalid idempotency header, budget conflict, or blocking prompt conflict |
| `GENERATION_LIMIT_REACHED` | `429` (`Retry-After`) | Per-user concurrent generation limit exceeded |
| `AI_BUDGET_EXCEEDED` | `429` / async | Durable spending ceiling missing, expired, disabled, or exhausted |
| `IDEMPOTENCY_CONFLICT` | `409` | Idempotency key reused with different parameters |
| `ROOM_ANALYSIS_UNSUITABLE` | async | Source photograph unsuitable for reliable redesign |
| `AI_PROVIDER_UNAVAILABLE` | async | Provider error without uncertain billing state |
| `AI_OUTCOME_UNKNOWN` | async | Uncertain timeout/outcome; budget remains locked, no auto-retry |
| `IMAGE_VALIDATION_FAILED` | async | Output failed technical/safety image checks |
| `GEOMETRY_REJECTED` | async | Structural deviation rejected generated design |
| `DESIGN_PERSISTENCE_FAILED` | async | Storage/DB persistence failed safely |
| `GENERATION_CANCELLED` | async / `200` | Request cancelled before completion |

---

## 6. Frontend Polling Guidance (`PART 12.9` Contract)
- Poll `status_url` via authenticated HTTP GET (no WebSockets/SSE added).
- Start at ~`2s` intervals with bounded backoff (e.g., `2s -> 4s -> 8s -> 15s` cap).
- Avoid overlapping in-flight requests; abort cleanly on unmount or `401`/`403` auth expiry.
- Stop immediately on terminal `status` (`succeeded`, `failed`, `cancelled`).
- Honor `429` and `Retry-After` response headers.
