# AI Furniture Recognition (`PART 13.12`)

> **Status:** `CONDITIONAL PASS` — Architecture, fail-closed contracts, migration SQL, worker task, offline tests, and frontend discovery UI are prepared. **Live vision analysis is DISABLED by default** (`AI_FURNITURE_RECOGNITION_ENABLED=false`) pending external AI provider approval, spending authorization, DPDP consent ledger persistence, and live PostgreSQL/Storage/Redis wiring.

## 1. Current Provider Reality
- No external vision AI provider SDK (`vertex_ai`, `google_gemini`, `openai`, `anthropic`, `bfl`, `stability`) is approved or installed in `api/`. Only the offline `deterministic_test` stub exists in `api/app/ai/capabilities.py`.
- No unapproved ML dependencies (`PyTorch`, `TensorFlow`, `YOLO`, `CLIP`, `OpenCV`, or vector databases) are installed.
- `FurnitureRecognitionService` accepts only an injected `VisionObjectDetector` protocol instance and raises `RuntimeError` when unconfigured.

## 2. Schemas & Contracts
Implemented in [contracts.py](file:///home/rudra/Music/arya%20yadav%20project/api/app/ai/furniture_recognition/contracts.py) and mirrored in [furniture-recognition.ts](file:///home/rudra/Music/arya%20yadav%20project/web/src/types/furniture-recognition.ts):
- Schema version: `furn-rec-v1.0.0`
- Recognition policy version: `rec-policy-v1.0.0`
- `NormalizedBoundingBox`: Optional relative coordinates `[0, 1]` enforcing `width > 0`, `height > 0`, `x + width <= 1.0001`, and `y + height <= 1.0001`. Invalid provider boxes are dropped and recorded in `uncertainty_notes` — coordinates are **never fabricated**.
- `DetectedFurnitureObject`: Captures label, optional active `category_id`, candidate cues (colors, materials, finishes, shape, styles), `relative_size` (`compact | medium | large | unknown`), optional `bounding_box`, `visibility_status`, `occlusion_status`, and `uncertainty_notes`. Manufacturer SKUs and physical room dimensions are never inferred or preserved.
- `FurnitureRecognitionResult`: Stores design ID, `source_image_identity`, provider/model provenance, run status, bounded object list (`ai_furniture_max_objects=25`), and `analysis_limitations`.

## 3. Normalization & Fail-Closed Guardrails
Implemented in [services.py](file:///home/rudra/Music/arya%20yadav%20project/api/app/ai/furniture_recognition/services.py):
- `FurnitureObjectNormalizer.normalize_objects()` maps raw labels strictly against active catalogue category slugs. Unknown labels retain `category_id=None` and emit an uncertainty note rather than forcing an inaccurate category.
- Truncates detections exceeding `max_objects` and records the truncation limitation.
- Always appends the limitation: *"Physical furniture dimensions cannot be reliably inferred from a single room image."*

## 4. Database Persistence, Privacy & RLS
Migration: [20261220000900_ai_furniture_recognition_and_matching.sql](file:///home/rudra/Music/arya%20yadav%20project/supabase/migrations/20261220000900_ai_furniture_recognition_and_matching.sql) (NOT executed in this workspace — no live PostgreSQL server or `supabase` CLI present):
- `public.furniture_recognition_runs`: User-owned (`user_id`), scoped to `generated_designs(id)` + `source_image_identity`, optional `background_jobs(id)` and `ai_usage_records(id)`, unique partial idempotency index `(user_id, idempotency_key)`.
- `public.recognized_furniture_objects`: Child of `furniture_recognition_runs` with optional `furniture_categories(id)` FK, JSONB bounding box shape constraint, visibility/occlusion checks.
- Private owner-scoped RLS (`auth.uid() = user_id`), `REVOKE ALL` from `PUBLIC, anon, authenticated`, `SELECT`-only grant to `authenticated`, `ALL` to `service_role`. Zero exposure to public catalogue endpoints.

## 5. Worker Task, Cost Controls & Reuse
- Worker entry: `"recognize_design_furniture"` in [recognize_design_furniture.py](file:///home/rudra/Music/arya%20yadav%20project/api/app/jobs/tasks/recognize_design_furniture.py) and [registry.py](file:///home/rudra/Music/arya%20yadav%20project/api/app/jobs/registry.py) with `allow_in_production=False`, `auto_retry_allowed=False`, and fail-closed flag check (`ai_furniture_recognition_enabled`).
- `FurnitureRecognitionOrchestrator.run_or_reuse()` keys runs by `(design_id, source_image_identity, policy_version)` so identical designs reuse existing detections instead of issuing repeat paid vision calls.
- `POST /api/v1/designs/{design_id}/furniture-recognition` enforces `get_current_user`, `Cache-Control: private, no-store`, `503` when disabled, and `400 CONSENT_REQUIRED` when `consent_accepted=False`.

## 6. Evaluation Methodology & Known Limitations
- **Not evaluated on real room images:** Zero live AI provider calls were executed, so **no detection precision/recall or latency numbers are claimed**.
- Before production enablement, stakeholders must approve a vision provider, DPDP consent ledger integration, cost reservation wiring, and an offline evaluation set of representative Indian and international room photographs covering occlusion, lighting variance, and unmapped decor items.
