# Ruumivo Backend API (`api/`)

> **Status:** Core Infrastructure, Supabase JWT/RLS Foundation, Project/Room/Image APIs & Redis Background Job Foundation Implemented (`0.1.0` — `CONDITIONAL PASS`). Process liveness (`GET /api/v1/health`), dependency probe (`GET /api/v1/health/ready`), protected identity (`GET /api/v1/auth/me`), authenticated Project Management (`/api/v1/projects*`), Room Management (`/api/v1/projects/{project_id}/rooms*`), Room Image Upload/Retrieval/Replacement/Deletion (`/api/v1/projects/{project_id}/rooms/{room_id}/image`), Redis + RQ async job status/cancellation (`GET /api/v1/jobs/{job_id}`, `POST /api/v1/jobs/{job_id}/cancel`) and lease-fenced worker (`python -m app.jobs.worker`), centralized config, OpenAPI Bearer docs, restricted CORS, `X-Request-ID` structured logging, sanitized error envelopes, and SQL migrations (`20261214000100_safe_project_deletion.sql`, `20261215000100_room_integrity_and_safe_ops.sql`, `20261215000200_room_originals_storage.sql`, `20261217000100_background_jobs.sql`) are verified against live local `redis-server` and mocked PostgREST (`119/119` backend checks passing). Live Supabase Auth/PostgREST/Storage/RPC execution, concrete AI redesign tasks, and furniture matching remain **pending** subsequent phases.

## Baseline Environment
- **Python Baseline:** Python **3.12** (`requires-python = ">=3.12,<3.14"`, pinned locally in `.python-version`)
- **Runtime Packages (`uv.lock` — `46` total packages):**
  - `fastapi==0.168.0`, `uvicorn==0.56.0`, `pydantic==2.14.4`, `pydantic-settings==2.16.4` (`python-dotenv==1.2.4`), `python-multipart==0.0.34`, `pillow==13.0.0`
  - `supabase==2.34.1` (`supabase-auth`, `postgrest`, `storage3`, `realtime`, `supabase-functions`)
  - `pyjwt[crypto]==2.15.1` (`cryptography==51.0.1`), `httpx==0.28.1`
  - `rq==3.1.0`, `redis==8.2.1` (`croniter==8.0.0`, `python-dateutil==4.0.0`, `tzdata==2026.6`)
- **Virtual Environment:** Isolated inside `api/.venv/` (excluded from Git via root `.gitignore`)

