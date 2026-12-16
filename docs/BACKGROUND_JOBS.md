# Ruumivo Background Job Processing Foundation (`Redis` + `RQ` + `PostgreSQL`)

> **Status:** Foundation Implemented (`0.1.0` — `CONDITIONAL PASS`). Real local `redis-server` (`v8.0.6`), `rq==3.1.0` (`JSONSerializer`), FastAPI `/api/v1/health/ready`, `/api/v1/jobs/{job_id}`, `/api/v1/jobs/{job_id}/cancel`, worker CLI (`python -m app.jobs.worker`), dev diagnostic CLI (`python -m app.jobs.demo_cli`), and PostgreSQL CAS/lease SQL migration (`supabase/migrations/20261217000100_background_jobs.sql`) are implemented and verified against real local Redis + mocked PostgREST HTTP bridge (`119/119` backend tests passing). Live hosted/local Supabase PostgreSQL execution of the SQL migration, AI interior design workers, furniture matching jobs, WebSockets/SSE, and frontend job UI remain **pending**.

---

## 1. Framework Choice & Serialization Security
- **Selected Worker Stack:** **`rq==3.1.0`** + **`redis==8.2.1`** (+ transitive `croniter==8.0.0`, `python-dateutil==4.0.0`, `tzdata==2026.6`).
- **Why RQ:** Simplest maintained Python+Redis queue compatible with Python `3.12`, supporting per-job timeouts (`BaseTimeoutException`), scheduled backoff retries (`rq.Retry`), worker liveness sets (`rq:workers`), `--burst` test execution, and strict JSON payload serialization without heavy Celery broker/backend sprawl.
- **Zero-Pickle Rule:** Both queue enqueueing (`app/integrations/redis.py`, `app/jobs/dispatcher.py`) and worker execution (`app/jobs/worker.py`) pin `serializer=rq.serializers.JSONSerializer` and `log_job_description=False`. Pickle deserialization is disallowed so compromised or stale Redis keys cannot trigger arbitrary code execution.
- **ID-Only Dispatch:** Redis receives **only** the registered dotted task entrypoint (`app.jobs.worker.execute_background_job`) and the durable `job_id` UUID string. No room photos, prompts, signed URLs, JWTs, or database credentials are stored in Redis.

---

## 2. Redis Configuration & TLS Security
Configured centrally in `api/app/core/config.py` and templated in `api/.env.example`:

| Variable | Default (`dev`/`test`) | Purpose & Constraints |
| :--- | :--- | :--- |
| `REDIS_URL` | `None` (template: `redis://127.0.0.1:6379/0`) | Marked `repr=False` and omitted from `safe_summary()`. Credentials redacted via `redact_redis_url()` in all logs. **Production requires `rediss://` TLS and rejects localhost/loopback hosts.** |
| `REDIS_CONNECT_TIMEOUT_SECONDS` | `5.0` | TCP connect timeout (`0.5`–`30.0s`). |
| `REDIS_SOCKET_TIMEOUT_SECONDS` | `5.0` | Socket read/write timeout (`0.5`–`60.0s`). |
| `REDIS_MAX_CONNECTIONS` | `20` | Bounded Redis connection pool size (`1`–`200`). |
| `JOB_QUEUE_NAME` | `ruumivo-default` | Base queue name; resolved per environment as `{app_env}-{job_queue_name}` (e.g., `development-ruumivo-default`, `testing-ruumivo-default`, `production-ruumivo-default`). |
| `JOB_DEFAULT_TIMEOUT_SECONDS` | `300` | Per-attempt execution timeout (`5`–`3600s`). |
| `JOB_LEASE_TTL_SECONDS` | `360` | DB worker lease duration; enforced strictly greater than `JOB_DEFAULT_TIMEOUT_SECONDS`. |
| `JOB_MAX_RETRIES` | `3` | Retry count after initial attempt (`0`–`10`). |
| `JOB_RETRY_BACKOFF_BASE_SECONDS` | `5.0` | Exponential backoff base with ±15% bounded jitter. |
| `JOB_RESULT_TTL_SECONDS` | `86400` | Redis job result metadata retention (`60`–`604800s`). |
| `JOB_MAX_PENDING_PER_USER` | `5` | Max concurrent active jobs (`queued`, `running`, `retrying`) per authenticated user. |
| `JOB_QUEUE_MAX_DEPTH` | `1000` | Backpressure cap rejecting submissions cleanly with HTTP `429 job_limit_exceeded`. |
| `JOB_MAX_PAYLOAD_BYTES` | `8192` | Max canonical sanitized JSON payload bytes persisted per job. |
| `ENABLE_DIAGNOSTIC_JOBS` | `true` (dev/test) | Controls `diagnostic_echo`; rejected (`ValidationError`) if set `true` when `APP_ENV=production`. |

