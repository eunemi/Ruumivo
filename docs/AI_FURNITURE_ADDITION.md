# AI Furniture Addition (`PART 14.4`)

Status: **Implemented offline / fail-closed** (`AI_FURNITURE_ADDITION_ENABLED=false`). Live AI execution remains disabled pending approved external image-editing provider verification, `ai_processing_rights` enforcement on catalogue reference imagery, live PostgreSQL/Storage/Redis infrastructure, and authorized visual quality evaluation.

## Architecture & Pipeline
`Selection -> Request Validation -> Spending Authorization -> Edit Region Preparation -> AI Image Editing -> Output Validation -> Geometry Evaluation -> Edit Quality Evaluation -> Immutable Design Revision`

Implemented in [edits.py](file:///home/rudra/Music/arya%20yadav%20project/api/app/ai/customization/edits.py), reusing:
- `EditRegionPreparationService` (Pillow binary PNG rectangular mask, `mask_semantics="rectangular_region_only"`, NOT segmentation)
- `FurnitureReplacementQualityService` (deterministic decode, format, size <= 15 MiB, aspect ratio tolerance `0.08`)
- `CustomizationSessionService.append_revision` (immutable branching DAG, `recognition_state="refresh_required"`, `advance_current_if_parent_matches=can_publish`)
- `SpendingAuthorizerProtocol` and `ReplacementTimeoutUncertainError`

## Typed Request Contract (`FurnitureAdditionRequest`)
- `operation_type`: `"add_furniture"`
- `customization_session_id`, `source_revision_id`, `source_image_identity`
- `placement_region`: `NormalizedBoundingBox` (`>= 0.04` normalized width/height)
- `product_id`, `variant_id`, `reference_image_id`
- `relative_size_preference`: `"compact" | "standard" | "generous" | "auto"`
- `orientation_preference`: `"front" | "angled_left" | "angled_right" | "facing_center" | "against_wall" | "auto"`
- `user_notes` (sanitized untrusted text, `<= 300` chars)
- `idempotency_key`, `consent_accepted`

`extra="forbid"` rejects arbitrary providers, models, URLs, masks, prompts, or client-supplied prices.

## Provider Capabilities & Flags
Requires: `supports_mask_editing`, `supports_region_instructions`, `supports_aspect_ratio_preservation`, `supports_reference_image_edit`, and `supports_object_addition`. Only `deterministic_test / ruumivo-test-image-v1` (`allow_in_production=False`) is registered.

Config defaults (`api/app/core/config.py`):
- `AI_FURNITURE_ADDITION_ENABLED=false`
- `AI_FURNITURE_EDIT_MAX_OUTPUTS=1`
- `AI_FURNITURE_EDIT_MAX_RETRIES=0`
- `AI_FURNITURE_EDIT_TIMEOUT_SECONDS=120`
- `AI_FURNITURE_EDIT_LIVE_TESTS_ENABLED=false`

## Placement Warnings & Limitations
`FurniturePlacementValidator.validate_addition_region` checks overlap with known protected elements (`>= 25%` blocking on execution, warning/blocking on estimate) and existing furniture (`>= 15%` warning). All warnings set `basis="image_observation_only"`. Placement guides are labeled **not to scale** — Ruumivo does not guarantee physical fit, dimensions, structural safety, or exact product reproduction.
