# Ruumivo — Vision AI Room Understanding Engine

> **Status:** **Provider-Independent Engine & Deterministic Verification Implemented (`0.1.0` — `CONDITIONAL PASS`)**
> **Implementation Scope (`PART 12.3`):** Structured room analysis schemas (`v1.0.0`), injection-resistant instructions (`v1.0.0`), authorization/consent/photo-hash pre-checks (`RoomAnalysisService`), Pillow pixel color sampling, non-overridable mandatory architectural preservation rules, `11` synthetic room scenarios + hostile response filters, `16` dedicated new unit/security tests (total `37` in `tests/ai/`, `156/156` backend tests passing), and worker compatibility are implemented and verified offline.
> **Blockers Keeping Live Execution Disabled:** External AI provider approval (`vertex_ai` / `gemini-2.5-flash` and `openai` / `gpt-4.1-mini`) & SDK installation remain **pending**, `PART 11.9` live PostgreSQL/Supabase migration execution remains **pending**, durable DPDP user-consent persistence does **not** exist yet (`web/src/components/auth/signup-form.tsx` notes consent as a future prerequisite), and `RoomImageStorageGateway` ([api/app/integrations/storage.py](../api/app/integrations/storage.py)) does not yet expose a server-side binary downloader method for `room-originals`. Image generation, furniture matching, and public AI endpoints are **not** implemented.

---

## 1. Room Understanding Architecture (`api/app/ai/room_understanding/`)

Built cleanly atop the `PART 12.2` provider-independent AI integration layer ([docs/AI_PROVIDER_INTEGRATION.md](./AI_PROVIDER_INTEGRATION.md)) using Python `3.12`, Pydantic `2.14.4`, `Pillow 13.0.0`, and zero unauthorized computer vision libraries (`No OpenCV / PyTorch / YOLO`):

- [schemas.py](../api/app/ai/room_understanding/schemas.py) — Strict `extra="forbid"` versioned contracts (`ROOM_ANALYSIS_SCHEMA_VERSION = "1.0.0"`) aligned to `public.rooms` taxonomy (`RoomType` + `"unknown"`).
- [instructions.py](../api/app/ai/room_understanding/instructions.py) — Versioned instruction builder (`ROOM_ANALYSIS_INSTRUCTION_VERSION = "1.0.0"`) enforcing grounding, anti-hallucination, privacy, and `[UNTRUSTED_CONTEXT_HINT]` delimiter isolation.
- [provenance.py](../api/app/ai/room_understanding/provenance.py) — Immutable `RoomAnalysisProvenance` linking output to `source_image_sha256`, storage key, pixel dimensions, schema/instruction versions, model/provider IDs, `provider_request_id`, and `analyzed_at`.
- [validation.py](../api/app/ai/room_understanding/validation.py) — `validate_and_normalize_analysis()`, `MANDATORY_APPLICATION_PRESERVATION_RULES`, `ROOM_ANALYSIS_DISCLAIMER`, `build_room_type_comparison()`, and Pillow-based `extract_deterministic_pixel_colors()`.
- [service.py](../api/app/ai/room_understanding/service.py) — Stateless `RoomAnalysisService`, `RoomAnalysisContext`, `RoomAnalysisResult`, and `RoomImageByteSource` protocol.

---

## 2. Vision Provider & Model Status

| Role | Provider & Model | Status in `PART 12.3` | Notes |
| :--- | :--- | :--- | :--- |
| **Offline Deterministic Verification** | `deterministic_test` / `ruumivo-test-vision-v1` | **Active (Non-production only, `is_simulated=True`)** | Validates end-to-end orchestration, provenance, logging, and worker compatibility without network/API spend |
| **Proposed Production Primary** | `vertex_ai` / `gemini-2.5-flash` | **Proposed — Pending Approval & SDK Install** | Selected candidate in `PART 12.1`; blocked behind `AIConfigurationInvalidError` until approved |
| **Proposed Production Fallback** | `openai` / `gpt-4.1-mini` | **Proposed — Pending Approval & SDK Install** | Secondary fallback candidate in `PART 12.1`; blocked until approved |

---

## 3. Input Authorization, Privacy & Storage Integrity (`RoomAnalysisService`)

