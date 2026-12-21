# AI Furniture Removal (`PART 14.4`)

Status: **Implemented offline / fail-closed** (`AI_FURNITURE_REMOVAL_ENABLED=false`). Live AI execution remains disabled pending approved external inpainting/removal provider verification, live PostgreSQL/Storage/Redis infrastructure, and authorized visual quality evaluation.

## Typed Request Contract (`FurnitureRemovalRequest`)
- `operation_type`: `"remove_furniture"`
- `customization_session_id`, `source_revision_id`
- `selection_context`: validated `FurnitureSelectionContext` (recognized object or manual rectangular region matching exact source revision & `source_image_identity`)
- `background_preservation_preferences`: `preserve_surrounding_furniture`, `preserve_flooring_pattern`, `preserve_wall_texture`, `preserve_lighting_and_shadows`, `preserve_perspective`
- `user_notes` (sanitized untrusted text, `<= 300` chars)
- `idempotency_key`, `consent_accepted`

## Architectural Protection Policy
`FurniturePlacementValidator.validate_removal_target` rejects:
- Recognized or manual labels matching `PROTECTED_ARCHITECTURAL_LABELS` (walls, doors, windows, ceiling, flooring, stairs, pillars, columns, beams, outlets, vents, plumbing, walkways, fixed utilities) with `400 PROTECTED_ELEMENT_REMOVAL_FORBIDDEN`.
- Manual or recognized bounding boxes overlapping known protected elements (`>= 10%` overlap ratio) with `400 REMOVAL_OVERLAPS_PROTECTED_ELEMENT`.
- Removal is never permitted to perform unrestricted structural demolition.

## Background Reconstruction Disclosure
Newly visible surfaces behind removed furniture are **AI-generated plausible background reconstruction, NOT recovery of the actual previously hidden room surfaces**. This disclaimer is embedded in `FurnitureRemovalPromptBuilder`, returned in `background_reconstruction_note`, and displayed in the confirmation dialog and result comparison UI.

## Provider Capabilities & Worker Guardrails
Requires: `supports_mask_editing`, `supports_region_instructions`, `supports_aspect_ratio_preservation`, `supports_object_removal`, and `supports_inpainting`. Registered worker task `"edit_room_furniture"` (`allow_in_production=False`, `auto_retry_allowed=False`) fails closed with `PermanentTaskError(code="furniture_edit_disabled")`. Provider execution intent is recorded prior to network dispatch; uncertain timeouts transition to `reconciliation_required` with zero auto-retries.
