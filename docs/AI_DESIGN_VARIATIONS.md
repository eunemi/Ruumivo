# Ruumivo — Multiple AI Design Variations Engine (`PART 12.11`)

> **Status:** **Implemented & Verified Offline (`CONDITIONAL PASS` — Live DB/Storage, Provider Approval & Spending Authorization Pending)**
> Extends the single-output asynchronous generation workflow to support **1–4** design variations across `single` (default), `same_style`, and `different_styles` modes using sequential execution (`concurrency = 1`), shared room analysis reuse, independent image/geometry validation, partial success handling, fail-closed spending authorization, idempotency, cancellation, and a responsive variation gallery integrated with `PART 12.10` comparison.

---

## 1. Supported Variation Modes & Limits

| Mode | Output Count | Style Selection | Prompt Strategy |
|---|---|---|---|
| `single` *(default)* | `1` | One active style (or room default) | Standard `interior-v1.0.0` prompt package |
| `same_style` | `1–4` (server-capped) | One active style | Shared style + deterministic non-structural directives (`balanced_signature`, `warm_tactile`, `sculptural_minimal`, `layered_editorial`) |
| `different_styles` | `2–4` (server-capped) | Distinct active style UUIDs matching count | Independent style profile resolution per variation |

- **Server-Enforced Cap (`config.py`):** `ai_generation_max_variations` (`1..4`, default `4`) governs group variation count independently from single-provider-call `ai_max_output_images` (`1..3`, default `1`).
- **Concurrency Policy:** `ai_generation_variation_concurrency = 1` (strict sequential execution per group; no uncontrolled parallel generation).
- **No Fabricated Capabilities:** Provider creativity/seed parameters are never invented; `same_style` directives adjust movable furniture, material, lighting, and decor cues only without overriding user preferences or mandatory architectural preservation rules.

---

## 2. Database Schema & Migration (`20261219000200_ai_design_variations.sql`)

- Widens `design_generation_requests.requested_output_count` (`1..4`) and `generated_designs.output_index` (`0..3`).
- Adds `variation_mode` to `public.design_generation_requests` and `group_status` to `public.design_generation_workflows`.
- Creates **`public.design_generation_variations`** with:
  - `UNIQUE (generation_request_id, variation_index)` (`0..3`)
  - `UNIQUE (design_id)` (prevents duplicate design persistence across variations)
  - RLS enabled, zero `anon`/write privileges, `SELECT`-only own-row policy (`(SELECT auth.uid()) = user_id`).
- Extends `public.ai_provider_operations` with `variation_id` and `variation_index`, replacing the active unique index with `(generation_request_id, operation_type, variation_index)`:
  - Shared `room_analysis` pins `variation_index = 0` (at most one analysis operation per group).
  - `image_generation` guards each variation independently against duplicate billing.
- Provides `service_role`-only `SECURITY DEFINER SET search_path = ''` RPCs: `create_variation_generation_submission_atomic`, `update_generation_variation_state`, `reserve_ai_variation_provider_operation`, `finalize_variation_group_workflow`, and `sync_cancelled_generation_variations`.
- Live SQL check script: [ai_design_variations_verification.sql](../supabase/tests/ai_design_variations_verification.sql).

---

## 3. Orchestration, Lifecycle & Partial Success

- **Reused Group Authority:** `public.background_jobs` stays the sole authority for job status, leases, and cancellation. `design_generation_workflows.group_status` reports `queued`, `running`, `completed`, `partially_completed`, `failed`, `cancelled`, or `reconciliation_required`.
- **Shared Analysis Reuse:** Compatible `room_analyses` rows matching the exact `room_image_version_id` and SHA-256 checksum are reused across all variations. If vision analysis fails or marks the room `unsuitable`, zero image generation calls execute and all queued variations fail cleanly.
- **Independent Validation:** Every output runs independently through `ImageGenerationService` and `GeometryPreservationService` (`allow_multimodal_comparison=False` by default, so unverified outputs honestly stay `private_review` / `review_required` rather than auto-publishing!).
- **Partial Success & Uncertainty:** Successful variations are preserved even when sibling variations fail (`AI_PROVIDER_UNAVAILABLE`, `IMAGE_VALIDATION_FAILED`, `GEOMETRY_REJECTED`, `DESIGN_PERSISTENCE_FAILED`). Any `AIOutcomeUnknownError`/`AIRequestTimeoutError` locks that operation's reservation and marks the group `reconciliation_required` without automatic billable retries.
- **Idempotency & Recovery:** Canonical request fingerprints include `variation_mode`, `requested_output_count`, style selections, and directive keys. On recovery, workers skip terminal or `outcome_uncertain` variations so completed billable calls are never repeated.
- **Cancellation:** Queued cancellation removes pending work and calls `sync_cancelled_generation_variations`. Running cancellation stops cleanly between variations while preserving already-available outputs and actual usage records.