`RoomAnalysisService.analyze_room(context)` enforces fail-closed security gates **before** touching storage or AI providers:
1. **Ownership & Linking:** Confirms `context.project.user_id == context.user_id` (`ProjectNotFoundError`) and `context.room.project_id == context.project.id` (`RoomNotFoundError`).
2. **Archived Project Protection:** Blocks analysis on `project.status == "archived"` (`ProjectStateConflictError`).
3. **Active Canonical Photo Check:** Requires non-null `room.original_image_path` passing `is_valid_owned_room_image_path()` (`RoomImageNotFoundError`). Remote URLs or traversal paths are rejected.
4. **Explicit AI Consent Gate:** Fails with `AuthorizationForbiddenError(code="ai_consent_required")` whenever `context.has_verified_ai_consent` is `False` — guaranteeing **zero** storage reads or AI transmissions without consent.
5. **Kill-Switch & Provider Gate:** Resolves `AIProviderRegistry.get_vision_provider()` (`AI_ENABLED=false` raises `AIDisabledError`).
6. **Immutable Source Hash Binding:** Validates retrieved JPEG/PNG/WebP bytes via `validate_trusted_input_image(..., require_stripped_metadata=True)` (enforcing Pillow dimension/DecompressionBomb bounds, byte caps, and zero EXIF/GPS/XMP tags) and rejects stale analysis requests whenever `context.expected_source_sha256 != trusted_image.sha256` (`ImageStateConflictError`).
7. **Storage Blocker Documented:** `RoomImageByteSource` abstracts byte retrieval so existing private bucket tests stay clean; adding an authenticated server download helper (`RoomImageStorageGateway.download_room_jpeg`) and durable DPDP consent ledger remains required before enabling live customer photo analysis.

---

## 4. Structured Schema, Taxonomies & Safeguards

### 4.1 Supported Categories & Boundaries
- **Room Classification:** Uses approved `RoomType` values (`living_room`, `bedroom`, `kitchen`, `dining_room`, `home_office`, `bathroom`, `balcony`, `other`) plus `"unknown"` (`AnalyzedRoomType`). `build_room_type_comparison()` preserves user-selected `room.room_type` untouched and records `matches_user_selection` / `mismatch_note` cleanly when AI differs or outputs `"unknown"`.
- **Architecture, Openings, Ceiling & Flooring:** Typed `ArchitecturalFeatureObservation`, `OpeningObservation` (with `count_is_uncertain` for occluded frames), `CeilingAnalysis`, and `FlooringAnalysis` reject fabricated depths/heights and distinguish appearance (`"wood_like"`, `"stone_like"`) from verified construction specs.
- **Furniture, Lighting & Materials:** `RoomItemObservation`, `LightingAnalysis`, and `VisibleMaterialObservation` track categories, fixity (`"fixed"`, `"movable"`, `"unknown"`), visibility, lighting appearance, and uncertainty without inventing SKU models, prices, lux values, or electrical modifications.
- **Dominant Colors (Clean Source Separation):**
  - Model estimates carry `source = "vision_model_estimate"`.
  - `extract_deterministic_pixel_colors()` downsamples validated pixels (`64x64`) via Pillow `MEDIANCUT` quantization and outputs up to `4` deduplicated clusters tagged `source = "deterministic_pixel_sample"` alongside explicit lighting/white-balance limitation notes (`Never paint codes`).
- **Spatial Understanding:** Uses image-relative location enums (`"left_of_frame"`, `"center_frame"`, `"near_window"`, etc.) and purely optional `[0.0..1.0]` normalized bounding boxes (`OptionalNormalizedRegion`). Real-world coordinates or measurements are forbidden.
- **Structural Preservation:** `MANDATORY_APPLICATION_PRESERVATION_RULES` appends `9` immutable rules (windows, doors, camera perspective, walls, ceiling, floor, fixed features, no unsupported openings, proportions) that AI outputs cannot disable or alter.
- **Suitability & Contradictions:** `validate_and_normalize_analysis()` rejects malformed JSON, unsupported enums, `>25` furniture items, `>600`-char descriptions, injection scripts/URLs, PII (emails, phone numbers, ID patterns), exact dimensions (`ft`, `sq ft`, `cm`, `meters`), load-bearing/demolition claims, commercial prices, and hard contradictions (`non_room_photograph` marked `"suitable"`, `"no windows"` paired with a `"window"` entry), while conservatively tightening optimistic `"suitable"` responses down to `"limited"` / `"unsuitable"` when blur/low-light/occlusion flags exist.

---

## 5. Worker Compatibility & Observability

- **Session-Free Worker Execution:** Verified via `asyncio.Runner` (`test_background_worker_asyncio_runner_execution_without_http_session`). Requires zero browser sessions, user JWTs, or DB connection mutations; clamps timeouts against `settings.ai_request_timeout_seconds`, keeps `AI_MAX_RETRIES=0`, and preserves uncertain-outcome retry locks (`AIRequestTimeoutError`, `AIOutcomeUnknownError`).
- **Sanitized Logging:** Logs only safe metadata (`project_id`, `room_id`, `provider`, `model`, `suitability`, `simulated`, `sha256_prefix`), excluding images, prompts, `design_notes`, storage paths/URLs, and full JSON analysis payloads.

