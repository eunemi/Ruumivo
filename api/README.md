# Ruumivo Backend API (`api/`)

> **Status:** Foundation & Core Infrastructure implemented (`0.1.0`). Process liveness (`GET /api/v1/health`), centralized Pydantic configuration, environment-gated OpenAPI docs, restricted CORS, `X-Request-ID` correlation, structured logging, and sanitized JSON error handling are active. Supabase JWT verification, database connections, Redis/background workers, room uploads, AI redesign orchestration, and product catalog matching remain **pending** for subsequent phases.

## Baseline Environment
- **Python Baseline:** Python **3.12** (`requires-python = ">=3.12,<3.14"`, pinned locally in `.python-version`)
- **Framework:** FastAPI (`0.168.0`) + Uvicorn (`0.56.0`) + Pydantic (`2.14.4`) + `pydantic-settings` (`2.16.4`)
- **Virtual Environment:** Isolated inside `api/.venv/` (excluded from Git via root `.gitignore`)

## Directory Layout
```text
api/
├── .env.example              # Non-secret environment template and defaults
├── .python-version           # Baseline Python 3.12 marker
├── pyproject.toml            # Runtime dependencies (fastapi, pydantic, pydantic-settings, uvicorn)
├── uv.lock                   # Reproducible resolved lockfile (17 packages)
├── README.md                 # Backend setup, configuration, security, and test guide
├── app/
│   ├── __init__.py
│   ├── main.py               # `FastAPI` factory, lifespan logging, CORS, error & router wiring
│   ├── core/
│   │   ├── __init__.py
│   │   ├── config.py         # Typed Pydantic Settings, .env loading, and env/CORS validation
│   │   ├── logging.py        # Safe single-line text (dev/test) and JSON (prod) logging
│   │   └── errors.py         # Sanitized HTTP/validation/500 JSON error contract
│   ├── middleware/
│   │   ├── __init__.py
│   │   └── request_id.py     # Pure ASGI per-request UUID4 X-Request-ID ContextVar middleware
│   └── api/
│       ├── __init__.py
│       └── v1/
│           ├── __init__.py
│           ├── router.py     # Modular v1 router mounted at `API_V1_PREFIX`
│           └── endpoints/
│               ├── __init__.py
│               └── health.py # `GET /api/v1/health` liveness endpoint & Pydantic model
└── tests/
    ├── __init__.py
    ├── asgi_helpers.py       # Shared stdlib ASGI invocation helper (zero external HTTP clients)
    ├── test_config.py        # Settings precedence, validation, production checks, and logging tests
    ├── test_cors.py          # Allowlisted origins, preflight, and blocked-origin tests
    ├── test_errors.py        # 404/405/422/500 JSON envelopes, X-Request-ID, and secret redaction tests
    └── test_health.py        # Metadata, configured prefix health checks, and docs visibility tests
```

Reserved future module directories (not created prematurely): `app/schemas/`, `app/services/`, `app/repositories/`, `app/dependencies/`, and `app/integrations/`.

## Configuration & Environment Precedence
Configuration loads through `app/core/config.py` using **`pydantic-settings`** with strict precedence:
1. OS process environment variables (highest priority)
2. Local `api/.env` file (optional in development/testing; never committed)
3. Typed `Settings` defaults (lowest priority)

| Variable | Default | Notes & Validation |
|---|---|---|
| `APP_NAME` | `"Ruumivo API"` | Trimmed `1..120` chars, no control characters |
| `APP_VERSION` | `0.1.0` | Version characters only, reflected in OpenAPI & `/api/v1/health` |
| `APP_ENV` | `development` | Allowed: `development`, `testing`, `production` |
| `APP_DEBUG` | `false` | Boolean; **must** be `false` when `APP_ENV=production` |
| `APP_HOST` | `127.0.0.1` | Valid IP address or hostname |
| `APP_PORT` | `8000` | Integer `1..65535` |
| `API_V1_PREFIX` | `/api/v1` | Must start with `/` with no trailing `/` or whitespace |
| `LOG_LEVEL` | `INFO` | Allowed: `DEBUG`, `INFO`, `WARNING`, `ERROR`, `CRITICAL` |
| `API_DOCS_ENABLED` | `true` (`false` in prod) | Auto-disabled when omitted in production; explicitly `true` rejected in prod |
| `CORS_ALLOWED_ORIGINS` | `["http://localhost:3000","http://127.0.0.1:3000"]` | JSON array or comma-separated `http(s)://host[:port]` list; **wildcards (`*`) and paths rejected** |

