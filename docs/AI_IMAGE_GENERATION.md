# Ruumivo — AI Image Generation Pipeline

> **Status:** **Internal Pipeline Implemented (`0.1.0` — `CONDITIONAL PASS`)**
> **Implementation Scope (`PART 12.5`):** Modular internal generation pipeline (`api/app/ai/generation/`), centralized `AI_GENERATION_*` configuration controls in `api/app/core/config.py` and `api/.env.example`, non-cropping reference photograph preparation, SSRF-safe remote/base64 output normalization, EXIF orientation-corrected & non-recompressing image cleanup, Pillow technical quality & honest review/safety checks, idempotency conflict/replay/uncertain-outcome guards (`InMemoryGenerationIdempotencyStore`), cooperative worker cancellation, restrictive temporary artifact lifecycle (`0o700`/`0o600`), immutable `GenerationProvenance`, `16` synthetic test fixtures, and `22` generation unit/security/idempotency test cases (`71/71` total in `api/tests/ai/`) are verified offline.
> **Blockers Keeping Live Generation Inactive:** Stakeholder/legal approval of external image-editing providers (`PART 12.1`), backend AI SDK installation & credentials (`PART 12.2`), `PART 11.9` live Supabase PostgreSQL setup, persistent DPDP consent ledger & server storage binary downloader integration (`PART 12.3`), and controlled live calibration for `PART 12.6` room geometry preservation ([docs/AI_GEOMETRY_PRESERVATION.md](./AI_GEOMETRY_PRESERVATION.md)) remain pending. Zero paid AI image calls occurred, and no public generation API endpoints or `redesigns` tables exist yet.
> **Optional `PART 12.6` Integration Hook:** `ImageGenerationService` optionally delegates technically valid generated images to `GeometryPreservationService` cleanly, attaching `geometry_validation` & `geometry_validation_status` (`accepted` | `review_required` | `rejected` | `not_evaluated`) without discarding billable outputs or triggering automatic regeneration.

---

## 1. Pipeline Architecture (`api/app/ai/generation/`)

Built cleanly atop `PART 12.2` provider/media contracts, `PART 12.3` `RoomAnalysisResult`, and `PART 12.4` `GenerationPromptPackage` with no external AI SDKs or GPU dependencies:

