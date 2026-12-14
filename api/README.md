# Ruumivo Backend API (`api/`)

> **Status:** Core Infrastructure, Supabase JWT Verification & User-Scoped RLS Foundation Implemented (`0.1.0` — `CONDITIONAL PASS`). Process liveness (`GET /api/v1/health`), protected identity verification (`GET /api/v1/auth/me`), centralized Pydantic configuration, environment-gated OpenAPI docs & Bearer security schema, restricted CORS, `X-Request-ID` correlation, structured logging, sanitized error handling, and per-request RLS-scoped Supabase clients are active (`41/41` deterministic tests passing). Live Supabase Auth/PostgREST runtime execution, Redis/background workers, project/room APIs, room uploads, AI redesign orchestration, and furniture matching remain **pending** subsequent phases.

## Baseline Environment
- **Python Baseline:** Python **3.12** (`requires-python = ">=3.12,<3.14"`, pinned locally in `.python-version`)
- **Runtime Packages (`uv.lock` — `39` total packages):**
  - `fastapi==0.168.0`, `uvicorn==0.56.0`, `pydantic==2.14.4`, `pydantic-settings==2.16.4` (`python-dotenv==1.2.4`)
  - `supabase==2.34.1` (`supabase-auth`, `postgrest`, `storage3`, `realtime`, `supabase-functions`)
  - `pyjwt[crypto]==2.15.1` (`cryptography==51.0.1`) and `httpx==0.28.1`
- **Virtual Environment:** Isolated inside `api/.venv/` (excluded from Git via root `.gitignore`)

## Directory Layout
```text
api/
├── .env.example              # Non-secret environment template and defaults
├── .python-version           # Baseline Python 3.12 marker
├── pyproject.toml            # Runtime dependencies + uv.lock (39 packages)
├── uv.lock                   # Reproducible resolved lockfile
├── README.md                 # Backend setup, configuration, security, and test guide
├── app/
│   ├── __init__.py
│   ├── main.py               # `FastAPI` factory, lifespan pool lifecycle, CORS, error & router wiring
│   ├── core/
│   │   ├── __init__.py
│   │   ├── config.py         # Typed Pydantic Settings, .env precedence, and Supabase/CORS validation
│   │   ├── errors.py         # AppError classes and sanitized HTTP/validation/500 JSON error contract
│   │   ├── logging.py        # Safe text (dev/test) and JSON (prod) logging; clamps httpx debug noise
│   │   └── security.py       # Asymmetric JWKS cache/rotation + legacy HS256 Auth-server verifier
│   ├── dependencies/
│   │   ├── __init__.py
│   │   ├── auth.py           # `HTTPBearer` extraction (`get_current_user`)
│   │   └── database.py       # Request-scoped RLS `AsyncClient` dependency (`get_user_supabase_client`)
│   ├── integrations/
│   │   ├── __init__.py
│   │   └── supabase.py       # Neutral HTTP pool, isolated `AsyncClient` factories, `fetch_own_profile`
│   ├── middleware/
│   │   ├── __init__.py
│   │   └── request_id.py     # Pure ASGI per-request UUID4 X-Request-ID ContextVar middleware
│   ├── schemas/
│   │   ├── __init__.py
│   │   └── auth.py           # Minimal `AuthenticatedUser` and `AuthMeResponse` models
│   └── api/
│       ├── __init__.py
│       └── v1/
│           ├── __init__.py
│           ├── router.py     # Modular v1 router mounted at `API_V1_PREFIX`
│           └── endpoints/
│               ├── __init__.py
│               ├── auth.py   # `GET /api/v1/auth/me` protected identity endpoint
│               └── health.py # `GET /api/v1/health` liveness endpoint & Pydantic model
└── tests/
    ├── __init__.py
    ├── asgi_helpers.py              # Shared stdlib ASGI invocation helper
    ├── jwt_fixtures.py              # Ephemeral ES256/HS256 test keys & MockTransport utilities
    ├── test_auth.py                 # `/api/v1/auth/me`, OpenAPI security, cache & log redaction tests
    ├── test_config.py               # Settings precedence, validation, Supabase checks & logging tests
    ├── test_cors.py                 # Allowlisted origins, preflight, and blocked-origin tests
    ├── test_errors.py               # 404/405/422/500 JSON envelopes, X-Request-ID & secret redaction tests
    ├── test_health.py               # Metadata, configured prefix health checks, and docs visibility tests
    ├── test_jwt_verification.py     # JWKS cache, key rotation, unknown-kid throttling & claim checks
    ├── test_request_isolation.py    # Concurrent User A vs User B identity & RLS client isolation tests
    └── test_supabase_integration.py # User-scoped Bearer forwarding & PostgREST error mapping tests
```

