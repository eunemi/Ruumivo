# Ruumivo — Generated Design Database & Private Storage Foundation (PART 12.7)

> **Status:** **Schema Migrations, Python Persistence Layer, Storage Gateway & Offline Tests Complete (`CONDITIONAL PASS` — Live PostgreSQL & Storage Execution Pending)**
> Migrations `supabase/migrations/20261218000100_ai_design_persistence_schema.sql` and `supabase/migrations/20261218000200_generated_designs_storage.sql` and live SQL verification script `supabase/tests/ai_persistence_and_storage_verification.sql` are authored and verified via static hygiene checks and stateful PostgREST/RPC/Storage tests. Live PostgreSQL/Storage application remains blocked until an authorized Supabase CLI or remote project database is provisioned. No public AI generation endpoints, frontend UI, or production worker tasks are exposed.

---

## 1. Architecture Overview & Table Relationships

```mermaid
erDiagram
  AUTH_USERS ||--o{ ROOM_IMAGE_VERSIONS : "owns"
  ROOMS ||--o{ ROOM_IMAGE_VERSIONS : "versioned photos"
  ROOM_IMAGE_VERSIONS ||--o{ ROOM_ANALYSES : "analyzed at revision"
  ROOM_IMAGE_VERSIONS ||--o{ DESIGN_GENERATION_REQUESTS : "source photo snapshot"
  ROOM_ANALYSES ||--o{ DESIGN_GENERATION_REQUESTS : "analysis context"
  BACKGROUND_JOBS ||--o{ DESIGN_GENERATION_REQUESTS : "optional execution link"
  DESIGN_GENERATION_REQUESTS ||--o{ GENERATED_DESIGNS : "1..3 outputs"
  GENERATED_DESIGNS ||--o{ GEOMETRY_EVALUATIONS : "structural checks"
  GEOMETRY_EVALUATIONS ||--o| GENERATED_DESIGNS : "authoritative sync"
  DESIGN_GENERATION_REQUESTS ||--o{ AI_USAGE_RECORDS : "generation telemetry"
  ROOM_ANALYSES ||--o{ AI_USAGE_RECORDS : "analysis telemetry"
  GEOMETRY_EVALUATIONS ||--o{ AI_USAGE_RECORDS : "comparison telemetry"
```

### 1.1 Existing Component Integration
- **`public.rooms` Versioning Sync:** `public.rooms` gains nullable `current_image_version_id UUID NULL REFERENCES public.room_image_versions(id) ON DELETE SET NULL`. Neither `original_image_path` nor `current_image_version_id` is writable by `anon` or `authenticated`. Existing RPC `set_room_original_image_path` now delegates directly to `record_room_image_version_and_set_current`, keeping single active-version invariants (`uq_room_image_versions_one_current_per_room`) strictly atomic.
- **Safe Non-Fabricating Backfill:** Migration `20261218000100` backfills existing valid canonical `rooms.original_image_path` entries as `version_number = 1` with `is_legacy_backfill = true` and `width/height/size_bytes/content_sha256 = NULL` rather than fabricating unverified file dimensions or hashes.
- **Job Lifecycle Reuse (`public.background_jobs`):** `design_generation_requests.background_job_id` links optionally to `public.background_jobs` without duplicating worker leases, retry counters, or cancellation state.

---

## 2. Database Entities & Invariants