- [schemas.py](../api/app/ai/generation/schemas.py) — `GenerationSpendingAuthorization`, `GenerationPipelineRequest`, `PreparedReferenceMetadata`, `GenerationQualityMetrics`, `GeneratedOutputItem` (with custom `__repr__` hiding binary payloads), `GenerationResult`, and `GENERATION_DISCLAIMER`.
- [provenance.py](../api/app/ai/generation/provenance.py) — Immutable `GenerationProvenance` linking each ephemeral run to `source_image_path`, `source_image_sha256`, `prepared_reference_sha256`, `room_analysis_schema_version`, `prompt_package_schema_version`, `prompt_template_version`, `style_definition_version`, `prompt_reproducibility_sha256`, `provider`, `model_id`, `seed`, `idempotency_key`, and `is_simulated` (`is_ephemeral_only=True`).
- [preflight.py](../api/app/ai/generation/preflight.py) — Fail-closed pre-flight validation checking master/generation feature flags, capability registry approval, production lock against test adapters, project ownership, room ownership link, non-archived state, active canonical storage path, explicit `has_verified_ai_consent`, suitable `room_analysis`, hash/version/model consistency across analysis & prompt package, zero blocking conflicts, capability parameter limits, and explicit `GenerationSpendingAuthorization` before any storage download or provider invocation.
- [image_preparation.py](../api/app/ai/generation/image_preparation.py) — Reuses `validate_trusted_input_image()` to reject unstripped EXIF inputs and detects mid-flight photograph changes via `expected_source_sha256`. Preserves exact source aspect ratios (`crop_applied=False`, `padding_applied=False`) and supports optional proportional LANCZOS downscaling cleanly without cropping.
- [output_validation.py](../api/app/ai/generation/output_validation.py) — Normalizes direct binary, strict size-bounded base64 (`decode_base64_image_output()`), and SSRF-protected allowlisted HTTPS URLs (`normalize_remote_image_output()` -> `fetch_verified_remote_image()`), enforcing `AI_GENERATION_MAX_OUTPUT_BYTES`, `AI_GENERATION_MAX_OUTPUT_PIXELS`, capability `supported_output_formats`, and confirmed absence of residual EXIF/XMP/GPS metadata.
- [quality_checks.py](../api/app/ai/generation/quality_checks.py) — Pillow `ImageStat` checks rejecting uniform/blank images (`max(stddev) < 1.5`) and extreme aspect distortion (`> 35%` delta), surfacing low-resolution (`< 50%`) or moderate aspect-shift (`> 10%`) warnings, recording `aspect_ratio_compatibility`, `provider_safety_status`, `visual_review_status`, and multi-variant SHA-256 duplicates (`mark_duplicate_outputs()`). Explicitly keeps `geometry_validation_status = "not_evaluated"` and `structural_review_status = "not_evaluated"` so technical checks never substitute for `PART 12.6` architectural geometry evaluation.
- [idempotency.py](../api/app/ai/generation/idempotency.py) — Canonical `compute_generation_operation_fingerprint()` and async `GenerationIdempotencyStore` / `InMemoryGenerationIdempotencyStore` preventing concurrent duplicates, rejecting conflicting key reuse (`IdempotencyConflictError`), returning cached replays without duplicate billing, and locking `uncertain` outcomes (`AIOutcomeUnknownError`) against blind retry.
- [artifacts.py](../api/app/ai/generation/artifacts.py) — `ManagedTempArtifactStore` creating isolated `0o700` server temp directories strictly outside the repository and `web/` static directories, writing UUID-named `0o600` files cleanly inside `run_dir`, and removing all contents deterministically on exit or failure.
- [service.py](../api/app/ai/generation/service.py) — Stateless, `asyncio.Runner()`-compatible `ImageGenerationService` orchestrating preflight, idempotency, cooperative cancellation (`is_cancelled`), explicit service timeout guard, sanitized `ruumivo.api.ai.generation` logging, and single-attempt enforcement against uncertain billable errors.

---

## 2. Centralized Configuration (`api/app/core/config.py` & `api/.env.example`)

All generation controls default to safe disabled states and fail fast on invalid combinations:

| Environment Variable | Default | Purpose & Validation Invariant |
| --- | --- | --- |
| `AI_GENERATION_ENABLED` | `false` | Master generation toggle; requires `AI_ENABLED=true`, configured `AI_IMAGE_PROVIDER` & `AI_IMAGE_MODEL`, and must remain `false` in `production` until approval |
| `AI_GENERATION_MAX_OUTPUT_BYTES` | `20971520` (`20 MiB`) | Upper byte bound per validated generated artifact (`1024..50 MiB`) |
| `AI_GENERATION_MAX_OUTPUT_PIXELS` | `16777216` (`16 MP`) | Maximum decoded pixel count per output artifact (`65536..67108864`) |
| `AI_GENERATION_MAX_OUTPUT_IMAGES` | `unset` (`AI_MAX_OUTPUT_IMAGES=1`) | Optional override capped by `min(AI_GENERATION_MAX_OUTPUT_IMAGES, AI_MAX_OUTPUT_IMAGES)` and model `max_outputs_per_request` |
| `AI_GENERATION_TIMEOUT_SECONDS` | `unset` (`AI_REQUEST_TIMEOUT_SECONDS=120`) | Bounded by `min(..., AI_REQUEST_TIMEOUT_SECONDS)` and must not exceed `JOB_DEFAULT_TIMEOUT_SECONDS` |
| `AI_GENERATION_MAX_RETRIES` | `unset` (`AI_MAX_RETRIES=0`) | Bounded by `AI_MAX_RETRIES`; uncertain billable timeouts and `outcome_uncertain=True` errors are NEVER automatically retried |
| `AI_GENERATION_LIVE_TESTS_ENABLED` | `false` | Guard for future live PoC smoke tests; requires `AI_ENABLED=true`, `AI_GENERATION_ENABLED=true`, and must be `false` in `production` |

