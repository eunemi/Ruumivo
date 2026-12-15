# Ruumivo Backend API (`api/`)

> **Status:** Core Infrastructure, Supabase JWT/RLS Foundation, Project Management, Room Management & Room Photograph Storage APIs Implemented (`0.1.0` — `CONDITIONAL PASS`). Process liveness (`GET /api/v1/health`), protected identity (`GET /api/v1/auth/me`), authenticated Project Management (`/api/v1/projects*`), Room Management (`/api/v1/projects/{project_id}/rooms*`), and Room Image Upload/Retrieval/Replacement/Deletion (`/api/v1/projects/{project_id}/rooms/{room_id}/image`) APIs, bounded multipart Pillow EXIF removal & JPEG normalization, centralized config, OpenAPI Bearer docs, restricted CORS, `X-Request-ID` structured logging, sanitized error envelopes, and SQL lifecycle/storage/CAS migrations (`20261214000100_safe_project_deletion.sql`, `20261215000100_room_integrity_and_safe_ops.sql`, `20261215000200_room_originals_storage.sql`) are active (`88/88` offline tests passing). Live Supabase Auth/PostgREST/Storage execution, AI redesign orchestration, Redis workers, and furniture matching remain **pending** subsequent phases.

## Baseline Environment
- **Python Baseline:** Python **3.12** (`requires-python = ">=3.12,<3.14"`, pinned locally in `.python-version`)
- **Runtime Packages (`uv.lock` — `41` total packages):**
  - `fastapi==0.168.0`, `uvicorn==0.56.0`, `pydantic==2.14.4`, `pydantic-settings==2.16.4` (`python-dotenv==1.2.4`), `python-multipart==0.0.34`, `pillow==13.0.0`
  - `supabase==2.34.1` (`supabase-auth`, `postgrest`, `storage3`, `realtime`, `supabase-functions`)
  - `pyjwt[crypto]==2.15.1` (`cryptography==51.0.1`) and `httpx==0.28.1`
- **Virtual Environment:** Isolated inside `api/.venv/` (excluded from Git via root `.gitignore`)

