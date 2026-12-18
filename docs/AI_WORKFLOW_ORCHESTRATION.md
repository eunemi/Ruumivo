# Ruumivo — Background AI Workflow Orchestration (`PART 12.8`)

> **Status:** **Implemented & Verified Offline (`CONDITIONAL PASS` — Live DB/Storage & Live AI Pending)**
> Connects `RoomAnalysisService`, `InteriorPromptService`, `ImageGenerationService`, `GeometryPreservationService`, `DesignPersistenceService`, Redis/RQ workers, and durable spending guards without enabling production AI execution or installing unapproved dependencies.

---

## 1. Architecture & Component Reuse

```mermaid
flowchart TD
  API["FastAPI /generations (202)"] --> RPC["create_generation_submission_atomic()"]
  RPC --> BG["public.background_jobs (authoritative status & lease)"]
  RPC --> REQ["public.design_generation_requests (immutable snapshot)"]
  RPC --> WF["public.design_generation_workflows (stages & availability)"]
  API --> DISP["RedisJobDispatcher (UUID only, JSONSerializer)"]
  DISP --> WORKER["RQ Worker: run_job_attempt -> generate_room_design"]
  WORKER --> ORCH["GenerationWorkflowOrchestrator"]
  ORCH --> RA["RoomAnalysisService (reuse-first)"]
  ORCH --> PR["InteriorPromptService (deterministic)"]
  ORCH --> OP["public.ai_provider_operations + ai_spending_ceilings"]
  ORCH --> IG["ImageGenerationService (max_retries=0)"]
  ORCH --> GP["GeometryPreservationService (no extra paid call)"]
  ORCH --> DP["DesignPersistenceService (reserve -> upload -> finalize)"]
```

- **No Competing Job State:** `public.background_jobs` remains the sole authoritative source for `status`, `attempt_count`, `cancel_requested`, `lease_token`, and `lease_expires_at`. `public.design_generation_workflows` stores only AI workflow stages, stage history, `design_availability`, `available_design_ids`, and safe error summaries.
- **No Stored User Access Tokens:** Workers execute using `service_role` admin reads strictly scoped to the verified `user_id` stored on the claimed job record.
- **Minimal Queue Payloads:** RQ receives only `(str(job_id),)` via `JSONSerializer`; `background_jobs.payload` stores only `{"generation_id", "room_image_version_id"}`. Raw images, JWTs, credentials, full prompts, and signed URLs are forbidden.
- **Zero Automatic Billable Retries:** `generate_room_design` is registered in [registry.py](file:///home/rudra/Music/arya%20yadav%20project/api/app/jobs/registry.py) with `allow_in_production=False` and `auto_retry_allowed=False` (`max_retries=0`).

---

## 2. Workflow Stages & Milestone Progress

| Stage | Milestone Estimate (`application_stage_estimate`) | Notes |
|---|---|---|
| `awaiting_worker` | `null` | Persisted before worker claim |
| `validating_source` | `5` | Re-validates project eligibility, `room_image_versions`, and source SHA-256 |
| `analyzing_room` | `20` | Reuses compatible persisted `room_analyses` before invoking Vision AI |
| `constructing_prompt` | `35` | Deterministic `InteriorPromptService`; zero LLM calls |
| `generating_image` | `55` | Durable `ai_provider_operations` intent + spending ceiling reservation + single call |
| `validating_image` | `75` | Technical validation complete |
| `evaluating_geometry` | `85` | Deterministic geometry evaluation (`allow_multimodal_comparison=False` by default) |
| `persisting_design` | `92` | `reserve_generated_design` -> private Storage upload -> `finalize` -> geometry sync |
| `finalizing` | `97` | Resolves `design_availability` (`available`, `review_required`, `rejected`, `unavailable`) |
| `completed` | `100` | Terminal completion only after persistence & workflow finalization |

---

## 3. Fail-Closed Spending Safeguards & Operation Tracking
Migration [20261219000100_ai_workflow_orchestration.sql](file:///home/rudra/Music/arya%20yadav%20project/supabase/migrations/20261219000100_ai_workflow_orchestration.sql) establishes minimum durable spending controls prior to full `PART 12.13` billing:
- **`public.ai_spending_ceilings`**: Zero client access (`REVOKE ALL` from `PUBLIC`, `anon`, `authenticated`). Missing, expired, or `emergency_disabled = true` ceiling rows cause live submissions and reservations to fail closed with `AI_BUDGET_EXCEEDED`. No default free-generation allowance exists.
- **`public.ai_provider_operations`**: Records durable intent (`reserved` -> `submitted` -> `succeeded` | `failed_definitive` | `outcome_uncertain` | `cancelled_before_submit`) with partial unique index `uq_ai_provider_ops_one_active_per_request_type` preventing duplicate billable submissions for the same `(generation_request_id, operation_type)`.
- **Uncertain Outcomes:** On `AIOutcomeUnknownError` / `AIRequestTimeoutError`, `outcome_certainty` is set to `'uncertain'`, `outcome_uncertain=true` on the workflow, and `reserved_cost_usd` remains **locked** until manual reconciliation so duplicate budget cannot be silently unlocked.
- **Simulated Workflow Gate:** Offline deterministic simulation skips spending ceilings **only** when `APP_ENV != 'production'`, `AI_ALLOW_SIMULATED_WORKFLOWS=true`, `AI_TEST_ADAPTERS_ENABLED=true`, and provider is `deterministic_test`. Production rejects both flags at `Settings` validation.

---

## 4. Source Revision, Cancellation & Recovery
- **Immutable Source Revision:** Workers pin execution to `design_generation_requests.room_image_version_id` and its SHA-256 checksum. If the photo is replaced or deleted before execution, the workflow aborts cleanly with `SOURCE_IMAGE_CHANGED` rather than substituting a newer image.
- **Outbox & Reconciliation (`GenerationRecoveryService`):** [recovery.py](file:///home/rudra/Music/arya%20yadav%20project/api/app/ai/orchestration/recovery.py) identifies queued `attempt_count = 0` jobs in `pending_enqueue` / `dispatch_failed` older than the grace window, re-enqueues them to Redis with `max_retries=0`, and coordinates with `DesignPersistenceReconciliationService`. Expired worker leases on `generate_room_design` transition to `failed` (`worker_lease_expired`) without blindly resubmitting external AI calls.
- **No Global Atomicity Claim:** PostgreSQL and Redis are updated independently via durable outbox + idempotent `claim_background_job_attempt` + lease fencing.

---

## 5. Verification Results & Limitations
- **Verified Offline + Local Redis (`api/tests/`):**
  - `test_ai_generation_api.py` (3 tests) & `test_ai_workflow_orchestration.py` (5 tests) — covering all 7 HTTP routes, preflight kill-switches, consent, style checks, forbidden extra fields, idempotency replay/conflict, Redis outage fallback, real local `redis-server` enqueue + `JSONSerializer` UUID-only payload, `LocalSupabaseHttpBridge` worker execution, analysis reuse, duplicate delivery skip, stale lease rejection, running cancellation, `AIOutcomeUnknownError` ceiling lock, source deletion mid-queue, outbox recovery, and static SQL RLS hygiene.
- **Pending Live Verification:**
  - Applying `20261219000100_ai_workflow_orchestration.sql` and running `supabase/tests/ai_workflow_orchestration_verification.sql` against an authorized Supabase PostgreSQL + Storage database.
  - Stakeholder approval of external providers, DPDP consent ledger, and controlled live PoC spending budget (`PART 12.1`).