| Table | Purpose & Immutability | Key Constraints & Security |
|---|---|---|
| `public.room_image_versions` | Versioned room photo revisions (`version_number`, `storage_path`, SHA-256, dims) | `UNIQUE(room_id, version_number)`, partial `UNIQUE(room_id) WHERE is_current AND deleted_at IS NULL`, immutable metadata attributes |
| `public.room_analyses` | Structured Vision AI room analysis snapshots bound to `room_image_version_id` | Strictly append-only (`UPDATE` blocked), verifies `room_image_versions` owner/room match & non-deleted state, rejects secret keys/URLs/base64 |
| `public.design_generation_requests` | Immutable prompt/preference/style snapshots + idempotency ledger | Partial `UNIQUE(user_id, idempotency_key)`, `request_fingerprint` collision detection, validates analysis belongs to same `room_image_version_id` & `succeeded` |
| `public.generated_designs` | Output metadata, validation status, publication state & private Storage path | `UNIQUE(generation_request_id, output_index)`, DB `CHECK` blocks `available` unless technically passed + geometry not rejected + `storage_verified_at` set |
| `public.geometry_evaluations` | Immutable structural validation snapshots (`GeometryValidationResult`) | Atomically syncs `generated_designs.authoritative_geometry_evaluation_id` & auto-downgrades `rejected`/`review_required` publication status |
| `public.ai_usage_records` | Deduplicated cost/token accounting (`succeeded`/`failed`/`uncertain`/`cancelled`) | `UNIQUE(operation_id, attempt_number)`, keeps missing counters `NULL` (never `0`), non-negative `estimated_cost` / `actual_cost` |

### 2.1 Publication Lifecycle State Machine (`generated_designs.publication_status`)

```mermaid
flowchart LR
  PS["pending_storage"] --> PR["private_review"]
  PS --> AV["available"]
  PS --> RJ["rejected"]
  PS --> DP["deletion_pending"]
  PR --> AV
  PR --> RJ
  PR --> DP
  AV --> RJ
  AV --> DP
  RJ --> DP
  DP --> DEL["deleted (terminal)"]
```

- `pending_storage`: Row reserved atomically **before** uploading bytes to private Storage. Never visible via Storage `SELECT` RLS or user retrieval.
- `private_review`: Stored and verified, held for human/geometry inspection or explicit review (`allow_private_review=True`).
- `available`: Strictly permitted only when `technical_validation_status IN ('passed', 'passed_with_warnings')`, `geometry_validation_status <> 'rejected'`, `storage_verified_at IS NOT NULL`, and `deleted_at IS NULL`.
- `rejected`: Technical failure or `geometry_validation_status = 'rejected'`; automatically unsets `is_saved = false` and blocks retrieval.
- `deletion_pending`: Intermediate phase while deleting private Storage object; immediately revokes Storage `SELECT` RLS and retrieval access.
- `deleted`: Terminal tombstone with `deleted_at` timestamp after Storage removal is verified.

---

## 3. Private Storage Architecture (`generated-designs`)

