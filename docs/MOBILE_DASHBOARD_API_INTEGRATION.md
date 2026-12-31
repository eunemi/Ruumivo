# Mobile Dashboard API Integration (`PART 15.4`)

## 1. Existing Endpoints Reused
Implemented in `apps/mobile/src/services/mobile-dashboard.ts` (`MobileDashboardService`):

| Section | Method & Path | Client | Bounds |
| --- | --- | --- | --- |
| Recent projects | `GET /api/v1/projects?page=1&limit=6&sort_by=updated_at&sort_order=desc` | `AuthenticatedApiClient` (Bearer) | `limit=6` |
| Recent rooms & room counts | `GET /api/v1/projects/{project_id}/rooms?page=1&limit=3&sort_by=updated_at&sort_order=desc` | `AuthenticatedApiClient` (Bearer) | top `3` projects × `3` rooms |
| Room thumbnails | `GET /api/v1/projects/{project_id}/rooms/{room_id}/image` | `AuthenticatedApiClient` (Bearer) | max `4` signed URLs |
| Saved designs (bounded) | `GET /api/v1/projects/{project_id}/rooms/{room_id}/designs?page=1&limit=4` | `AuthenticatedApiClient` (Bearer) | top `2` rooms × `4` designs |
| Saved design thumbnails | `GET /api/v1/projects/{project_id}/rooms/{room_id}/designs/{design_id}/image` | `AuthenticatedApiClient` (Bearer) | max `4` signed URLs |
| Active interior styles | `GET /api/v1/catalogue/styles` | `MobileApiClient` (NO Bearer) | server-bounded |
| Furniture discovery | `GET /api/v1/catalogue/products?currency={cur}&sort_by=newest&page=1&limit=8` | `MobileApiClient` (NO Bearer) | `limit=8` |

Zero `POST`/`PUT`/`PATCH`/`DELETE` calls and zero paid AI requests are initiated.

## 2. Caching, Cancellation & Isolation Guarantees
- **Memory-only private state:** Signed room/design URLs and project metadata remain strictly in memory keyed by `ownerUserId`; zero `AsyncStorage`, `localStorage`, `sessionStorage`, or `SecureStore` persistence of photos or signed URLs.
- **Account-switch & logout isolation:** `resetForUser(nextUserId)` bumps a monotonic generation counter, aborts active `AbortController` requests, and clears `cachedSnapshot`. Stale in-flight responses are discarded (`return null`).
- **Duplicate suppression:** Identical in-flight `load()` calls share the same promise unless `forceRefresh: true` (pull-to-refresh).
- **Partial failure isolation:** Rooms, thumbnails, designs, styles, and products settle independently (`Promise.allSettled`). Unqueried/failed room counts stay `null` (`"Room count unavailable"`).
- **Thumbnail efficiency:** Product cards strictly select `thumbnail_url ?? card_url ?? full_url` (never forcing full-resolution downloads when compact derivatives exist). Private signed URLs refresh at most once on `Image.onError`.
- **Safe URL enforcement:** `isSafeImageUrl()` enforces `https:` (optional loopback `http:` only in `__DEV__` config), blocks credentials, `javascript:`, `data:`, and `file:`.

## 3. Proposed Future Endpoint (Not Implemented Yet)
Existing APIs **cannot** efficiently return:
1. Per-project `room_count` + cover thumbnail without N+1 `/rooms` and `/image` fan-out.
2. Cross-project recent rooms beyond a bounded slice.
3. Cross-room saved designs (`is_saved = true`).
4. Active user background jobs list (`GET /api/v1/jobs/{job_id}` requires a known UUID).

### Proposed Contract: `GET /api/v1/dashboard/mobile-summary`
- **Auth:** Verified JWT (`get_current_user`), RLS-scoped DB client, `Cache-Control: private, no-store`, `Pragma: no-cache`, fail-closed `503` when backend unavailable.
- **Query Params (bounded):** `projects_limit` (`1..10`, default `6`), `rooms_limit` (`1..10`, default `5`), `saved_designs_limit` (`1..10`, default `4`), `styles_limit` (`1..20`, default `8`), `products_limit` (`1..12`, default `8`), `currency` (`INR|USD|EUR|GBP`).
- **Response Fields:** `recent_projects[]` (with `room_count`, optional signed cover thumbnail), `continue_designing[]`, `saved_designs[]`, `active_jobs[]`, `interior_styles[]`, `furniture_discovery[]`, `partial_errors[]`, `paid_ai_triggered: false`.
- **Decision:** Intentionally **not** created in `PART 15.4` because no live PostgreSQL/Supabase backend is wired yet; mobile client uses existing endpoints honestly today and documents this proposal for `PART 15.5+`.
