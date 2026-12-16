# Ruumivo — AI Provider Integration Foundation

> **Status:** **Provider-Independent Integration Foundation Implemented (`0.1.0` — `CONDITIONAL PASS`)**
> **Implementation Scope (`PART 12.2`):** Centralized AI configuration (`AI_ENABLED=false`), credential redaction, provider-independent Vision/Image interfaces, SSRF-safe media boundaries, model capability registry, normalized error taxonomy, timeout & uncertain-outcome retry protection, usage metadata foundation, sanitized logging, deterministic offline test adapters, and `21` automated AI unit/regression tests are implemented and verified.
> **Live Provider & SDK Blockers:** External AI SDKs (`google-genai`, `openai`, etc.) remain **uninstalled** and all external providers (`Vertex AI`, `OpenAI`) remain **pending explicit stakeholder & legal approval** from [docs/AI_PROVIDER_EVALUATION.md](./AI_PROVIDER_EVALUATION.md) while [docs/BACKEND_QUALITY_GATE_AUDIT.md](./BACKEND_QUALITY_GATE_AUDIT.md) remains at `CONDITIONAL PASS` (live Supabase PostgreSQL migration execution pending). Live AI generation, room analysis workflows, generation endpoints, and DB tables are intentionally **not** implemented yet.

---

## 1. Provider Approval Status & Official References

| Role | Proposed Candidate (`PART 12.1`) | Current `PART 12.2` Status | Official Documentation Reference |
| :--- | :--- | :--- | :--- |
| **Offline CI / Unit Fixture** | `deterministic_test` (`ruumivo-test-vision-v1`, `ruumivo-test-image-v1`) | **Active (`testing`/`development` only, requires `AI_TEST_ADAPTERS_ENABLED=true`; strictly blocked in `production`)** | Internal Ruumivo test fixture (`api/app/ai/providers/test_adapters.py`) |
| **Primary Vision Analysis** | `vertex_ai` / `gemini-2.5-flash` | **Proposed — Pending Stakeholder Approval & SDK Install** | `https://cloud.google.com/vertex-ai/generative-ai/docs/models/gemini/2-5-flash` |
| **Primary Image Editing** | `vertex_ai` / `gemini-3.1-flash-image` ("Nano Banana 2") | **Proposed — Pending Stakeholder Approval & SDK Install** | `https://ai.google.dev/gemini-api/docs/image-generation` |
| **Fallback / PoC Vision** | `openai` / `gpt-4.1-mini` | **Proposed Fallback — Pending Approval** | `https://platform.openai.com/docs/models/gpt-4.1-mini` |
| **Fallback / PoC Image Edit** | `openai` / `gpt-image-2.5-flare`, `gpt-image-2.5-sunburst` | **Proposed Fallback — Pending Approval & Verified Org** | `https://platform.openai.com/docs/guides/image-generation` |

---

## 2. Dependency Management (`api/pyproject.toml`)

No unapproved third-party AI SDKs or dev packages were installed during `PART 12.2`. The AI foundation reuses verified existing dependencies pinned in [api/pyproject.toml](../api/pyproject.toml) and [api/uv.lock](../api/uv.lock) (`46` packages locked):
- `fastapi==0.168.0` / `pydantic==2.14.4` / `pydantic-settings==2.16.4` — strictly typed contracts, settings validation, and HTTP error envelopes.
- `httpx==0.28.1` — async transport exception classification and SSRF-safe bounded HTTPS output retrieval.
- `pillow==13.0.0` — container verification, DecompressionBomb pixel guards, and EXIF/metadata checking/stripping.
- `rq==3.1.0` / `redis==8.2.1` — existing worker compatibility verification.

---

## 3. Centralized AI Configuration & Credential Security

Configured centrally in [api/app/core/config.py](../api/app/core/config.py) and documented safely in [api/.env.example](../api/.env.example):