---

## 3. Local Redis Setup & Worker Startup
### Local Loopback Docker Redis (`docker-compose.yml`)
Binds strictly to `127.0.0.1:6379` (never `0.0.0.0`), runs `redis:8-alpine` with AOF persistence (`--appendonly yes`), `256mb` cap, and **`--maxmemory-policy noeviction`** so queued RQ job keys are never silently evicted under memory pressure:

```bash
docker compose up -d redis
docker compose ps
```

### Independent Worker & Dev Diagnostic CLI
Run FastAPI and the RQ worker as **separate processes**:

```bash
# Terminal 1: FastAPI API server
cd api && .venv/bin/python -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload

# Terminal 2: Independent RQ worker (with retry scheduler + startup lease recovery)
cd api && .venv/bin/python -m app.jobs.worker

# Useful worker operational modes:
cd api && .venv/bin/python -m app.jobs.worker --recover-only   # Reclaim expired leases / pending_enqueue outbox & exit
cd api && .venv/bin/python -m app.jobs.worker --burst          # Process queued work cleanly & exit

# Optional dev diagnostic submission (blocked automatically in APP_ENV=production):
cd api && .venv/bin/python -m app.jobs.demo_cli --user-id <USER_UUID> --message "smoke" --iterations 3
```

---

## 4. Durable Authoritative State (`public.background_jobs`)
PostgreSQL is the single source of truth (`supabase/migrations/20261217000100_background_jobs.sql`). Redis serves purely as an ephemeral wakeup/work queue.

### Lifecycle States & Permitted Transitions
- **Allowed statuses:** `queued`, `running`, `retrying`, `succeeded`, `failed`, `cancelled`.
- **Terminal states (`succeeded`, `failed`, `cancelled`):** Immutable once reached (`enforce_background_job_integrity()` database trigger rejects backward overwrites).
- **Progress (`progress`):** Integer `0..100` or `NULL`. Updated monotonically by lease-holding workers alongside lease renewal.

### Worker Lease Fencing & Crash Recovery
1. Workers claim eligible jobs via `claim_background_job_attempt(p_job_id, p_lease_seconds)` which atomically increments `attempt_count`, checks project/room existence & non-archived status, sets `status = 'running'`, and rotates a cryptographic UUID `lease_token` with `lease_expires_at`.
2. Progress renewals (`update_background_job_progress`), completion (`complete_background_job_attempt`), cancellation confirmation (`acknowledge_background_job_cancelled`), and failure recording (`fail_or_retry_background_job`) **require matching `lease_token` and `status = 'running'`**, fencing out any stale timed-out or zombie worker.
3. `recover_stale_background_jobs()` reclaims expired `running` leases (`cancel_requested = true` -> `cancelled`; within retry budget -> `retrying` + RQ re-enqueue; retry budget exhausted -> `failed`) and reconciles orphaned `pending_enqueue` outbox rows older than `30s`.

### Authentication & RLS Separation
- **Browser / API User Requests:** Authenticated via Supabase JWT -> FastAPI forwards user Bearer JWT with `SELECT`-only RLS on `public.background_jobs` (`auth.uid() = user_id`). Direct client `INSERT`/`UPDATE`/`DELETE` mutations are blocked both by privilege revocations and trigger error `42501`.
- **Trusted Worker / API State Mutations:** Executed via isolated server-only `SUPABASE_SECRET_KEY` client calling `SECURITY DEFINER` RPCs (`REVOKE ALL` from `PUBLIC`, `anon`, `authenticated`; `GRANT EXECUTE` exclusively to `service_role`).
- **Payload Secret Rejection:** Application sanitizer (`sanitize_and_fingerprint_payload`) AND database trigger (`enforce_background_job_integrity`) reject payload keys matching `access_token`, `refresh_token`, `signed_url`, `service_role`, `supabase_secret_key`, `password`, or `redis_password`.

