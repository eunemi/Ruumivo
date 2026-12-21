# Room Customization API (`PART 14.1`)

All endpoints require `get_current_user` (Supabase JWT), return `Cache-Control: private, no-store` / `Pragma: no-cache`, and **never trigger paid AI calls**. While live DB repository wiring is absent, endpoints fail closed with `503 CUSTOMIZATION_BACKEND_UNAVAILABLE`.

## 1. Active Session & Revision Endpoints ([customization.py](file:///home/rudra/Music/arya%20yadav%20project/api/app/api/v1/endpoints/customization.py))

| Method & Path | Purpose | Status Codes |
| --- | --- | --- |
| `POST /api/v1/designs/{design_id}/customization-sessions` | Create or reuse active session + immutable Revision 1 | `201`, `400`, `401`, `404`, `503` |
| `GET /api/v1/customization-sessions` | List caller's customization sessions | `200`, `401`, `503` |
| `GET /api/v1/customization-sessions/{session_id}` | Fetch owned session + operation availability matrix | `200`, `401`, `404`, `503` |
| `GET /api/v1/customization-sessions/{session_id}/revisions` | List immutable revisions in order | `200`, `401`, `404`, `503` |
| `GET /api/v1/customization-sessions/{session_id}/revisions/{revision_id}` | Fetch one revision in session | `200`, `401`, `404`, `503` |
| `PATCH /api/v1/customization-sessions/{session_id}/current-revision` | Switch active revision with OCC (`expected_version`) | `200`, `400`, `401`, `404`, `409`, `503` |
| `POST /api/v1/customization-sessions/{session_id}/archive` | Archive session preserving all designs/revisions | `200`, `401`, `404`, `409`, `503` |

Next.js CSRF-guarded proxies live under `web/src/app/api/designer/{designs/[designId]/customization-sessions,customization-sessions/**}` with UUID validation and `mutating: true` on `POST`/`PATCH`.

## 2. Reserved Future Endpoints (Documented — NOT Mounted)
- `POST /api/v1/customization-sessions/{session_id}/edit-requests` *(deferred until approved editing provider & `PART 14.2`+)*
- `GET /api/v1/customization-sessions/{session_id}/edit-requests/{edit_request_id}` *(deferred)*