| Variable | Default | Constraints & Security Guardrails |
| :--- | :---: | :--- |
| `AI_ENABLED` | `false` | Master kill-switch. Rejects all provider calls (`AI_DISABLED` HTTP `503`) while false; unrelated CRUD/health/jobs routes stay operational. |
| `AI_VISION_PROVIDER` | `None` | Normalized lowercase safe identifier (`2..80` chars); paired strictly with `AI_VISION_MODEL`. |
| `AI_VISION_MODEL` | `None` | Paired strictly with `AI_VISION_PROVIDER`. |
| `AI_VISION_API_KEY` | `None` | Backend-only secret (`repr=False`), omitted from `safe_summary()` and logs; rejects whitespace or Supabase `sb_*` keys. |
| `AI_IMAGE_PROVIDER` | `None` | Normalized lowercase safe identifier; paired strictly with `AI_IMAGE_MODEL`. |
| `AI_IMAGE_MODEL` | `None` | Paired strictly with `AI_IMAGE_PROVIDER`. |
| `AI_IMAGE_API_KEY` | `None` | Backend-only secret (`repr=False`), omitted from `safe_summary()` and logs. |
| `AI_REQUEST_TIMEOUT_SECONDS` | `120.0` | Validated `1.0 .. 600.0` seconds. |
| `AI_MAX_RETRIES` | `0` | Validated `0 .. 3`; `0` default prevents duplicate billable generation requests. |
| `AI_MAX_INPUT_IMAGE_BYTES` | `15728640` | Validated `1024 .. 52428800` bytes (`15 MB` default matching `room-originals`). |
| `AI_MAX_OUTPUT_IMAGES` | `1` | Validated `1 .. 3` outputs per request (`1` default matching cost strategy). |
| `AI_LIVE_TESTS_ENABLED` | `false` | Rejected when `AI_ENABLED=false` or `APP_ENV=production`. |
| `AI_TEST_ADAPTERS_ENABLED` | `false` | Must be explicitly `true` to enable `deterministic_test`; strictly rejected (`ValidationError`) when `APP_ENV=production`. |

**Provider-Specific Credentials:** Vendor-specific credential variables (`OPENAI_API_KEY`, `GEMINI_API_KEY`, Vertex IAM settings) will be added to `Settings` and `api/.env.example` **only after** external providers are formally approved. Secrets are never placed in `web/` (`NEXT_PUBLIC_*`), PostgreSQL rows, Redis payloads, or application logs.

---

## 4. Provider-Independent Module Architecture (`api/app/ai/`)

- `api/app/ai/contracts.py` — `TrustedImageInput`, `VisionAnalysisRequest`, `VisionAnalysisResponse`, `ImageGenerationRequest`, `GeneratedImageArtifact`, `ImageGenerationResponse`, custom binary-hiding `__repr__`, and `parse_untrusted_structured_json()` strict Pydantic parser treating all model output as untrusted data.
- `api/app/ai/capabilities.py` — `ModelCapabilitySpec`, `CapabilityRegistry`, and `PENDING_APPROVAL_PROVIDER_HINTS`. Pre-flight checks reject unsupported parameters (`mask_image`, `seed`, `negative_prompt`, unsupported `aspect_ratio`/`target_resolution`, `output_count > 1`) with `AIModelUnsupportedError` / `AIInvalidInputError` instead of silently ignoring options.
- `api/app/ai/registry.py` — `AIProviderRegistry` central factory enforcing kill-switch (`AI_ENABLED`), production lock on test adapters, mandatory credential checks, per-process adapter caching/reuse, clean `await registry.aclose()` teardown (hooked into `api/app/main.py` lifespan shutdown if attached), and **no automatic fallback across providers**.
- `api/app/ai/providers/base.py` — `BaseVisionProvider`, `BaseImageGenerationProvider`, capability pre-validators (`validate_vision_request_capabilities`, `validate_image_request_capabilities`), and `execute_bounded_ai_operation()`.
- `api/app/ai/providers/test_adapters.py` — `DeterministicTestVisionProvider` & `DeterministicTestImageProvider` (`is_simulated=True`, zero network calls, zero credentials, simulated fault modes).
- `api/app/ai/media.py` — Input validation (`validate_trusted_input_image` reusing `app.services.image_processing._detect_unsupported_container`), output validation (`validate_generated_image_output`), and SSRF-safe HTTPS output retrieval (`validate_remote_output_url` + `fetch_verified_remote_image` rejecting non-HTTPS URLs, bare IPs, HTTP redirects, CGNAT/private DNS IPs, unsupported `Content-Type`, and oversized streams).
- `api/app/ai/errors.py` — Normalized exception hierarchy inheriting `AppError`, token scrubber (`sanitize_ai_error_detail`), and `classify_http_transport_error()` / `classify_http_status_error()`.
- `api/app/ai/usage.py` — `AIUsageMetadata`, `build_usage_metadata()`, and `to_durable_record()` explicitly separating provider-reported metrics, application latency, `unknown` usage (`None`, never `0`), and `is_cost_estimate=True`.
- `api/app/ai/observability.py` — Sanitized audit logger (`ruumivo.api.ai`) recording only request/timing/usage identifiers and never keys, prompts, signed URLs, or image bytes.

---

## 5. Error Classification & Retry Safety Contract