## Directory Layout
```text
api/
├── .env.example              # Non-secret environment template and defaults (incl. Redis & job settings)
├── .python-version           # Baseline Python 3.12 marker
├── pyproject.toml            # Runtime dependencies + uv.lock (46 packages)
├── uv.lock                   # Reproducible resolved lockfile
├── README.md                 # Backend setup, configuration, security, and test guide
├── app/
│   ├── __init__.py
│   ├── main.py               # `FastAPI` factory, HTTP & Redis pool lifecycle, CORS, error & router wiring
│   ├── core/
│   │   ├── __init__.py
│   │   ├── config.py         # Typed Pydantic Settings, .env precedence, Supabase/CORS/Redis TLS validation
│   │   ├── errors.py         # AppError classes and sanitized HTTP/validation/500 JSON error contract
│   │   ├── logging.py        # Safe text (dev/test) and JSON (prod) logging; clamps httpx debug noise
│   │   └── security.py       # Asymmetric JWKS cache/rotation + legacy HS256 Auth-server verifier
│   ├── dependencies/
│   │   ├── __init__.py
│   │   ├── auth.py           # `HTTPBearer` extraction (`get_current_user`)
│   │   └── database.py       # Request-scoped RLS `AsyncClient` dependency (`get_user_supabase_client`)
│   ├── integrations/
│   │   ├── __init__.py
│   │   ├── redis.py          # Async/sync Redis client factories, readiness probe & strict `JSONSerializer` RQ queue
│   │   ├── storage.py        # Private `room-originals` upload/signed URL/delete gateway & DB CAS RPCs
│   │   └── supabase.py       # Neutral HTTP pool, isolated user & server Storage/Job `AsyncClient` factories
│   ├── jobs/
│   │   ├── __init__.py
│   │   ├── demo_cli.py       # Dev-only diagnostic job submission CLI (blocked in production)
│   │   ├── dispatcher.py     # Safe UUID-only RQ queue dispatcher (`RedisJobDispatcher`)
│   │   ├── lifecycle.py      # State graph, progress validation, payload sanitizer & exponential backoff
│   │   ├── registry.py       # Allowlisted internal task registry (blocks arbitrary callables)
│   │   ├── worker.py         # Independent RQ worker process, lease fencing & stale job recovery CLI
│   │   └── tasks/
│   │       ├── __init__.py
│   │       └── diagnostic.py # Harmless deterministic SHA-256 `diagnostic_echo` verification task
│   ├── middleware/
│   │   ├── __init__.py
│   │   └── request_id.py     # Pure ASGI per-request UUID4 X-Request-ID ContextVar middleware
│   ├── repositories/
│   │   ├── __init__.py
│   │   ├── jobs.py           # User RLS job reads + `service_role` atomic CAS/lease/recovery RPC gateway
│   │   ├── projects.py       # RLS-scoped PostgREST project CRUD, filter/sort pagination, atomic delete RPC
│   │   └── rooms.py          # RLS-scoped PostgREST room CRUD, filter/sort pagination, style check & safe delete RPC
│   ├── schemas/
│   │   ├── __init__.py
│   │   ├── auth.py           # Minimal `AuthenticatedUser` and `AuthMeResponse` models
│   │   ├── jobs.py           # `BackgroundJobResponse` and `ReadinessResponse` models
│   │   ├── projects.py       # `ProjectCreate`, `ProjectUpdate`, `ProjectResponse`, `ProjectListResponse`
│   │   ├── room_images.py    # `RoomImageUploadResponse` and `RoomImageUrlResponse` models
│   │   └── rooms.py          # `RoomCreate`, `RoomUpdate`, `RoomResponse`, `RoomListResponse` (`Decimal` budget rules)
│   ├── services/
│   │   ├── __init__.py
│   │   ├── image_processing.py # Bounded multipart stream, Pillow decoding, EXIF strip & JPEG normalization
│   │   ├── jobs.py           # Outbox submission, idempotency deduplication, quota checks & safe cancel
│   │   ├── projects.py       # Project lifecycle transitions, conflict checks, safe logging
│   │   ├── room_images.py    # Room photograph upload/preview/replacement/delete orchestration & cleanup
│   │   └── rooms.py          # Parent project ownership/archive checks, combined budget & historical style rules
│   └── api/
│       ├── __init__.py
│       └── v1/
│           ├── __init__.py
│           ├── router.py       # Modular v1 router mounted at `API_V1_PREFIX`
│           └── endpoints/
│               ├── __init__.py
│               ├── auth.py        # `GET /api/v1/auth/me` protected identity endpoint
│               ├── health.py      # `GET /api/v1/health` liveness & `GET /api/v1/health/ready` dependency probe
│               ├── jobs.py        # Authenticated `/api/v1/jobs/{job_id}` & `/cancel` endpoints
│               ├── projects.py    # Authenticated `/api/v1/projects*` CRUD, archive/restore & safe delete
│               ├── room_images.py # Authenticated `/api/v1/projects/{project_id}/rooms/{room_id}/image`
│               └── rooms.py       # Authenticated `/api/v1/projects/{project_id}/rooms*` CRUD & safe delete
└── tests/
    ├── __init__.py
    ├── asgi_helpers.py                  # Shared stdlib ASGI invocation helper
    ├── job_fixtures.py                  # `background_jobs` RLS/RPC mock, `EphemeralLocalRedis` & HTTP bridge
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
    ├── test_job_authorization.py        # Job auth/RLS enforcement, non-enumeration & log redaction tests
    ├── test_job_lifecycle.py            # State transition matrix, stale lease fencing & cancel behavior tests
    ├── test_job_recovery.py             # Expired lease reclaim, outbox orphan recovery & duplicate delivery tests
    ├── test_job_submission.py           # Redis TLS/URL validation, readiness probe, quota & idempotency tests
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
    ├── test_supabase_integration.py     # User-scoped Bearer forwarding & PostgREST error mapping tests
    └── test_worker.py                   # Live local `redis-server`, RQ `JSONSerializer`, subprocess worker & CLI tests
```

