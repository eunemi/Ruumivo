# Ruumivo — FastAPI Supabase Authentication, JWT Verification & RLS Architecture

> **Status:** **Code & Deterministic Security Verification Complete (`CONDITIONAL PASS`) — Live Hosted Supabase Runtime Verification Pending.**
> Asymmetric JWKS verification (`ES256`/`RS256`), legacy `HS256` Auth-server fallback (`get_user`), request-scoped Supabase `AsyncClient` creation under PostgreSQL RLS, `GET /api/v1/auth/me`, OpenAPI Bearer documentation, sanitized auth error contracts, and concurrent cross-user isolation tests are implemented and verified offline (`41/41` backend tests passing). End-to-end tests against a live Supabase project remain **pending** valid `api/.env` / `web/.env.local` credentials and applied `supabase/migrations/`.

---

## 1. End-to-End Trust Model

```text
Next.js / Browser Client (Supabase Auth Session)
   │  Authorization: Bearer <access_token>  (HTTPS in production; never query strings)
   ▼
FastAPI Auth Dependency (api/app/dependencies/auth.py -> resolve_verified_auth)
   │  Extracts HTTPBearer token; verifies signature, issuer, audience, claims, and role
   ▼
SupabaseJwtVerifier (api/app/core/security.py)
   ├─ Asymmetric (ES256 / RS256): verifies locally against cached trusted JWKS
   └─ Legacy HS256 (if explicitly enabled): verifies remotely via supabase.auth.get_user(jwt)
   ▼
AuthenticatedUser (api/app/schemas/auth.py -> user_id, role, session_id)
   ▼
Per-Request User Supabase Client (api/app/dependencies/database.py -> app/integrations/supabase.py)
   │  apiKey: SUPABASE_PUBLISHABLE_KEY + Authorization: Bearer <access_token>
   ▼
PostgreSQL / PostgREST (Row Level Security enforces auth.uid() = user_id)
```

- **Identity Provider:** Supabase Auth exclusively issues and refreshes user tokens; FastAPI never signs JWTs, accepts password logins, issues sessions, or trusts unverified headers (`X-User-Id`, cookies, or client-supplied roles/IDs).
- **Administrative Authorization (`PART 13.2`):** Protected `/api/v1/admin/*` and `GET /api/v1/admin/ai-usage` endpoints layer live PostgreSQL permission checks (`get_current_admin`, `require_permission`, `require_recent_authentication`) on top of verified `AuthenticatedUser` claims with `aal2` MFA step-up for sensitive ops. See [ADMIN_AUTHENTICATION_AND_RBAC.md](./ADMIN_AUTHENTICATION_AND_RBAC.md).
- **Liveness vs Protected Operations:** `GET /api/v1/health` continues returning `200` without any Supabase configuration. Protected endpoints fail closed (`503 auth_service_unavailable`) when `SUPABASE_URL` / `SUPABASE_PUBLISHABLE_KEY` are absent.

---

## 2. Backend Environment Variables (`api/.env`)

| Variable | Default | Validation & Security Policy |
| --- | --- | --- |
| `SUPABASE_URL` | `None` | Normalized project URL (`https://` required in `production`; localhost/credentials/paths rejected in prod) |
| `SUPABASE_PUBLISHABLE_KEY` | `None` | Accepts `sb_publishable_*` or legacy `anon` key; **strictly rejects** `sb_secret_*` and `service_role` JWTs |
| `SUPABASE_JWT_ISSUER` | `<SUPABASE_URL>/auth/v1` | Optional override; if supplied, must match `<SUPABASE_URL>/auth/v1` (blocks untrusted external issuers/JWKS URLs) |
| `SUPABASE_JWT_AUDIENCE` | `authenticated` | Expected token audience claim (`aud`) |
| `SUPABASE_JWT_ALGORITHMS` | `["ES256","RS256"]` | Allowed asymmetric algorithms (`ES256`, `RS256`, `EdDSA`); `"none"` and symmetric `"HS256"` disallowed here |
| `SUPABASE_ALLOW_LEGACY_HS256` | `false` | Opt-in flag routing legacy `HS256` tokens exclusively through Supabase Auth `get_user(jwt)` |
| `SUPABASE_JWKS_CACHE_TTL_SECONDS` | `600` (`30..86400`) | Bounded JWKS key cache lifetime |
| `SUPABASE_JWKS_REFRESH_COOLDOWN_SECONDS` | `60` (`5..3600`) | Throttles unknown-`kid` JWKS refreshes to prevent upstream DoS |
| `SUPABASE_JWT_CLOCK_SKEW_SECONDS` | `5` (`0..30`) | Bounded leeway for `exp`, `nbf`, and `iat` checks |
| `SUPABASE_HTTP_TIMEOUT_SECONDS` | `5.0` (`1.0..30.0`) | Bounded timeout applied to JWKS, Auth, and PostgREST HTTP calls |