| Error Class | Code | HTTP | `outcome_uncertain` | `safe_to_auto_retry` | Semantics |
| :--- | :--- | :---: | :---: | :---: | :--- |
| `AIDisabledError` | `AI_DISABLED` | `503` | `False` | `False` | `AI_ENABLED=false` kill-switch active |
| `AIConfigurationInvalidError` | `AI_CONFIGURATION_INVALID` | `503` | `False` | `False` | Pending provider approval, missing credentials, invalid env config |
| `AIProviderUnavailableError` | `AI_PROVIDER_UNAVAILABLE` | `503` | Caller-set | Confirmed pre-dispatch only | Upstream 5xx (uncertain) vs pre-connect transport refusal (safe retry if `ai_max_retries > 0`) |
| `AIAuthenticationFailedError` | `AI_AUTHENTICATION_FAILED` | `503` | `False` | `False` | Upstream vendor 401/403 key/IAM rejection |
| `AIModelUnsupportedError` | `AI_MODEL_UNSUPPORTED` | `422` | `False` | `False` | Unknown model, unsupported mask/seed/ratio/format, or test adapter in production |
| `AIInvalidInputError` | `AI_INVALID_INPUT` | `422` | `False` | `False` | Bad image format, unstripped EXIF, byte limit, output limit, signed URL leak in prompt |
| `AIRateLimitedError` | `AI_RATE_LIMITED` | `429` | `False` | `True` (bounded) | Upstream 429 throttle; emits capped `Retry-After` |
| `AIRequestTimeoutError` | `AI_REQUEST_TIMEOUT` | `504` | `True` (default) | `False` | Timeout after outbound dispatch — never blindly re-billed |
| `AIContentRejectedError` | `AI_CONTENT_REJECTED` | `422` | `False` | `False` | Provider safety/moderation block |
| `AIInvalidResponseError` | `AI_INVALID_RESPONSE` | `502` | `False` | `False` | Malformed JSON, schema violation, invalid/oversized image bytes, SSRF failure |
| `AIQuotaExceededError` | `AI_QUOTA_EXCEEDED` | `429` | `False` | `False` | Upstream or platform quota cap reached |
| `AIBudgetExceededError` | `AI_BUDGET_EXCEEDED` | `429` | `False` | `False` | Spend circuit-breaker stop |
| `AIOutcomeUnknownError` | `AI_OUTCOME_UNKNOWN` | `502` | `True` | `False` | Post-dispatch interrupt or unhandled error — blocks automatic duplicate retry |

---

## 6. Background Worker Compatibility & Cost/Privacy Boundaries

- **Worker Readiness:** Adapters accept only explicit `Settings` + `TrustedImageInput` bytes and run cleanly inside synchronous worker `asyncio.Runner()` contexts without FastAPI `Request` objects or user Supabase JWTs, releasing resources cleanly via `await registry.aclose()`.
- **Pre-Launch Guardrails Required Before Live Activation (`PART 12.3+`):**
  - Durable PostgreSQL per-user quotas & billing circuit breakers (config flags alone are insufficient for production cost control).
  - Itemized India DPDP Act 2023 notice & unbundled user consent before any real customer room photo leaves private `room-originals` storage.

---

## 7. Automated Verification Results (`2026-12-17`)

- **Backend Python Unit & Regression Suite:** `cd api && .venv/bin/python -m unittest discover -s tests -v` -> **`140/140` passed (`10.330s`)** (`21` new `tests/ai/*` tests covering config defaults, missing credentials, redaction, EXIF/byte/SSRF guards, capability rejection, JSON/image validation, missing usage telemetry, all `13` error codes, uncertain billable retry blocking, log hygiene, production lock on test adapters, worker `asyncio.Runner`, and `/api/v1/health` with AI disabled + all `119` existing auth/project/room/image/Redis worker tests).
- **Python Lockfile & Static Hygiene:** `cd api && uv lock --check` passed (`46` packages); `compileall` + AST check confirmed zero unapproved AI SDK imports (`google.genai`, `openai`, `anthropic`, `torch`, `diffusers`, `langchain`); FastAPI `lifespan` startup/shutdown and `python -m app.jobs.worker --help` passed.
- **Frontend Regression Checks:** `cd web && npm run typecheck && npm run lint && npm test` -> **passed** (`0` TS/ESLint errors, `8/8` `security-regression.test.mjs` passed).
- **Live AI Provider Verification:** **Not executed (`0` live vendor calls)** — blocked pending explicit provider/model approval, backend Postgres readiness, API credentials, and live-test authorization.