All core layers (`app/core/`, `app/jobs/`, `app/schemas/`, `app/services/`, `app/repositories/`, `app/dependencies/`, `app/integrations/`, `app/middleware/`) are now active for Auth, Projects, Rooms, Room Photograph Storage, and Redis Background Jobs.

## Configuration & Environment Precedence
Configuration loads through `app/core/config.py` using **`pydantic-settings`** (`OS env > api/.env > defaults`). See [docs/API_AUTHENTICATION.md](../docs/API_AUTHENTICATION.md) for the complete Supabase environment matrix (`SUPABASE_URL`, `SUPABASE_PUBLISHABLE_KEY`, `SUPABASE_SECRET_KEY`, `SUPABASE_JWT_ISSUER`, `SUPABASE_JWT_AUDIENCE`, `SUPABASE_JWT_ALGORITHMS`, `SUPABASE_ALLOW_LEGACY_HS256`, and `ROOM_*` upload limits).

- **Production Hardening Rules:** Starting with `APP_ENV=production` rejects `APP_DEBUG=true`, rejects `API_DOCS_ENABLED=true` (and auto-disables `/docs`, `/redoc`, `/openapi.json`), requires non-empty `https://` non-loopback `CORS_ALLOWED_ORIGINS`, and requires `https://` non-loopback `SUPABASE_URL` when Supabase is configured.
- **Liveness Independence:** `GET /api/v1/health` remains operational (`200`) even when Supabase environment variables are absent; protected routes fail closed (`503 auth_service_unavailable`), and room image storage routes fail closed (`503 storage_service_unavailable`) if `SUPABASE_SECRET_KEY` is omitted.

> **Deferred Integration Variables:** AI provider API keys remain excluded until concrete AI generation tasks are built. Keep `SUPABASE_SECRET_KEY` and remote `REDIS_URL` credentials strictly in server-side `api/.env` (never in client/Next.js `NEXT_PUBLIC_*` bundles), and never substitute `SUPABASE_SERVICE_ROLE_KEY` into `SUPABASE_PUBLISHABLE_KEY`. See [docs/BACKGROUND_JOBS.md](../docs/BACKGROUND_JOBS.md) for Redis TLS requirements, RQ worker commands, and `public.background_jobs` lifecycle rules.

