# Ruumivo Backend API (`api/`)

> **Status:** Foundation scaffold implemented (`0.1.0`). Only process liveness (`GET /api/v1/health`) and OpenAPI schema generation are active. Supabase JWT verification, database connections, Redis/background workers, room uploads, AI redesign orchestration, and product catalog matching belong to subsequent development phases.

## Baseline Environment
- **Python Baseline:** Python **3.12** (`requires-python = ">=3.12,<3.14"`, pinned locally in `.python-version`)
- **Framework:** FastAPI + Uvicorn (ASGI) + Pydantic v2
- **Virtual Environment:** Isolated inside `api/.venv/` (excluded from Git via root `.gitignore`)

## Directory Layout
```text
api/
├── .env.example              # Local environment placeholders (APP_NAME, APP_ENV, APP_HOST, APP_PORT)
├── .python-version           # Baseline Python 3.12 marker
├── pyproject.toml            # Minimal runtime dependencies (fastapi, pydantic, uvicorn)
├── uv.lock                   # Reproducible resolved lockfile
├── README.md                 # Backend setup, architecture, and security documentation
├── app/
│   ├── __init__.py
│   ├── logging.py            # Standard-library logger (`ruumivo.api`) without secret/body logging
│   ├── main.py               # `FastAPI` factory, lifespan logging, and v1 router registration
│   └── api/
│       ├── __init__.py
│       └── v1/
│           ├── __init__.py
│           ├── router.py     # `/api/v1` prefix router
│           └── endpoints/
│               ├── __init__.py
│               └── health.py # `GET /api/v1/health` liveness endpoint & Pydantic model
└── tests/
    ├── __init__.py
    └── test_health.py        # Standard-library unittest + ASGI tests (zero unapproved test deps)
```

Reserved future module directories (not created prematurely): `app/core/`, `app/schemas/`, `app/services/`, `app/repositories/`, `app/dependencies/`, and `app/integrations/`.

## Setup & Local Startup

Using `uv` (or standard `python3 -m venv` + `pip`):
```bash
cd api
cp .env.example .env          # Optional local reference; API starts cleanly even without .env
uv venv --python 3.12 .venv
uv sync                       # Installs pinned fastapi, pydantic, and uvicorn into api/.venv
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

## Endpoints & Development Documentation
- **Local Server URL:** `http://127.0.0.1:8000` (bound to loopback only)
- **Health Endpoint:** `GET http://127.0.0.1:8000/api/v1/health`
  ```json
  {
    "status": "ok",
    "service": "ruumivo-api",
    "version": "0.1.0"
  }
  ```
- **Interactive Docs (Development Only):**
  - Swagger UI: `http://127.0.0.1:8000/docs`
  - ReDoc: `http://127.0.0.1:8000/redoc`
  - OpenAPI JSON: `http://127.0.0.1:8000/openapi.json`
  > Note: Restrict or disable `/docs`, `/redoc`, and `/openapi.json` before public production deployment.

## Testing
Run the isolated test suite (uses Python standard library `unittest` and direct ASGI invocation—requires zero external test packages):
```bash
cd api
.venv/bin/python -m unittest discover -s tests -v
```

> **Optional Dev Tooling Note:** Packages such as `pytest`, `httpx`, `ruff`, and `mypy` are intentionally **not** installed per `AGENTS.md` dependency approval rules and await owner sign-off before adoption.

## Security Baseline & Future Responsibilities
- Cross-origin resource sharing (`CORSMiddleware`) is intentionally **unconfigured** (no wildcard or credentialed cross-origin rules); approved Next.js origins will be allowlisted when frontend-to-FastAPI integration begins.
- No credentials, secrets, `service_role` keys, or external connections are required or read during startup or `/api/v1/health` checks (`debug=False` prevents returning Python stack traces).
- **Upcoming Backend Security Milestones:** Supabase JWT bearer verification, per-user ownership checks alongside PostgreSQL RLS, Pydantic domain request validation, rate limiting, EXIF-stripping room image validation, AI abuse controls, and Redis/worker queue isolation.