- **Bucket Definition:** Private bucket `generated-designs` (`public = false`, `20971520` bytes / 20 MB limit, allowed MIME types `image/jpeg`, `image/png`, `image/webp`) defined in [20261218000200_generated_designs_storage.sql](file:///home/rudra/Music/arya%20yadav%20project/supabase/migrations/20261218000200_generated_designs_storage.sql).
- **Canonical Path Convention:**
  `{user_id}/{project_id}/{room_id}/{generation_request_id}/{generated_design_id}.{ext}`
- **Access Control:**
  - `anon` and `authenticated` have **zero** `INSERT`, `UPDATE`, or `DELETE` permissions on `storage.objects` in `generated-designs`.
  - Authenticated `SELECT` on `storage.objects` requires matching `auth.uid()` folder prefix AND verified join to `public.generated_designs`, `design_generation_requests`, `rooms`, and `projects` where `publication_status IN ('available', 'private_review')`, `deleted_at IS NULL`, and `storage_verified_at IS NOT NULL`.
  - Backend uploads (`upsert="false"`), removals, and short-TTL (`300s` default, clamped `30..3600s`) signed download URLs run solely through `GeneratedDesignStorageGateway` using `service_role` after ownership and publication verification in `GeneratedDesignRetrievalService`. Signed URLs are never written to PostgreSQL or logs.

---

## 4. Python Modules & Integration Interfaces

- **Configuration:** [config.py](file:///home/rudra/Music/arya%20yadav%20project/api/app/core/config.py) (`generated_designs_bucket`, `generated_design_signed_url_ttl_seconds`) and [api/.env.example](file:///home/rudra/Music/arya%20yadav%20project/api/.env.example).
- **Domain Errors:** [errors.py](file:///home/rudra/Music/arya%20yadav%20project/api/app/core/errors.py) (`GeneratedDesignNotFoundError`, `PersistenceStateConflictError`, `PersistencePayloadUnsafeError`).
- **Typed Schemas & JSON Guardrails:** [design_persistence.py](file:///home/rudra/Music/arya%20yadav%20project/api/app/schemas/design_persistence.py) — validates object bounds, SHA-256 checksums, canonical paths, fingerprint computation, and blocks secret keys / signed URLs / `data:image/;base64` payloads before RPC execution.
- **Storage Gateway:** [generated_design_storage.py](file:///home/rudra/Music/arya%20yadav%20project/api/app/integrations/generated_design_storage.py) (`GeneratedDesignStorageGateway`).
- **Repository:** [ai_persistence.py](file:///home/rudra/Music/arya%20yadav%20project/api/app/repositories/ai_persistence.py) (`AIPersistenceRepository` separating RLS `SELECT` queries from `service_role` RPC writes).
- **Services:** [design_persistence.py](file:///home/rudra/Music/arya%20yadav%20project/api/app/services/design_persistence.py):
  - `DesignPersistenceService`: atomic room photo versioning, `RoomAnalysisResult` persistence, prompt/request snapshotting + idempotency collision handling, two-phase DB-Storage output persistence with failure compensation, `GeometryValidationResult` sync, two-phase deletion, and failed/uncertain usage telemetry.
  - `GeneratedDesignRetrievalService`: ownership + lifecycle + publication checks -> short-lived signed download URLs.
  - `DesignPersistenceReconciliationService`: bounded dry-run (`dry_run=True` default) inspection and safe cleanup of stale `pending_storage` and `deletion_pending` rows.

---

## 5. Consistency, Deletion, Reconciliation & Retention Policy

1. **Upload Consistency:** Reserve `generated_designs` (`pending_storage`) -> upload binary (`upsert=false`) -> `finalize_generated_design_storage`. Upload failures compensate `pending_storage -> deleted`; DB finalization failures delete the uploaded Storage object.
2. **Deletion Consistency:** `begin_generated_design_deletion` sets `deletion_pending` (hiding asset immediately) -> Storage `remove()` -> `complete_generated_design_deletion` stamps `deleted_at` and sets `deleted`. Storage deletion failures remain safely in `deletion_pending` for retry.
3. **Room Deletion Guard:** `delete_eligible_room()` and `trg_rooms_guard_active_ai_storage_delete` reject deleting rooms directly while undeleted `room_image_versions` or `generated_designs` Storage assets remain.
4. **Stakeholder Retention Decisions *(Proposed — Awaiting Sign-Off)*:**
   - Recommended retention periods: active/saved designs indefinitely until user deletion; `rejected` failed-quality artifacts 7 days before reconciliation purge; provenance & usage telemetry anonymized or purged cleanly with `auth.users ON DELETE CASCADE` subject to legal/tax billing exports.

---

## 6. Verification Status (`CONDITIONAL PASS`)

- **Verified Offline:**
  - `cd api && .venv/bin/python -m unittest tests/test_design_persistence_db.py tests/test_design_storage_and_retrieval.py tests/test_design_persistence_security.py -v` (stateful PostgREST/RPC/Storage harness + SQL static security hygiene checks).
- **Pending Live Execution:**
  - Running `supabase db push` / `supabase db reset` and `psql "$SUPABASE_DB_URL" -v ON_ERROR_STOP=1 -f supabase/tests/ai_persistence_and_storage_verification.sql` against an authorized Supabase PostgreSQL + Storage instance.