## Endpoints, Authentication, CORS, Logging & Error Contract
- **Health Endpoints:** `GET /api/v1/health` -> process liveness (`200` even when DB or Redis is down); `GET /api/v1/health/ready` -> sanitized dependency status (`process`, `database`, `redis`, `worker_active`, returning `200` when ready or `503` when degraded).
- **Protected Identity Endpoint:** `GET http://127.0.0.1:8000/api/v1/auth/me` (requires `Authorization: Bearer <supabase_access_token>`; returns `{"user_id": "...", "role": "authenticated"}` with `Cache-Control: private, no-store`).
- **Project Management APIs (`Authorization: Bearer` required):** `POST /api/v1/projects`, `GET /api/v1/projects` (filtered, sorted, offset-paginated, escaped literal title search), `GET /api/v1/projects/{project_id}`, `PATCH /api/v1/projects/{project_id}`, `POST /api/v1/projects/{project_id}/archive`, `POST /api/v1/projects/{project_id}/restore`, and `DELETE /api/v1/projects/{project_id}` (atomic empty-project deletion via `public.delete_empty_project`). See [docs/PROJECT_API.md](../docs/PROJECT_API.md).
- **Room Management APIs (`Authorization: Bearer` required):** `POST /api/v1/projects/{project_id}/rooms`, `GET /api/v1/projects/{project_id}/rooms` (room-type filtered, sorted, paginated), `GET /api/v1/projects/{project_id}/rooms/{room_id}`, `PATCH /api/v1/projects/{project_id}/rooms/{room_id}` (partial updates preserving historical inactive styles and enforcing merged `Decimal` budget bounds), and `DELETE /api/v1/projects/{project_id}/rooms/{room_id}` (atomic safe deletion via `public.delete_eligible_room`). See [docs/ROOM_API.md](../docs/ROOM_API.md).
- **Room Image Storage APIs (`Authorization: Bearer` required):** `POST /api/v1/projects/{project_id}/rooms/{room_id}/image` (bounded `15 MB` multipart JPEG/PNG/WebP validation, decompression-bomb/EXIF-strip/orientation/2048px JPEG quality-90 normalization, atomic replacement & compensation in private `room-originals`), `GET .../image` (short-lived `300s` signed URL with `private, no-store`), and `DELETE .../image` (atomic CAS clear + single-object removal). See [docs/ROOM_IMAGE_API.md](../docs/ROOM_IMAGE_API.md).
- **Background Job APIs (`Authorization: Bearer` required):** `GET /api/v1/jobs/{job_id}` (RLS-scoped durable job status/progress/retry metadata with `private, no-store`) and `POST /api/v1/jobs/{job_id}/cancel` (immediate cancel for `queued`/`retrying` or cooperative `cancel_requested` for `running`). See [docs/BACKGROUND_JOBS.md](../docs/BACKGROUND_JOBS.md).
- **JWT Verification:** Verifies `ES256`/`RS256` against trusted `{SUPABASE_URL}/auth/v1/.well-known/jwks.json` (TTL cache + unknown-`kid` cooldown throttling), enforces `iss`, `aud`, `exp`, `nbf`, `iat`, UUID `sub`, and `role == "authenticated"` (rejecting `anon`, `service_role`, `is_anonymous`, `"none"`, and forbidden header params like `jku`). Legacy `HS256` tokens work only when `SUPABASE_ALLOW_LEGACY_HS256=true` via `supabase.auth.get_user(jwt)`.
- **User-Scoped RLS Clients:** Per-request `AsyncClient` forwards `apiKey: SUPABASE_PUBLISHABLE_KEY` + user's `Authorization: Bearer` token with `auto_refresh_token=False` and `persist_session=False`.
- **Standardized Errors:** HTTP/validation/`AppError`/`500` failures return uniform `{"error": {"code": "...", "message": "...", "request_id": "..."}}` without tokens, claims, tracebacks, or raw input leakage.

## Setup, Startup & Testing

```bash
# Optional local loopback Redis broker (127.0.0.1:6379, AOF + noeviction)
docker compose up -d redis

cd api
cp .env.example .env          # Fill SUPABASE_URL, SUPABASE_PUBLISHABLE_KEY, SUPABASE_SECRET_KEY & REDIS_URL
uv venv --python 3.12 .venv
uv sync

# Terminal 1: FastAPI API server
.venv/bin/python -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload

# Terminal 2: Independent RQ background worker
.venv/bin/python -m app.jobs.worker

# Run backend unit, live local Redis/RQ worker, JWT, RLS-client & concurrency tests
.venv/bin/python -W default -m unittest discover -s tests -v
```

> **Optional Dev Tooling Note:** Packages such as `pytest`, `ruff`, and `mypy` remain uninstalled per `AGENTS.md` dependency approval rules unless explicitly approved.

## Pending Backend Milestones
- Live Supabase Auth/PostgREST/Storage/RPC integration smoke tests once hosted dev credentials & migrations (`20261214000100_safe_project_deletion.sql`, `20261215000100_room_integrity_and_safe_ops.sql`, `20261215000200_room_originals_storage.sql`, `20261217000100_background_jobs.sql`) exist
- Concrete AI redesign task handlers (using `app/jobs/registry.py`), orphaned-object reconciliation task, and furniture matching (Phases 3/4)