### Production Hardening Rules
Starting with `APP_ENV=production` refuses unsafe configurations:
- Rejects `APP_DEBUG=true`
- Rejects `API_DOCS_ENABLED=true` (and auto-disables `/docs`, `/redoc`, and `/openapi.json` when omitted)
- Rejects missing or empty `CORS_ALLOWED_ORIGINS`
- Rejects non-HTTPS origins (`http://`) and loopback hostnames (`localhost`, `127.0.0.1`, `0.0.0.0`, `::1`)

> **Future Integration Variables (Deferred):** `SUPABASE_URL`, `SUPABASE_JWKS_URL` / JWT verifier settings, `REDIS_URL`, and AI provider API keys are intentionally excluded until their corresponding backend phases are implemented.

## Setup & Local Startup

Using `uv` (or standard `python3 -m venv` + `pip`):
```bash
cd api
cp .env.example .env          # Optional local reference; API starts cleanly without .env
uv venv --python 3.12 .venv
uv sync                       # Installs pinned fastapi, pydantic, pydantic-settings, and uvicorn
.venv/bin/python -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
```

Or using standard `venv` + `pip`:
```bash
cd api
python3.12 -m venv .venv
source .venv/bin/activate
pip install .
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
```

## Endpoints, CORS, Logging & Error Contract
- **Health Endpoint:** `GET http://127.0.0.1:8000/api/v1/health`
  ```json
  {
    "status": "ok",
    "service": "ruumivo-api",
    "version": "0.1.0"
  }
  ```
- **API Documentation (Development / Testing Only):**
  - Swagger UI: `/docs`, ReDoc: `/redoc`, OpenAPI JSON: `/openapi.json` (all return `404` when `APP_ENV=production` or `API_DOCS_ENABLED=false`).
- **CORS Policy:** Exact origin allowlisting via `CORS_ALLOWED_ORIGINS`, explicit methods (`GET`, `POST`, `PUT`, `PATCH`, `DELETE`, `OPTIONS`), explicit headers (`Authorization`, `Content-Type`, `X-Request-ID`), `allow_credentials=False`, `expose_headers=["X-Request-ID"]`.
- **Request Correlation (`X-Request-ID`):** Every HTTP response receives a fresh UUID4 hex `X-Request-ID` generated server-side (untrusted incoming `X-Request-ID` headers are ignored to prevent log forging).
- **Structured Error Envelope:** `404`, `405`, `422`, and unhandled `500` errors return a uniform JSON shape (`{"error": {"code": "...", "message": "...", "request_id": "..."}}`) without tracebacks, secrets, or raw submitted validation input values.
- **Safe Logging:** Development/testing emit single-line key-tagged text with newline escaping; production emits compact single-line JSON (`timestamp`, `level`, `logger`, `env`, `request_id`, `message`) without headers, cookies, Authorization tokens, or env secrets.

## Testing
Run the isolated standard-library unit & ASGI suite (requires zero unapproved test packages):
```bash
cd api
.venv/bin/python -m unittest discover -s tests -v
```

> **Optional Dev Tooling Note:** Packages such as `pytest`, `httpx`, `ruff`, and `mypy` remain uninstalled per `AGENTS.md` dependency approval rules unless explicitly approved.

## Pending Security & Backend Milestones
- Supabase JWT bearer verification, protected API dependencies, and per-user ownership checks alongside PostgreSQL RLS
- Pydantic domain request/response schemas and upload validation / EXIF stripping
- Rate limiting, AI provider abuse controls, and Redis / background worker queues
