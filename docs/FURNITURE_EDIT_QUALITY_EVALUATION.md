# Furniture Edit Quality Evaluation (`PART 14.4`)

`FurnitureEditQualityService` strictly separates:
1. `technical_validation_status`: `"passed" | "failed" | "not_evaluated"` (non-empty payload `<= 15 MiB`, Pillow decode, `JPEG`/`PNG`/`WEBP` format, source aspect-ratio compatibility within `0.08`).
2. `geometry_validation_status`: `"accepted" | "review_required" | "rejected" | "not_evaluated"`.
3. `edit_quality_status`: `"accepted" | "review_required" | "rejected" | "not_evaluated"`.

## Operation-Specific Criteria Checklists
- **`add_furniture` (`ADDITION_QUALITY_CRITERIA`):**
  1. `intended_furniture_presence`
  2. `approximate_reference_appearance`
  3. `placement_consistency`
  4. `relative_scale_plausibility`
  5. `floor_contact`
  6. `lighting_and_shadow_coherence`
  7. `preservation_of_unrelated_objects`
- **`remove_furniture` (`REMOVAL_QUALITY_CRITERIA`):**
  1. `intended_object_absence`
  2. `plausible_background_reconstruction`
  3. `flooring_and_wall_continuity`
  4. `preservation_of_surrounding_furniture`
  5. `absence_of_obvious_visual_artifacts`

## Publication & Honesty Policy
- Revision `current_revision_id` advances **only** when `technical == "passed"`, `geometry == "accepted"`, and `edit_quality == "accepted"` AND the session parent revision has not changed concurrently (`advance_current_if_parent_matches=can_publish`).
- Every new revision initializes `recognition_state="refresh_required"` so stale coordinates from prior revisions cannot be reused without explicit refresh.
- No visual quality scores or mocked pass claims are fabricated. When no separately authorized vision evaluator runs, `evaluation_method="deterministic_only"` and `edit_quality_status="not_evaluated"`.

## Visual Evaluation Status in This Environment
**Not performed.** No approved external image-editing provider or authorized live visual evaluation session exists yet.
