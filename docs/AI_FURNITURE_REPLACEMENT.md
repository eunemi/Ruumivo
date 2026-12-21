# AI Furniture Replacement Engine (`PART 14.3`)

> **Status:** `CONDITIONAL PASS` — Modular replacement pipeline, rectangular Pillow mask generator, injection-safe prompt builder, separate AI-processing rights validation, spending reservation hooks, fail-closed worker task & APIs, frontend workflow panels, and offline deterministic tests are implemented. **Live AI replacement remains DISABLED** (`AI_ROOM_CUSTOMIZATION_ENABLED=false`, `AI_FURNITURE_REPLACEMENT_ENABLED=false`, `AI_FURNITURE_REPLACEMENT_MAX_RETRIES=0`) pending external editing provider approval, verified AI-processing image rights, live DB/Storage/Redis wiring, and authorized visual evaluation.

## 1. Pipeline & Service Boundaries ([replacement.py](file:///home/rudra/Music/arya%20yadav%20project/api/app/ai/customization/replacement.py))
- `FurnitureReplacementValidator`: Enforces emergency disable, flags, consent, ownership, active session, source revision & image identity match, product/variant relation, category compatibility, **separate `ai_processing_rights == "authorized"` check** (display rights alone are rejected!), and provider capabilities (`supports_reference_image_edit` + `supports_mask_editing`).
- `EditRegionPreparationService`: Generates binary grayscale PNG rectangular masks via installed **Pillow** (`white = editable`, `black = preserve`, max `2048px`), explicitly tagged `mask_semantics = "rectangular_region_only"`. Zero SAM/OpenCV/ControlNet/PyTorch dependencies installed.
- `FurnitureReplacementPromptBuilder`: Versioned (`repl-prompt-v1.0.0`), delimiter-isolated (`UNTRUSTED_PRODUCT_DATA`, `UNTRUSTED_USER_NOTES`), filters prompt-injection attempts, and locks mandatory architectural elements (`walls`, `doors`, `windows`, `ceiling`, `flooring_geometry`, `fixed_utilities`, `camera_perspective`).
- `FurnitureReplacementQualityService`: Separates deterministic decoding/aspect checks from visual quality evaluation.
- `FurnitureReplacementOrchestrator` / `FurnitureReplacementService`: Executes all 11 durable stages, checks idempotency fingerprints, reserves spending before `editing_image`, marks timeouts as `reconciliation_required` (`max_retries = 0`, zero auto-retry), appends immutable revisions (`recognition_state = "refresh_required"`), and preserves newer user selections if the user switched revisions during execution.

## 2. Actual Provider Capability Status
Only `deterministic_test / ruumivo-test-image-v1` (`allow_in_production = False`) is registered in [capabilities.py](file:///home/rudra/Music/arya%20yadav%20project/api/app/ai/capabilities.py). No external third-party image-editing provider is active.

## 3. Authenticated Endpoints & Worker Task
- Worker task: `"replace_design_furniture"` in [replace_design_furniture.py](file:///home/rudra/Music/arya%20yadav%20project/api/app/jobs/tasks/replace_design_furniture.py) (`allow_in_production = False`, `auto_retry_allowed = False`).
- Endpoints in [customization.py](file:///home/rudra/Music/arya%20yadav%20project/api/app/api/v1/endpoints/customization.py) (`Cache-Control: private, no-store`):
  - `POST /api/v1/customization-sessions/{session_id}/edits/estimate`
  - `POST /api/v1/customization-sessions/{session_id}/edits` (`HTTP 202`, `503` disabled, `400 CONSENT_REQUIRED`)
  - `GET /api/v1/customization-sessions/{session_id}/edits`
  - `GET /api/v1/customization-sessions/{session_id}/edits/{edit_id}`
  - `POST /api/v1/customization-sessions/{session_id}/edits/{edit_id}/cancel`
- Matching CSRF-guarded Next.js proxy routes under `web/src/app/api/designer/customization-sessions/[sessionId]/edits/**`.