## Directory Layout
```text
api/
├── .env.example              # Non-secret environment template and defaults
├── .python-version           # Baseline Python 3.12 marker
├── pyproject.toml            # Runtime dependencies + uv.lock (41 packages)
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
│   │   ├── storage.py        # Private `room-originals` upload/signed URL/delete gateway & DB CAS RPCs
│   │   └── supabase.py       # Neutral HTTP pool, isolated user & server Storage `AsyncClient` factories
│   ├── middleware/
│   │   ├── __init__.py
│   │   └── request_id.py     # Pure ASGI per-request UUID4 X-Request-ID ContextVar middleware
│   ├── repositories/
│   │   ├── __init__.py
│   │   ├── projects.py       # RLS-scoped PostgREST project CRUD, filter/sort pagination, atomic delete RPC
│   │   └── rooms.py          # RLS-scoped PostgREST room CRUD, filter/sort pagination, style check & safe delete RPC
│   ├── schemas/
│   │   ├── __init__.py
│   │   ├── auth.py           # Minimal `AuthenticatedUser` and `AuthMeResponse` models
│   │   ├── projects.py       # `ProjectCreate`, `ProjectUpdate`, `ProjectResponse`, `ProjectListResponse`
│   │   ├── room_images.py    # `RoomImageUploadResponse` and `RoomImageUrlResponse` models
│   │   └── rooms.py          # `RoomCreate`, `RoomUpdate`, `RoomResponse`, `RoomListResponse` (`Decimal` budget rules)
│   ├── services/
│   │   ├── __init__.py
│   │   ├── image_processing.py # Bounded multipart stream, Pillow decoding, EXIF strip & JPEG normalization
│   │   ├── projects.py         # Project lifecycle transitions, conflict checks, safe logging
│   │   ├── room_images.py      # Room photograph upload/preview/replacement/delete orchestration & cleanup
│   │   └── rooms.py            # Parent project ownership/archive checks, combined budget & historical style rules
│   └── api/
│       ├── __init__.py
│       └── v1/
│           ├── __init__.py
│           ├── router.py       # Modular v1 router mounted at `API_V1_PREFIX`
│           └── endpoints/
│               ├── __init__.py
│               ├── auth.py        # `GET /api/v1/auth/me` protected identity endpoint
│               ├── health.py      # `GET /api/v1/health` liveness endpoint & Pydantic model
│               ├── projects.py    # Authenticated `/api/v1/projects*` CRUD, archive/restore & safe delete
│               ├── room_images.py # Authenticated `/api/v1/projects/{project_id}/rooms/{room_id}/image`
│               └── rooms.py       # Authenticated `/api/v1/projects/{project_id}/rooms*` CRUD & safe delete
└── tests/
    ├── __init__.py
    ├── asgi_helpers.py                  # Shared stdlib ASGI invocation helper
    ├── jwt_fixtures.py                  # Ephemeral ES256/HS256 test keys & MockTransport utilities
    ├── project_fixtures.py              # RLS-enforcing in-memory PostgREST & RPC mock harness
    ├── room_fixtures.py                 # RLS-enforcing rooms, interior_styles & safe-delete RPC mock harness
    ├── storage_fixtures.py              # Private room-originals bucket & CAS RPC mock harness + image helpers
    ├── test_auth.py                     # `/api/v1/auth/me`, OpenAPI security, cache & log redaction tests
    ├── test_config.py                   # Settings precedence, validation, Supabase checks & logging tests
    ├── test_cors.py                     # Allowlisted origins, preflight, and blocked-origin tests
    ├── test_errors.py                   # 404/405/422/500 JSON envelopes, X-Request-ID & secret redaction tests
    ├── test_health.py                   # Metadata, configured prefix health checks, and docs visibility tests
    ├── test_image_lifecycle.py          # Failure compensation, concurrent replace/delete & archive lock tests
    ├── test_image_validation.py         # Format decoding, bomb caps, EXIF stripping & resizing tests
    ├── test_jwt_verification.py         # JWKS cache, key rotation, unknown-kid throttling & claim checks
    ├── test_project_authorization.py    # User A/B IDOR, anonymous blocking & concurrency isolation tests
    ├── test_project_lifecycle.py        # PATCH updates, state transitions, archive/restore & safe delete tests
    ├── test_projects.py                 # Create/get/list, search escaping, pagination & validation tests
    ├── test_request_isolation.py        # Concurrent User A vs User B identity & RLS client isolation tests
    ├── test_room_authorization.py       # Room auth enforcement, User A/B IDOR & cross-project isolation tests
    ├── test_room_images.py              # Room photo POST/GET/replace/DELETE & config guard tests
    ├── test_room_validation.py          # Room schema, Decimal precision, room_type, currency & query guard tests
    ├── test_rooms.py                    # Room CRUD, archived-project blocking, historical style & safe delete tests
    ├── test_storage_authorization.py    # Private bucket trust boundary, IDOR & signed URL isolation tests
    └── test_supabase_integration.py     # User-scoped Bearer forwarding & PostgREST error mapping tests
```

All core layers (`app/core/`, `app/schemas/`, `app/services/`, `app/repositories/`, `app/dependencies/`, `app/integrations/`, `app/middleware/`) are now active for Project Management, Room Management, and Room Photograph Storage.

## Configuration & Environment Precedence
Configuration loads through `app/core/config.py` using **`pydantic-settings`** (`OS env > api/.env > defaults`). See [docs/API_AUTHENTICATION.md](../docs/API_AUTHENTICATION.md) for the complete Supabase environment matrix (`SUPABASE_URL`, `SUPABASE_PUBLISHABLE_KEY`, `SUPABASE_SECRET_KEY`, `SUPABASE_JWT_ISSUER`, `SUPABASE_JWT_AUDIENCE`, `SUPABASE_JWT_ALGORITHMS`, `SUPABASE_ALLOW_LEGACY_HS256`, and `ROOM_*` upload limits).