---

## 6. Illustrative Synthetic Room Analysis JSON (`Simulated Fixture`)

> **Disclaimer:** Illustrative test fixture JSON from [room_understanding_fixtures.py](../api/tests/ai/room_understanding_fixtures.py) — **not** produced by a live vision model.

```json
{
  "schema_version": "1.0.0",
  "room_type": {
    "detected_room_type": "living_room",
    "supporting_observations": ["Synthetic fixture sofa and window frame visible."],
    "is_multi_purpose": false,
    "secondary_room_type": null,
    "uncertainty_note": "Synthetic fixture payload; not live AI observation."
  },
  "room_description": "Synthetic offline test living room photograph with seating and daylight window.",
  "image_quality": {
    "suitability": "suitable",
    "issues": [],
    "assessment_summary": "Synthetic test image assessment.",
    "guidance_for_user": null
  },
  "openings": [
    {
      "opening_type": "window",
      "location": "left_of_frame",
      "frame_characteristics": "Standard framed window opening.",
      "visibility": "clearly_visible",
      "wall_relationship": "Set into left exterior wall.",
      "preservation_constraint": "Preserve opening placement.",
      "count_is_uncertain": false,
      "uncertainty_note": null,
      "approximate_region": null
    }
  ],
  "ceiling": {
    "ceiling_type": "flat_ceiling",
    "additional_features": [],
    "apparent_color": "Off-White",
    "visible_condition_note": "Plain ceiling surface in upper frame.",
    "uncertainty_note": null
  },
  "flooring": {
    "material_appearance": "tile",
    "apparent_color": "Warm Ivory",
    "pattern_description": "Grid tile-like appearance.",
    "visible_condition_note": "Visible along foreground perimeter.",
    "uncertainty_note": "Exact composition cannot be verified visually."
  },
  "existing_furniture": [
    {
      "category": "sofa",
      "description": "Upholstered three-seater sofa in center frame.",
      "location": "center_frame",
      "apparent_color": "Warm Gray",
      "apparent_material": "fabric",
      "visibility": "clearly_visible",
      "fixity": "movable",
      "uncertainty_note": null,
      "approximate_region": null
    }
  ],
  "lighting": {
    "lighting_condition": "natural_daylight",
    "overall_description": "Balanced daylight entering from left window.",
    "visible_light_sources": ["Daylight opening"],
    "brightness_category": "moderate",
    "color_temperature_appearance": "neutral",
    "apparent_shadow_direction": "Right foreground",
    "lighting_opportunities": ["Add layered warm task lighting."],
    "uncertainties": []
  },
  "uncertainties": ["Area behind camera frame is unobservable."],
  "analysis_limitations": ["Synthetic fixture output only — not an actual model inspection."]
}
```

---

## 7. Verification Results (`2026-12-18`)

- **Backend Python Suite (`cd api && .venv/bin/python -m unittest discover -s tests -v`):** **`156/156` passed (`11.357s`)** — includes **`37/37` `tests/ai/*` tests** (`16` new `test_room_analysis_{schema,validation,service,security}.py` tests + `21` provider-foundation tests across `11` synthetic room scenarios and `10` hostile/malformed/contradictory scenarios) plus all `119` existing auth/project/room/image/Redis worker tests.
- **Dependency & Static Checks:** `uv lock --check` passed (`46` packages locked, `0` unapproved dependencies added); `compileall` and AST scans confirmed zero OpenCV/PyTorch/TensorFlow/YOLO or external AI SDK imports.
- **Frontend Regression Checks (`cd web && npm run typecheck && npm run lint && npm test`):** Passed cleanly (`0` TS/ESLint errors, `8/8` security regression tests).
- **Live Vision Evaluation:** **Not executed (`0` live calls, `$0.00` spent)** — blocked pending provider/model approval, backend Postgres readiness, DPDP consent ledger, server-side binary storage retrieval, and live-test authorization.

---

## 8. Known Limitations & Future Prerequisites (`PART 12.4+`)

1. Single-image monocular analysis cannot verify exact measurements, concealed plumbing/electrical lines, structural walls, or material composition; outputs represent visual estimates only.
2. Future prerequisites before enabling live customer runs: (a) stakeholder provider approval & SDK setup, (b) live Supabase migrations (`PART 11.9`), (c) durable DPDP user-consent persistence + API verification, (d) `RoomImageStorageGateway` server-side JPEG downloader implementing `RoomImageByteSource`, (e) `PART 12.4` prompt engineering engine, and (f) durable DB persistence (`room_analyses` / `room_redesigns`) + approved worker task registration.