---

## 3. JWT Verification & Performance Strategy

### Asymmetric Signing (`ES256`, `RS256`, `EdDSA` — Default)
1. **Why Direct PyJWT on Trusted JWKS:** Inspecting `supabase-auth==2.34.1` (`AsyncGoTrueClient.get_claims`) showed it validates signatures and `exp` locally without enforcing project `iss`, `aud`, `iat`/`nbf`, strict algorithm pinning, or unknown-`kid` refresh rate limits. [api/app/core/security.py](../api/app/core/security.py) uses `PyJWT[crypto]` (`2.15.1`) directly against `{SUPABASE_URL}/auth/v1/.well-known/jwks.json` over a shared neutral `httpx.AsyncClient` (`follow_redirects=False`).
2. **Header & Key Safety:** Rejects tokens exceeding `16384` chars, missing `"kid"`, `"alg": "none"`, unsupported algorithms, and untrusted header parameters (`jku`, `x5u`, `jwk`, `x5c`, `crit`).
3. **Bounded Cache & Rotation:** Known `kid` keys hit in-memory cache (`ttl=600s`, `0` network calls). An unknown `kid` triggers **one** `asyncio.Lock`-serialized JWKS refresh to handle legitimate signing key rotation, subject to a `60s` unknown-`kid` cooldown window. Network/timeout/`5xx` failures fail closed with HTTP `503`.

### Legacy Symmetric (`HS256`) Handling
- When `SUPABASE_ALLOW_LEGACY_HS256=true`, unverified claims are pre-screened locally (`exp`, `iss`, `aud`, UUID `sub`, `role == "authenticated"`, blocking `anon`/`service_role`) before delegating cryptographic signature verification and session checks to `supabase.auth.get_user(jwt=token)` over TLS. `SUPABASE_JWT_SECRET` is never distributed or required by FastAPI.

### Enforced Claim Contract & Identity Model
- Requires `exp`, `nbf` (when present), `iat` (rejects future timestamps beyond leeway), matching `iss`, matching `aud`, valid UUID `sub`, `role == "authenticated"` (rejecting `anon`, `service_role`, `supabase_admin`, and `is_anonymous: true`), and optional UUID `session_id`.
- Output model `AuthenticatedUser` (`api/app/schemas/auth.py`) contains strictly `user_id`, `role`, and optional `session_id` — zero raw access tokens, refresh tokens, passwords, or arbitrary metadata.

### Session Revocation Limitations
- Because asymmetric JWTs (`ES256`/`RS256`) verify statelessly until `exp`, a cryptographically valid short-lived access token remains accepted by FastAPI until expiration even if the user signs out elsewhere.
- **Mitigation for Future Sensitive Endpoints:** Account deletion, email changes, or high-risk billing/export operations must perform live Auth verification (`supabase.auth.get_user(jwt)`) rather than relying solely on stateless JWT claims.

---

## 4. Request-Scoped Supabase Client, RLS & Authorization

