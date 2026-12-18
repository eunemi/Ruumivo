# Ruumivo — Before and After Comparison Engine (`PART 12.10`)

> **Status:** **Implemented & Verified Offline (`CONDITIONAL PASS` — Live Supabase DB/Storage, Replacement Retention Fix & Live E2E Pending)**
> Adds authorized historical source-revision comparison endpoints (`GET .../comparison`, `GET .../source-image`) in FastAPI, matching CSRF-safe Next.js forwarding routes, the standalone protected comparison route (`/projects/[projectId]/rooms/[roomId]/designs/[designId]`), and modular zero-dependency comparison UI components embedded directly inside the AI Room Designer result section.

---

## 1. Architecture & Route Structure

| Layer | Route / Module | Purpose |
|---|---|---|
| FastAPI | `GET /api/v1/projects/{project_id}/rooms/{room_id}/designs/{design_id}/comparison` | Returns publishable design detail, `redesign_intensity`, exact immutable `source_image` revision metadata/signed URL (never substituting `rooms.original_image_path`), and sanitized geometry category summary (`Cache-Control: private, no-store`). |
| FastAPI | `GET /api/v1/projects/{project_id}/rooms/{room_id}/designs/{design_id}/source-image` | Refreshes a short-TTL signed URL strictly for `design.room_image_version_id` (`404` when deleted/missing). |
| Next.js Proxy | `GET /api/designer/projects/[projectId]/rooms/[roomId]/designs/[designId]/comparison` | Server-only authenticated proxy forwarding to FastAPI with UUID validation and `private, no-store`. |
| Next.js Proxy | `GET /api/designer/projects/[projectId]/rooms/[roomId]/designs/[designId]/source-image` | Server-only authenticated source-image URL refresh proxy. |
| Next.js Page | `/projects/[projectId]/rooms/[roomId]/designs/[designId]` | Standalone protected comparison page (`force-dynamic`, `noindex`, `requireVerifiedProfile`, RLS project/room check, archived read-only badge). |
| Designer Embed | `GeneratedDesignPreview` -> `DesignComparisonWorkspace` | Embedded seamlessly in `/projects/[projectId]/rooms/[roomId]/designer` with `"Open Design Page"` link. |

Existing landing-page `web/src/components/ui/before-after-slider.tsx` remains untouched.

---

## 2. Source Photograph Revision Matching & Storage Integrity

- **Immutable Binding:** `DesignRetrievalApiService.get_design_comparison()` and `get_design_source_image_url()` query `public.room_image_versions` strictly by `(user_id, project_id, room_id, id = design.room_image_version_id)` — **never** falling back to `rooms.original_image_path`.
- **Missing / Deleted Handling:** If the historical row is missing, soft-deleted (`deleted_at IS NOT NULL`), fails canonical path checks, or its Storage object is missing (`404`), `/comparison` returns `source_image.availability = "unavailable"` with an explicit reason (`source_deleted`, `storage_object_missing`, `invalid_source_reference`, `storage_unavailable`), disables comparison modes, and displays the generated design independently.
- **No RLS Weakening:** `storage.objects` `room_originals_select_own` remains strictly bound to `rooms.original_image_path = name`. Historical signing executes solely inside FastAPI via `service_role` after RLS user, project, room, and publishable design checks.
- **Critical Retention Finding (Documented Blocker):** `RoomImageService.complete_upload()` (`api/app/services/room_images.py`) still deletes superseded `previous_path` objects from `room-originals` immediately on photo replacement. Until retention policy logic preserves objects referenced by `generated_designs` / `room_image_versions`, replacing a live room's photograph will cause historical comparisons to report `storage_object_missing` (safely refusing to substitute the newer photo).

---

## 3. Comparison Modes, Interaction & Alignment

- **Modes (`ComparisonModeSelector`):** `slider` (Before & After Slider), `side_by_side` (Side-by-Side Comparison), `original` (Original Only), `generated` (Generated Only). Unavailable modes are disabled cleanly with explanatory tooltips.
- **Interactive Slider (`PrivateBeforeAfterSlider` + `useComparisonPosition`):**
  - Initial position `50%`, clamped `[0..100]` rounded to `0.1%`, CSS `clip-path: inset(0 calc(100% - var(--comparison-pos)) 0 0)`.
  - Updates `--comparison-pos` directly on the viewport DOM node during active pointer dragging to avoid unnecessary React rerenders across images.
  - Native Pointer Events (`pointerdown`, `pointermove`, `setPointerCapture`, `pointerup`, `pointercancel`, `lostpointercapture`, unmount cleanup).
  - Normal vertical scrolling stays preserved outside active drags (`touch-pan-y` idle / `touch-none` dragging).
  - Native accessible `<input type="range">` synced to the divider supports Tab, Arrow Left/Right/Up/Down (`2%` steps, `10%` with Shift), `PageUp`/`PageDown` (`10%`), `Home`/`End`, and a `Reset to 50%` control.