Non-secret configuration status is exposed via `Settings.safe_summary()` with API keys strictly excluded (`repr=False`).

---

## 3. Security, Billing Safety & Worker Compatibility

1. **Tenant, State & Consent Gatekeeping:** Unowned projects, cross-project rooms, archived projects, non-canonical storage paths, and missing DPDP consent (`has_verified_ai_consent=False`) fail cleanly in `preflight.py` **before** reading bytes from `RoomImageByteSource` or instantiating external clients.
2. **Stale Photograph Detection:** `prepare_reference_image()` validates `expected_source_sha256` against the raw downloaded storage bytes immediately prior to provider dispatch, catching concurrent photo replacement (`ImageStateConflictError`).
3. **Uncertain Billable Non-Retry & Idempotency Invariant:** `ImageGenerationService`, `GenerationIdempotencyStore`, and `execute_bounded_ai_operation()` enforce zero automatic retries for `AIRequestTimeoutError`, `AIOutcomeUnknownError`, `AIProviderUnavailableError(outcome_uncertain=True)`, `AIContentRejectedError`, `AIAuthenticationFailedError`, and post-response image validation failures (`AIInvalidResponseError`). `compute_generation_operation_fingerprint()` detects conflicting reuse (`IdempotencyConflictError`) and blocks concurrent duplicates, while `PART 12.8` workers will back `GenerationIdempotencyStore` with durable PostgreSQL storage.
4. **Orientation-Safe Normalization Without Wasteful Recompression:** `validate_generated_image_output()` skips recompression when outputs contain zero EXIF/XMP/GPS metadata, and applies `ImageOps.exif_transpose()` before re-encoding cleanly only when metadata stripping is required.
5. **Sanitized Telemetry:** Logger `ruumivo.api.ai.generation` records only IDs, provider/model names, output counts, validation status, timing, and error codes—never API keys, signed storage URLs, user design notes, rendered prompt text, or raw image bytes.
6. **Private Ephemeral Artifacts:** Temporary files remain strictly outside `web/` and repository folders with `0o700` directory and `0o600` file permissions and deterministic cleanup even on cancellation or validation failure.

---

## 4. Controlled PoC & Live Deployment Prerequisites

The following gates remain **required** before enabling any non-simulated image generation call or exposing `/redesign` endpoints:

- [ ] **Stakeholder & Legal Approval (`PART 12.1`):** Written approval of selected image-editing provider/model identifier, commercial pricing tiers, zero-data-retention DPA terms, and DPDP Act 2023 notice/consent copy.
- [ ] **Live Supabase Verification (`PART 11.9`):** Applied SQL migrations (`profiles`, `projects`, `rooms`, `background_jobs`, private `room-originals` storage bucket) verified against a live Supabase instance.
- [ ] **Durable Consent & Storage Integration (`PART 12.3`):** Database-backed consent ledger and server-side binary downloader implemented on `RoomImageStorageGateway`.
- [ ] **Explicit Spending Authorization & SDK Installation:** Approved provider SDK added to `api/pyproject.toml`, credentials configured strictly in backend env, and named PoC budget authorization (`GenerationSpendingAuthorization`) bound per run.
- [ ] **Geometry & Structural Fidelity Audit (`PART 12.6`):** Real architectural geometry verification designed and executed on controlled PoC outputs before upgrading `geometry_validation_status` beyond `"not_evaluated"`.