- **No Shared Mutable Client State:** `create_user_supabase_client()` in [api/app/integrations/supabase.py](../api/app/integrations/supabase.py) instantiates a fresh async `supabase.AsyncClient` per request with `auto_refresh_token=False`, `persist_session=False`, `apiKey: SUPABASE_PUBLISHABLE_KEY`, and `Authorization: Bearer <verified_access_token>`. A shared headerless `httpx.AsyncClient` in `app.state.supabase_http_client` pools connections without retaining per-user credentials.
- **Service-Role Separation:** Normal authenticated requests **never** substitute a `service_role` key; PostgreSQL Row Level Security evaluates `(SELECT auth.uid())` directly on every query (`public.profiles`, future `projects`, `rooms`, etc.). Any future administrative/background worker privilege must use isolated backend worker credentials and explicit non-user authorization checks.
- **Three-Layer Access Model:**
  1. **Authentication (`get_current_user`):** Proves verified caller identity (`401`/`403`/`503`).
  2. **Application Authorization (future phase):** Enforces route/resource ownership invariants and business rules (e.g., workspace/project actions, upload quotas, signed URL TTL checks).
  3. **Database RLS (`supabase/migrations/20261210000200_rls_and_grants.sql`):** Guarantees DB-level tenant isolation even under application bugs.

---

## 5. Protected Identity Endpoint & Frontend Contract

- **Route:** `GET /api/v1/auth/me` ([api/app/api/v1/endpoints/auth.py](../api/app/api/v1/endpoints/auth.py))
- **Headers Required:** `Authorization: Bearer <supabase_access_token>` (query parameters `?token=` / `?access_token=` are ignored and rejected with `401 auth_required`).
- **Response (`200 OK`, `Cache-Control: private, no-store`):**
  ```json
  {
    "user_id": "11111111-1111-4111-8111-111111111111",
    "role": "authenticated"
  }
  ```
- **Future Next.js Integration Contract:** Server-side Next.js handlers/components or explicit authorized client API calls will read the verified Supabase `session.access_token` and pass it solely in `Authorization: Bearer <access_token>` over HTTPS (production CORS allowlisting + explicit `Authorization` header support already active; `allow_credentials=False`). Next.js frontend routes remain unchanged until Phase 2/3 backend API endpoints exist.

---

## 6. Standardized Authentication Error Codes

| HTTP Status | `error.code` | Cause | Headers Included |
| --- | --- | --- | --- |
| `401` | `auth_required` | Missing or non-Bearer `Authorization` header | `WWW-Authenticate: Bearer`, `Cache-Control: private, no-store`, `X-Request-ID` |
| `401` | `access_token_expired` | Token `exp` passed beyond clock skew | Same as above |
| `401` | `invalid_access_token` | Bad signature, issuer, audience, claims, unknown `kid`, `anon`/`service_role` key, or malformed JWT | Same as above |
| `403` | `access_forbidden` | Cryptographically valid token with non-`authenticated` role | `Cache-Control: private, no-store`, `X-Request-ID` |
| `503` | `auth_service_unavailable` | Supabase unconfigured or JWKS/Auth server unreachable/invalid | Same as above |
| `503` | `database_service_unavailable` | PostgREST query/transport error under user-scoped client | Same as above |

---

## 7. Security Testing & Current Status

Run all deterministic unit, JWT, JWKS, Supabase RLS-header, and concurrent cross-user isolation tests:
```bash
cd api
.venv/bin/python -W default -m unittest discover -s tests -v
```

- **Verified Offline (`41/41` tests passing):** Covers config hardening, invalid/expired/tampered JWT rejection, key rotation & unknown-`kid` throttling, `503` fail-closed JWKS outages, legacy `HS256` Auth fallback, `GET /api/v1/auth/me`, OpenAPI security scheme generation, zero secret leakage in responses/logs, `AsyncClient` per-request header forwarding, and `asyncio.gather` simultaneous User A / User B isolation.
- **Pending Live Integration:** Real project signing-key discovery (`ES256`/`RS256` vs legacy `HS256`), live signup/token issuance against Supabase Auth, and live PostgreSQL RLS verification against `public.profiles` remain blocked until `api/.env`, `web/.env.local`, and `supabase/migrations/` are configured and applied.
- **Deferred Scope:** Project CRUD (`/projects`), room management (`/rooms`), private storage uploads, Redis queues, AI generation, and admin RBAC are intentionally not implemented in this phase.