Reserved future module directories (not created prematurely): `app/services/` and `app/repositories/`.

## Configuration & Environment Precedence
Configuration loads through `app/core/config.py` using **`pydantic-settings`** (`OS env > api/.env > defaults`). See [docs/API_AUTHENTICATION.md](../docs/API_AUTHENTICATION.md) for the complete Supabase environment matrix (`SUPABASE_URL`, `SUPABASE_PUBLISHABLE_KEY`, `SUPABASE_JWT_ISSUER`, `SUPABASE_JWT_AUDIENCE`, `SUPABASE_JWT_ALGORITHMS`, `SUPABASE_ALLOW_LEGACY_HS256`).

- **Production Hardening Rules:** Starting with `APP_ENV=production` rejects `APP_DEBUG=true`, rejects `API_DOCS_ENABLED=true` (and auto-disables `/docs`, `/redoc`, `/openapi.json`), requires non-empty `https://` non-loopback `CORS_ALLOWED_ORIGINS`, and requires `https://` non-loopback `SUPABASE_URL` when Supabase is configured.
- **Liveness Independence:** `GET /api/v1/health` remains operational (`200`) even when Supabase environment variables are absent; protected routes fail closed (`503 auth_service_unavailable`).

> **Deferred Integration Variables:** `REDIS_URL`, worker broker keys, and AI provider API keys remain excluded until Phases 2/3. Never place `SUPABASE_SERVICE_ROLE_KEY` or `SUPABASE_JWT_SECRET` in ordinary user-facing FastAPI configuration.

## Endpoints, Authentication, CORS, Logging & Error Contract
- **Health Endpoint:** `GET http://127.0.0.1:8000/api/v1/health` -> `{"status": "ok", "service": "ruumivo-api", "version": "0.1.0"}`
- **Protected Identity Endpoint:** `GET http://127.0.0.1:8000/api/v1/auth/me` (requires `Authorization: Bearer <supabase_access_token>`; returns `{"user_id": "...", "role": "authenticated"}` with `Cache-Control: private, no-store`).
- **JWT Verification:** Verifies `ES256`/`RS256` against trusted `{SUPABASE_URL}/auth/v1/.well-known/jwks.json` (TTL cache + unknown-`kid` cooldown throttling), enforces `iss`, `aud`, `exp`, `nbf`, `iat`, UUID `sub`, and `role == "authenticated"` (rejecting `anon`, `service_role`, `is_anonymous`, `"none"`, and forbidden header params like `jku`). Legacy `HS256` tokens work only when `SUPABASE_ALLOW_LEGACY_HS256=true` via `supabase.auth.get_user(jwt)`.
- **User-Scoped RLS Clients:** Per-request `AsyncClient` forwards `apiKey: SUPABASE_PUBLISHABLE_KEY` + user's `Authorization: Bearer` token with `auto_refresh_token=False` and `persist_session=False`.
- **Standardized Errors:** HTTP/validation/`AppError`/`500` failures return uniform `{"error": {"code": "...", "message": "...", "request_id": "..."}}` without tokens, claims, tracebacks, or raw input leakage.

## Setup, Startup & Testing

```bash
cd api
cp .env.example .env          # Fill SUPABASE_URL & SUPABASE_PUBLISHABLE_KEY for protected endpoints
uv venv --python 3.12 .venv
uv sync
.venv/bin/python -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload

# Run isolated standard-library unit, JWT, RLS-client & concurrency tests
.venv/bin/python -W default -m unittest discover -s tests -v
```

> **Optional Dev Tooling Note:** Packages such as `pytest`, `ruff`, and `mypy` remain uninstalled per `AGENTS.md` dependency approval rules unless explicitly approved.

## Pending Backend Milestones
- Live Supabase Auth/PostgREST integration smoke tests once hosted dev credentials & migrations exist
- Projects, rooms, and private room-upload EXIF/Storage pipelines (Phase 2/3)
- Redis/worker queues, AI redesign orchestration, and furniture matching (Phases 3/4)
