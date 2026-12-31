# Complete Design-to-Shop Integration

> Note: Section 8 of the request prompt truncated at `docs/DES`. This document records the completed Design-to-Shop integration layer, module classification, API contract, revision-invalidation safeguards, and offline verification results.

## 1. Module Readiness Classification
| Module / Milestone | Classification | Notes |
| --- | --- | --- |
| `PART 01–10.7` Auth, Dashboard, Settings, Avatars | Implemented but unverified live | Offline verified; live Supabase execution pending |
| `PART 11.1–11.9` FastAPI, JWT/RLS, Projects, Rooms, Images, Jobs | Implemented but unverified live | Offline + earlier Redis checks; live DB/Storage execution pending |
| `PART 12.1–12.14` AI Designer, Comparison, Variations, Quotas, Audit | Implemented but unverified live | Production AI stays disabled fail-closed pending provider approval |
| `PART 13.1–13.14` Catalogue, Search/PDP, Admin, Recognition, Hotspots | Partially implemented (`13.3` `AdminLayout` missing) | Live DB/recognition provider pending |
| `PART 14.1–14.11` Customization, Revisions, Budget, Alternatives, Wishlist, Shopping, Price Comparison | Implemented but unverified live | Offline unit/guardrail tests passing; migrations pending live DB |
| `PART 14.12` Shopping List Export and Sharing | **Not implemented** | Zero endpoints, migrations, docs, or UI exist; surfaced honestly as `not_implemented` |
| Full `/projects` & `/saved-designs` directory UI | Partially implemented | Backend APIs exist; `/designer` selects rooms via RLS |
| Live DB, Storage, Redis & approved AI E2E | **Blocked** | Requires live PostgreSQL/Supabase, Redis, and provider approval |

## 2. Unified Room Workspace Architecture
- **Primary Route:** `/projects/[projectId]/rooms/[roomId]` ([page.tsx](file:///home/rudra/Music/arya%20yadav%20project/web/src/app/(protected)/projects/[projectId]/rooms/[roomId]/page.tsx))
- **Aggregated Read-Only Endpoint:** `GET /api/v1/projects/{project_id}/rooms/{room_id}/workspace-summary` ([room_workspace.py](file:///home/rudra/Music/arya%20yadav%20project/api/app/api/v1/endpoints/room_workspace.py), registered in [router.py](file:///home/rudra/Music/arya%20yadav%20project/api/app/api/v1/router.py))
- **Service:** [room_workspace.py](file:///home/rudra/Music/arya%20yadav%20project/api/app/services/room_workspace.py) (`RoomWorkspaceIntegrationService`, `RoomWorkspaceDataProvider`, `evaluate_revision_association_safety`)
- **Proxy:** `GET /api/projects/[projectId]/rooms/[roomId]/workspace-summary` (UUID-validated, `mutating: false`, protected under `PROTECTED_API_ROUTES` in [routes.ts](file:///home/rudra/Music/arya%20yadav%20project/web/src/config/routes.ts))
- **Fallback Loader:** [data.ts](file:///home/rudra/Music/arya%20yadav%20project/web/src/lib/room-workspace/data.ts) loads verified RLS `projects`/`rooms`/`interior_styles` metadata when FastAPI is unconfigured and marks unqueried modules `unavailable` without fabricating counts.
- **Components (`web/src/components/room-workspace/`):** `RoomContextProvider`, `WorkspaceAvailabilityNotice`, `RoomJourneyNavigation`, `RoomProgressSummary`, `ContinueRoomJourneyCard`, `RoomDesignOverview`, `RoomFurnitureSummary`, `RoomBudgetOverview`, `RoomShoppingOverview`, `RoomWorkspace`.

## 3. Cross-Module Integrity & Revision Safety
- Authoritative sources of truth remain inside each existing module (zero duplicated domain records, zero universal mutation endpoint).
- `evaluate_revision_association_safety` checks whether `furniture_recognition.source_revision_id != customization.current_revision_id`. When drifted, it sets `stale_selection_warning = True`, `selected_revision_matches_current = False`, and surfaces `outdated_association_count` without transferring coordinates or removing wishlist, budget, or shopping list records.
- `linked_to_budget_plan` signals shared single-source-of-truth budget/shopping accounting so confirmed expenses are not double-counted.
- Per-module read errors degrade only that module (`state: "error"`, `None` summary) with sanitized messages; other workspace sections remain accessible.
- Zero private room photos, sharing tokens, budgets, or workflow records are persisted in browser storage.
- `paid_ai_triggered` is always `false`.

## 4. Verification Matrix (Scenarios A–F, Offline Deterministic)
Implemented in [test_room_workspace_integration.py](file:///home/rudra/Music/arya%20yadav%20project/api/tests/test_room_workspace_integration.py) and [room-workspace.test.mjs](file:///home/rudra/Music/arya%20yadav%20project/web/tests/room-workspace.test.mjs):
- **Scenario A:** Full 18-step journey summary, honest `PART 14.12` `not_implemented` state, `paid_ai_triggered=false`.
- **Scenario B:** Revision drift triggers stale warning while preserving wishlist, budget, and shopping records intact.
- **Scenario C:** Optional steps skippable; budget/shopping linkage and partial purchases preserved without double counting.
- **Scenario D:** Outdated catalogue offer count surfaced safely.
- **Scenario E:** Cross-user access returns `404`, `Cache-Control: private, no-store`, zero raw storage paths leaked, unwired backend returns `503`.
- **Scenario F:** Isolated module failure degrades only affected sections while healthy sections and active job recovery stay intact.

Live PostgreSQL/Supabase RLS, direct Storage/RPC tests, Redis worker failures, and browser E2E/axe checks remain **pending live infrastructure**.
