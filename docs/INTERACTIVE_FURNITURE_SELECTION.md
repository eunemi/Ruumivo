# Interactive Furniture Selection (`PART 14.2`)

> **Status:** `CONDITIONAL PASS` — Interactive bounding-box overlay, manual rectangular region drawing/moving/resizing (plus keyboard step alternative), catalogue replacement candidate picker, versioned `FurnitureSelectionContext`, validation API endpoint, revision invalidation, and offline tests are implemented inside the existing `PART 14.1` `CustomizationWorkspace`. All AI editing operations remain **disabled**, and live PostgreSQL/Storage/recognition provider integration remains pending.

## 1. Workspace Architecture
Extended [customization-workspace.tsx](file:///home/rudra/Music/arya%20yadav%20project/web/src/components/designer/customization/customization-workspace.tsx) (no competing route):
- Desktop (`lg+`): Top `FurnitureSelectionToolbar`, Left `FurnitureObjectList`, Center `FurnitureSelectionCanvas`, Right `SelectedFurniturePanel` + `ReplacementProductPicker`.
- Mobile (`< lg`): Canvas, expandable `FurnitureObjectList`, and accessible `MobileRecommendationDrawer` reused from `PART 13.13`.

## 2. Coordinate Transformations & Manual Selection ([selection.ts](file:///home/rudra/Music/arya%20yadav%20project/web/src/lib/designer/selection.ts))
- Reuses `computeContainedImageRect` (`PART 13.13`) to map viewport points to normalized `[0, 1]` coordinates relative to the actual `object-contain` rendered image content rectangle (accounting for letterboxing, responsive resize, zoom `100%–250%`, and scroll/pan).
- Manual rectangular mode supports draw, move, 4-corner resize (`nw`, `ne`, `sw`, `se`), clear, and keyboard 5% nudge/resize buttons (`MIN_MANUAL_SELECTION_SIZE = 0.04`).
- Explicitly labeled as a **user-defined rectangular region** — never classified as an AI object or described as pixel-accurate segmentation. Zero canvas/animation dependencies added; underlying image is never modified.

## 3. Catalogue Replacement Picker ([replacement-product-picker.tsx](file:///home/rudra/Music/arya%20yadav%20project/web/src/components/designer/customization/replacement-product-picker.tsx))
- Reuses read-only public catalogue search via [route.ts](file:///home/rudra/Music/arya%20yadav%20project/web/src/app/api/catalogue/search/route.ts) (`fetchPublicSearch`).
- Supports keyword, color, and max INR filtering, variant selection, approved thumbnails, and unknown prices kept as `"Price unavailable"`. Retailer offers are **not** required to select a visual reference.

## 4. `FurnitureSelectionContext` & Validation Endpoint
- Schema version: `furn-sel-v1.0.0` in [contracts.py](file:///home/rudra/Music/arya%20yadav%20project/api/app/ai/customization/contracts.py) and [selection.ts](file:///home/rudra/Music/arya%20yadav%20project/web/src/types/selection.ts).
- Supports `recognized_object` (must belong to exact revision) and `manual_region` (must omit `recognized_object_id`, valid bbox `>= 0.04`).
- Rejects arbitrary JSON/storage paths (`extra="forbid"`), cross-user sessions (`404`), stale revisions (`409 STALE_REVISION_SELECTION`), cross-revision object IDs (`400 OBJECT_NOT_IN_REVISION`), wrong variants (`400 INVALID_PRODUCT_VARIANT`), and revoked reference images (`400 UNAUTHORIZED_REFERENCE_IMAGE`).
- Endpoint: `POST /api/v1/customization-sessions/{session_id}/selection/validate` (`get_current_user`, `private, no-store`, `503` fail-closed until live DB wiring, `paid_ai_triggered: false`).
- Temporary selection state lives in React memory only (zero `localStorage`/`sessionStorage`, zero new DB tables).

## 5. Revision Invalidation & Accessibility
- Switching revisions clears active object, manual box, replacement candidate, and validation state. Edited revisions with `recognition_state = 'refresh_required'` flag recognized selections as `valid: false` with `stale_reasons`.
- Targeting WCAG 2.2 AA: keyboard-selectable overlays, dashed vs solid non-color borders, `aria-pressed`, `aria-live="polite"` announcements, visible `2px` `--ring` focus rings, keyboard nudge/resize alternative to pointer dragging, and `motion-reduce:transition-none`.