---

## 4. API & Frontend Integration

- **Submission (`POST /api/v1/projects/{project_id}/rooms/{room_id}/generations`):** Accepts optional `variation_mode`, `variation_count`, and `interior_style_ids` while preserving full single-output compatibility. Rejects unauthorized fields (`extra="forbid"`), inactive/duplicate styles, and requests exceeding `ai_generation_max_variations`.
- **Status (`GET .../generations/{generation_id}`):** Returns `variation_mode`, `requested_count`, `group_status`, `available_design_count`, `unresolved_count`, mutually consistent `counts` (`requested_count`, `queued_count`, `running_count`, `terminal_count`, `available_design_count`, `failed_count`, `cancelled_count`, `unresolved_count`), and sanitized `variations[]` (never exposing prompts, provider IDs, or Storage paths).
- **Frontend Workspace (`web/src/components/designer/`):**
  - `VariationConfiguration`: mode radio selector, count pills (`1–4`), and distinct active style chips (omits fabricated prices, credits, or ETAs).
  - `VariationGallery`: responsive 1–2 column gallery rendering private `<img>` previews (`referrerPolicy="no-referrer"`, never `/_next/image`) strictly for `available` variations, honest loading/review-required/rejected/failed states, workspace-only preferred design selection (permanent saving reserved for `PART 12.12`), and `"Compare with Original"` links to `PART 12.10`.
  - `GenerationProgressPanel` & `GenerationSummary`: display group status badges and durable counts honestly.

---

## 5. Verification Results (Offline)

| Command | Result |
|---|---|
| `cd api && .venv/bin/python -m unittest tests/test_design_variations.py tests/test_ai_workflow_orchestration.py tests/test_ai_generation_api.py tests/test_design_comparison_api.py tests/test_design_persistence_db.py tests/test_design_storage_and_retrieval.py tests/test_design_persistence_security.py tests/ai/test_ai_config_and_registry.py tests/ai/test_prompt_engine_service_and_formatting.py -v` | Exit `0` — `40/40` passed (`5.508s`), including `5/5` new tests in `test_design_variations.py` covering validation guards, `same_style` 3-variation reuse & `review_required` gate, `different_styles` & cap/inactive guards, partial success + uncertain ceiling lock, queued cancellation, checkpoint recovery skip, cross-user `404`, and SQL RLS/uniqueness hygiene |
| `cd web && npm run typecheck && npm run lint && npm test && npm run build` | Verified in completion report (run immediately after final gallery fix) |

---

## 6. Known Limitations & Pending Work

1. **Production AI Remains Disabled:** `AI_ENABLED`, `AI_GENERATION_ENABLED`, and `AI_WORKFLOW_ENABLED` remain `false` and `AI_GENERATION_EMERGENCY_DISABLE` remains `true` until stakeholder approval, quota/billing (`PART 12.13`), and live provider credentials are provisioned.
2. **Live Infrastructure Pending:** Migration `20261219000200_ai_design_variations.sql` has not been applied to a live Supabase PostgreSQL instance (`web/.env.local`, `api/.env`, and Supabase CLI are absent).
3. **Controlled Live Verification Skipped:** Zero paid external AI calls were executed (`$0.00`).
4. **Prior Retention Finding:** `RoomImageService.complete_upload()` (`api/app/services/room_images.py`) still deletes superseded photo objects on replacement; preserving objects referenced by historical `room_image_versions` remains pending.
5. **Scope Boundary:** Permanent saving, downloads, and public sharing belong to `PART 12.12`. Full quota and billing policy belongs to `PART 12.13`.