- **Image Alignment (`evaluateImageAlignment`):**
  - Requires matching orientation (`landscape`/`portrait`/`square`), `<= 8%` relative aspect-ratio delta, and no backend flags for incompatible ratio, orientation mismatch, cropping, or stretching.
  - Renders images with `object-contain` (zero silent cropping/stretching/warping).
  - Automatically falls back to `side_by_side` with an honest explanation when overlay alignment is unsupported.
- **Expanded Viewing (`ExpandedComparisonDialog`):**
  - Accessible modal (`role="dialog"`, `aria-modal="true"`, `Escape` close, focus restoration, mobile safe-area padding) preserving active comparison mode and divider position.
  - Progressive browser Fullscreen API button displayed **only** when `document.fullscreenEnabled` is true, falling back cleanly to the expanded dialog otherwise.
  - Inline slider unmounts while expanded dialog is open so duplicate range IDs and shared DOM refs never collide.

---

## 4. Private Image Retrieval, Recovery & Geometry Summary

- **Private Rendering:** All private images use native `<img>` with `referrerPolicy="no-referrer"` (never routed through `/_next/image` shared cache), scheme-checked (`https:` or loopback `http:` only), and never persisted in `localStorage`/`sessionStorage` or logged.
- **Signed URL Recovery (`usePrivateComparisonImages`):** Uses `AbortController` + monotonic request tokens (prevents stale responses overwriting newer designs), deduplicates concurrent refresh calls, enforces max `1` automatic refresh per URL (`MAX_SIGNED_URL_REFRESH_ATTEMPTS = 1`), preserves comparison mode & divider position on refresh, clears state immediately on `401`, and halts recovery on `403`/`404`.
- **Geometry Validation Presentation (`GeometryValidationSummary`):** Projects actual `geometry_evaluations` rows into 5 canonical categories (`openings`, `wall_boundaries`, `camera_perspective`, `ceiling_and_floor`, `fixed_architecture`) using `verified`, `deviation_detected`, `insufficient_evidence`, and `not_evaluated`. Omits unvalidated accuracy percentages and explicitly discloses 2D limitations (never claiming physical dimensions or structural certification).

---

## 5. Verification Results (Offline)

| Command | Result |
|---|---|
| `cd api && .venv/bin/python -m unittest tests/test_design_comparison_api.py tests/test_ai_generation_api.py tests/test_ai_workflow_orchestration.py -v` | Exit `0` — `11/11` passed (`3.662s`), verifying `401`/`404` isolation, exact `v1` pinning after `v2` replacement, missing/deleted source non-substitution, zero prompt/path leakage, archived read access, and geometry category mapping |
| `cd web && npm run typecheck` | Exit `0` — `0` errors |
| `cd web && npm run lint` | Exit `0` — `0` errors, `0` warnings |
| `cd web && npm test` | Exit `0` — `19/19` passed (`0` fail, `0` skipped) across `security-regression.test.mjs`, `designer.test.mjs`, and `comparison.test.mjs` |
| `cd web && npm run build` | Exit `0` — Next.js `16.5.0` Turbopack production build succeeded (all 3 new dynamic routes registered) |

---

## 6. Known Limitations & Blockers

1. **Photo Replacement Retention Policy (`api/app/services/room_images.py`):** Replacing a room photo currently deletes the superseded Storage object immediately; a retention guard preserving objects referenced by `room_image_versions` / `generated_designs` should be added in a dedicated backend retention task.
2. **Live Environment Absent:** `web/.env.local`, `api/.env`, applied Supabase migrations, and running FastAPI + Redis are not configured in this workspace; live cross-user Storage/RLS verification and authenticated desktop/mobile browser screenshots (`320px`–`1440px`) could not be executed yet.
3. **No DOM/E2E Test Package:** Automated pointer drag, focus trap, and axe checks in a real browser remain pending Playwright/Testing Library approval.
4. **Workspace Note:** During implementation, `/home/rudra/Music/arya yadav project` was externally moved to Trash at `01:27`; restored cleanly with user confirmation and all `PART 12.10` files merged intact before verification.