- **Production Hardening Rules:** Starting with `APP_ENV=production` rejects `APP_DEBUG=true`, rejects `API_DOCS_ENABLED=true` (and auto-disables `/docs`, `/redoc`, `/openapi.json`), requires non-empty `https://` non-loopback `CORS_ALLOWED_ORIGINS`, and requires `https://` non-loopback `SUPABASE_URL` when Supabase is configured.
- **Liveness Independence:** `GET /api/v1/health` remains operational (`200`) even when Supabase environment variables are absent; protected routes fail closed (`503 auth_service_unavailable`), and room image storage routes fail closed (`503 storage_service_unavailable`) if `SUPABASE_SECRET_KEY` is omitted.

> **Deferred Integration Variables:** `REDIS_URL`, worker broker keys, and AI provider API keys remain excluded until Phase 3/4. Keep `SUPABASE_SECRET_KEY` strictly in server-side `api/.env` (never in client/Next.js `NEXT_PUBLIC_*` bundles), and never substitute `SUPABASE_SERVICE_ROLE_KEY` into `SUPABASE_PUBLISHABLE_KEY`.

## Endpoints, Authentication, CORS, Logging & Error Contract
- **Health Endpoint:** `GET http://127.0.0.1:8000/api/v1/health` -> `{"status": "ok", "service": "ruumivo-api", "version": "0.1.0"}`
- **Protected Identity Endpoint:** `GET http://127.0.0.1:8000/api/v1/auth/me` (requires `Authorization: Bearer <supabase_access_token>`; returns `{"user_id": "...", "role": "authenticated"}` with `Cache-Control: private, no-store`).
- **Project Management APIs (`Authorization: Bearer` required):** `POST /api/v1/projects`, `GET /api/v1/projects` (filtered, sorted, offset-paginated, escaped literal title search), `GET /api/v1/projects/{project_id}`, `PATCH /api/v1/projects/{project_id}`, `POST /api/v1/projects/{project_id}/archive`, `POST /api/v1/projects/{project_id}/restore`, and `DELETE /api/v1/projects/{project_id}` (atomic empty-project deletion via `public.delete_empty_project`). See [docs/PROJECT_API.md](../docs/PROJECT_API.md).
- **Room Management APIs (`Authorization: Bearer` required):** `POST /api/v1/projects/{project_id}/rooms`, `GET /api/v1/projects/{project_id}/rooms` (room-type filtered, sorted, paginated), `GET /api/v1/projects/{project_id}/rooms/{room_id}`, `PATCH /api/v1/projects/{project_id}/rooms/{room_id}` (partial updates preserving historical inactive styles and enforcing merged `Decimal` budget bounds), and `DELETE /api/v1/projects/{project_id}/rooms/{room_id}` (atomic safe deletion via `public.delete_eligible_room`). See [docs/ROOM_API.md](../docs/ROOM_API.md).
- **Room Image Storage APIs (`Authorization: Bearer` required):** `POST /api/v1/projects/{project_id}/rooms/{room_id}/image` (bounded `15 MB` multipart JPEG/PNG/WebP validation, decompression-bomb/EXIF-strip/orientation/2048px JPEG quality-90 normalization, atomic replacement & compensation in private `room-originals`), `GET .../image` (short-lived `300s` signed URL with `private, no-store`), and `DELETE .../image` (atomic CAS clear + single-object removal). See [docs/ROOM_IMAGE_API.md](../docs/ROOM_IMAGE_API.md).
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
- Live Supabase Auth/PostgREST integration smoke tests once hosted dev credentials & migrations (`20261214000100_safe_project_deletion.sql`, `20261215000100_room_integrity_and_safe_ops.sql`) exist
- Room photograph uploads, signed URL issuance, and EXIF stripping / Storage lifecycle (Phase 2/3)
- Redis/worker queues, AI redesign orchestration, and furniture matching (Phases 3/4)