---

## 5. Outbox Pattern, Idempotency & Backpressure
1. FastAPI pre-validates registered task types (`resolve_registered_task`), sanitized payloads, ownership, and Redis ping before creating a DB row.
2. `create_or_get_background_job` acquires an advisory lock per `(user_id, job_type)`, checks per-user active job quota (`job_max_pending_per_user`), and deduplicates on explicit `(user_id, job_type, idempotency_key)`:
   - Same canonical SHA-256 `request_fingerprint` returns existing record (`200`/no duplicate enqueue).
   - Mismatched parameters with the same key returns HTTP `409 idempotency_conflict`.
3. Newly created rows start with `enqueue_state = 'pending_enqueue'`. If Redis dispatch fails synchronously, `mark_background_job_dispatch_failed` transitions the row cleanly to `status = 'failed'` (`error_code = 'queue_dispatch_failed'`); if a process crash leaves a dispatched row in `pending_enqueue`, `recover_stale_background_jobs` or an idempotent retry reconciles it cleanly.

---

## 6. HTTP Endpoints & Future Frontend Polling Contract
All job endpoints enforce Bearer JWT verification, `Cache-Control: private, no-store`, non-enumeration (`404` for inaccessible/missing jobs), and omit internal `payload`/`lease_token` fields:

| Method & Path | Auth | Behavior |
| :--- | :--- | :--- |
| `GET /api/v1/health` | Public | FastAPI process liveness (`200` even when DB or Redis is unconfigured/down). |
| `GET /api/v1/health/ready` | Public | Sanitized dependency readiness (`process`, `database`, `redis`, `worker_active`); returns `200` when DB + Redis are healthy, else `503` without leaking internal hosts/secrets. |
| `GET /api/v1/jobs/{job_id}` | `Bearer` | Returns caller-owned `BackgroundJobResponse` (`status`, `progress`, `attempt_count`, `cancel_requested`, `error_code`, timestamps). |
| `POST /api/v1/jobs/{job_id}/cancel` | `Bearer` | Immediately cancels `queued`/`retrying` jobs (+ removes queued RQ handle); sets `cancel_requested = true` on `running` jobs without faking completion (`worker` finishes or aborts cooperatively). Returns `409 job_state_conflict` for terminal jobs. |

### Recommended Frontend Polling Contract *(Phase 3B+ — UI Pending)*
- Poll `GET /api/v1/jobs/{job_id}` at **1.5s–2s intervals** (with exponential backoff up to **5s** for longer tasks and pause on `document.hidden`), stopping immediately upon `succeeded`, `failed`, or `cancelled`.
- WebSockets / Server-Sent Events remain explicitly **deferred** per `docs/ARCHITECTURE.md` decision #4 until polling bottlenecks are demonstrated.

---

## 7. Known Limits & Verification Scope
- **Verification Scope (`CONDITIONAL PASS`):** Verified `119/119` backend checks including **live local `redis-server v8.0.6` readiness (`GET /api/v1/health/ready`), real `rq.Queue` (`JSONSerializer`, zlib-compressed JSON verification), real `python -m app.jobs.demo_cli` + `python -m app.jobs.worker --burst` + `--recover-only` + `SIGTERM` graceful shutdown**, while Supabase PostgREST/RPCs ran against `LocalSupabaseHttpBridge` / `MockJobsSupabaseBackend` because live Supabase PostgreSQL credentials (`api/.env`) are not configured locally.
- **Cancellation Limit:** RQ cannot forcefully kill an arbitrary external HTTP/GPU request mid-execution inside a task handler cleanly; cooperative cancellation checks (`ctx.is_cancellation_requested()`) stop handlers at safe checkpoints.
- **Retry / Future Billing Caveat:** When external paid AI generation APIs are introduced, automatic retries on partially completed vendor calls could double-bill unless external vendor idempotency keys and credit accounting are wired before enabling `auto_retry_allowed=True` for AI tasks.
