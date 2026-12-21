# AI Furniture Color, Material, Texture & Finish Customization (`PART 14.5`)

Status: **Implemented offline / fail-closed** (`AI_FURNITURE_COLOR_ENABLED=false`, `AI_FURNITURE_MATERIAL_ENABLED=false`, `AI_FURNITURE_TEXTURE_ENABLED=false`, `AI_FURNITURE_FINISH_ENABLED=false`). Live AI execution remains disabled pending approved external image-editing provider verification, `ai_processing_rights` enforcement, live PostgreSQL/Storage/Redis infrastructure, and authorized visual evaluation.

## Operations & Schema
Extends the Room Customization Engine with one appearance operation per edit request:
- `change_color` (`CATALOGUE_ATTRIBUTE_CODES["change_color"] = "color"`)
- `change_material` (`"material"`)
- `change_texture` (`"texture"`; forward-only migration [20261221000200_add_change_texture_operation.sql](file:///home/rudra/Music/arya%20yadav%20project/supabase/migrations/20261221000200_add_change_texture_operation.sql) adds `'change_texture'` to `der_operation_type_valid`)
- `change_finish` (`"finish"`)

Zero duplicate material database is introduced — all attribute codes align with `public.furniture_attribute_definitions`.

## Architecture & Pipeline
Implemented in [appearance.py](file:///home/rudra/Music/arya%20yadav%20project/api/app/ai/customization/appearance.py):
- `MaterialCompatibilityService`
- `FurnitureAppearanceValidator`
- `FurnitureAppearancePromptBuilder`
- `FurnitureAppearanceQualityService`
- `FurnitureAppearanceOrchestrator`
- `FurnitureAppearanceService`

Reuses `EditRegionPreparationService` (Pillow binary PNG rectangular mask, `rectangular_region_only`), `FurnitureReplacementQualityService`, `CustomizationSessionService.append_revision` (`recognition_state="refresh_required"`, `advance_current_if_parent_matches=can_publish`), `SpendingAuthorizerProtocol`, `ProviderExecutionIntentRecord`, and existing `/api/v1/customization-sessions/{session_id}/edits*` endpoints + CSRF-guarded Next.js proxies.

## Execution Stages (No Fake Percentages)
`validating_request -> preparing_source_image -> preparing_edit_region -> constructing_prompt -> editing_image -> validating_output -> evaluating_geometry -> evaluating_appearance -> persisting_revision -> completed`

## Configuration Flags (`api/app/core/config.py`)
- `AI_FURNITURE_COLOR_ENABLED=false`
- `AI_FURNITURE_MATERIAL_ENABLED=false`
- `AI_FURNITURE_TEXTURE_ENABLED=false`
- `AI_FURNITURE_FINISH_ENABLED=false`
- `AI_APPEARANCE_EDIT_MAX_OUTPUTS=1`
- `AI_APPEARANCE_EDIT_MAX_RETRIES=0`
- `AI_APPEARANCE_EDIT_TIMEOUT_SECONDS=120`
- `AI_APPEARANCE_EDIT_LIVE_TESTS_ENABLED=false`

## Provider Capabilities & Safety Controls
Requires `mask_editing`, `localized_appearance_edit`, `aspect_ratio_preservation`, plus operation-specific `color_conditioning`, `material_reference_conditioning`, `texture_editing`, or `finish_editing`. Only `deterministic_test / ruumivo-test-image-v1` (`allow_in_production=False`) is registered.

- Worker task `"customize_furniture_appearance"` (`allow_in_production=False`, `auto_retry_allowed=False`) fails closed with `PermanentTaskError(code="appearance_edit_disabled")`.
- Provider execution intent is recorded **before** dispatch; uncertain timeouts transition to `reconciliation_required` with zero auto-retries.
- Swatch selection in the UI never triggers paid AI requests or overlays CSS color filters onto room images.

## Honest Visual Evaluation & Limitations
- Digital HEX swatches are illustrative targets only — lighting, shadows, and shading prevent guaranteeing exact HEX reproduction.
- Visual material/texture/finish options do not infer actual material composition or guarantee manufacturing/physical modification compatibility.
- **Visual evaluation status:** Not performed in this environment (no approved external editing provider or authorized visual evaluation session).
