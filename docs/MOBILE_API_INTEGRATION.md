# Mobile API Integration Foundation (`PART 15.1`)

## 1. Shared Backend Architecture
Ruumivo mobile connects to the **existing FastAPI backend (`api/`)** and **Supabase project** — zero duplicate backend services or databases exist.

## 2. `MobileApiClient` Contract
Implemented in [api-client.ts](file:///home/rudra/Music/arya%20yadav%20project/apps/mobile/src/services/api-client.ts):
- Built on native `fetch` (zero extra HTTP client dependencies).
- Enforces relative paths against a validated trusted origin (`baseUrl`). Absolute URLs (`https://evil.example/...`) and protocol-relative paths (`//...`) are rejected with `ApiError(400, "INVALID_API_PATH")`.
- Unconfigured clients fail closed with `ApiError(503, "API_UNCONFIGURED")`.
- Default request timeout: `10_000 ms` via `AbortController`, throwing `RequestTimeoutError`.
- Caller-provided `AbortSignal` is checked **before** invoking `fetch` and cancels cleanly as `NetworkError`.
- Normalizes FastAPI `{ error: { code, message } }` envelopes and `X-Request-ID` into `ApiError`.
- **Zero automatic retries** for non-idempotent mutations (`POST`/`PUT`/`PATCH`/`DELETE`) or paid AI operations.
- Supports future Supabase Auth integration via optional `getAccessToken` callback (returns `null` until mobile auth lands).

## 3. Safe Development Logging (`MobileLogger`)
Implemented in [logger.ts](file:///home/rudra/Music/arya%20yadav%20project/apps/mobile/src/utils/logger.ts):
- Disabled automatically outside `development` (`config.isDevelopment`).
- Redacts sensitive keys (`authorization`, `token`, `secret`, `password`, `apikey`, `cookie`, `signedUrl`, `photo`, `imageBytes`).
- Strips URL query strings (`?[REDACTED]`) and `Bearer ...` headers so tokens and signed URLs never leak into logs.

## 4. Connectivity Verification Endpoint
`MobileApiClient.checkHealth()` reuses the existing unauthenticated liveness endpoint:
- `GET /api/v1/health` → `{ status: "ok", service: "ruumivo-api", version: "0.1.0" }`
- Exposed strictly inside `ConnectivityCard` when `EXPO_PUBLIC_APP_ENV=development`.

## 5. Pending Auth & Feature Integration
Supabase Auth login, hardware-backed secure token storage, room photo uploads (with EXIF stripping), AI generation polling, catalogue discovery, and shopping list syncing remain deferred to subsequent mobile milestones.
