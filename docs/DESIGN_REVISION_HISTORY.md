# Design Revision History (`PART 14.6`)

Status: **Implemented offline / fail-closed** pending live PostgreSQL migration execution, private Storage signed URL delivery, and real E2E verification.

## Architecture
Reuses existing `public.customization_sessions`, `public.design_revisions`, and `public.design_revision_events` (extended cleanly via forward-only migration [20261221000300_revision_navigation_events.sql](file:///home/rudra/Music/arya%20yadav%20project/supabase/migrations/20261221000300_revision_navigation_events.sql)).

Backend services ([history.py](file:///home/rudra/Music/arya%20yadav%20project/api/app/ai/customization/history.py)):
- `RevisionHistoryService` — bounded paginated history (`limit 1..50`, `offset >= 0`), deterministic operation descriptions derived strictly from validated metadata (`Initial AI-generated design`, `Furniture replacement`, `Furniture addition`, `Furniture removal`, `Color customization`, `Material customization`, `Texture customization`, `Finish customization`), zero leaked Storage paths or raw prompts.
- `RevisionBranchService` — bounded DAG tree (`max_depth 1..20`, `max_nodes 1..200`, optional `root_revision_id` lazy subtree loading).
- `RevisionNavigationService` — server-authoritative Undo/Redo availability and active navigation path tracking.
- `RevisionRestorationService` — non-destructive historical revision restoration (`zero` image copies, `zero` AI calls).

## Availability & Privacy
- Failed, rejected, or cancelled edits remain in history for transparency but cannot become active selectable revisions.
- Unavailable or deleted historical images return `image_available=false` and block restoration (`410 REVISION_IMAGE_UNAVAILABLE`) without substituting unrelated images.
- Private signed image URLs are never cached in `localStorage`/`sessionStorage` or routed through `/_next/image`.

## Frontend Components
Under `web/src/components/designer/customization/history/`:
- `DesignHistoryPanel`, `RevisionTimeline`, `RevisionThumbnailCard`, `RevisionBranchTree`, `UndoRedoToolbar`, `RevisionRestoreDialog`, and `RevisionComparisonPanel` (reusing `PART 12.10` `PrivateBeforeAfterSlider` and `SideBySideComparison`).
