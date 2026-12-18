# Ruumivo — AI Privacy, Security & Financial Integrity Audit (`PART 12.14`)

> **Audit Status:** **`CONDITIONAL PASS` — Core Technical Controls Verified Offline; Live Supabase/RLS, Retention Fix, Admin RBAC & Legal Review Pending**

---

## 1. Threat Model & Key Security Controls Verified Offline

- **Authentication & Authorization:** Asymmetric JWKS JWT verification (`SupabaseJwtVerifier`), issuer/audience validation, `401` on missing/expired tokens, `404` cross-user isolation on projects, rooms, generations, designs, comparisons, and `/generations/estimate`.
- **Database & RLS Hygiene:**
  - Every `SECURITY DEFINER` function across all SQL migrations enforces `SET search_path = ''`.
  - All private Storage buckets (`avatars`, `room-originals`, `generated-designs`) remain **`public = false`** (zero `public = true` buckets in `supabase/migrations/`).
  - Append-only triggers protect `public.ai_credit_ledger` and `public.ai_admin_audit_events`.
  - Confidential tables (`ai_provider_pricing`, `ai_global_budget_windows`, `ai_spending_reservations`, `ai_runtime_controls`, `ai_spending_alerts`, `ai_admin_audit_events`) grant zero `anon` or `authenticated` privileges.
- **Prompt Injection Defense:** Strict input validation (`scan_untrusted_preferences_security`), `[UNTRUSTED_USER_STYLE_CONTEXT]` delimiting, compaction protection for mandatory architectural rules, and Pydantic `extra="forbid"` rejecting arbitrary provider/model/path/prompt fields. Residual model-level injection risk remains documented (keyword/delimiter guards alone cannot mathematically eliminate adversarial multimodal behavior).
- **Private Media & Browser Security:**
  - All private signed URLs render via native `<img>` with `referrerPolicy="no-referrer"` (never routed through `/_next/image`), omitted from Pydantic `repr`, never stored in `localStorage`/`sessionStorage`, and served with `Cache-Control: private, no-store`.
  - Baseline `Content-Security-Policy` (`base-uri 'self'; frame-ancestors 'none'; object-src 'none'; form-action 'self'`) added in `web/next.config.ts` alongside existing `nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy`, and `Permissions-Policy`.
  - Dependency checks: `uv lock --check` (`46` packages OK), `npm audit --omit=dev` (`0` vulnerabilities across production dependencies).
- **Financial & Cost-Control Integrity (`PART 12.13`):**
  - `Decimal`-only arithmetic (`quantize_money()` rejects `float` with `TypeError`), `NUMERIC(14, 6)` in PostgreSQL, currency separation, inactive unverified pricing seed rows (`ai_pricing_active_requires_verified`), parent/child reservation non-double-counting, locked uncertain outcomes, idempotent `event_key`/`operation_id`, and fail-closed `require_ai_admin` (`403`).

---

## 2. Privacy & Provider Data Processing Lifecycle

| Stage | Current Control | Open / Legal Review Item |
|---|---|---|
| Collection & Normalization | Upload MIME/byte/pixel validation, EXIF/GPS stripping, orientation normalization | Confirm DPDP Act privacy notice wording via qualified counsel |
| Private Storage | Private buckets, canonical owner-prefixed paths, short-TTL signed URLs (`300s`) | Fix `RoomImageService.complete_upload()` immediate deletion of superseded originals (`F-AUD-02`) |
| External AI Processing | Explicit `consent_confirmed` + `consent_policy_version` (`dpdp-v1`) checked pre-submit | Verify vendor DPA, ZDR/non-training terms, processing region & subprocessors before activation |
| Retention & Deletion | Two-phase DB/Storage deletion (`deletion_pending` -> `deleted`), room deletion guard | Formalize legal/tax retention durations & backup deletion disclosures |
| Sharing & Export (`PART 12.12`) | **Not implemented** | Complete full token hashing, expiration, revocation & export security audit once built |

---

## 3. Defects & Findings Register

| ID | Severity | Component | Finding Summary | Status |
|---|---|---|---|---|
| `F-AUD-01` | **High** | `PART 12.12` | Save, Favorite, Download, Export & Secure Sharing not implemented in repository | **Open (Blocker for full Part 12)** |
| `F-AUD-02` | **High** | `api/app/services/room_images.py` | `complete_upload()` deletes superseded `previous_path` Storage objects immediately, impacting historical `PART 12.10` comparisons | **Open (Blocker)** |
| `F-AUD-03` | **Medium** | `api/app/api/v1/endpoints/ai_usage.py` | Broad `except Exception: pass` silently masked DB read errors as `0` counts | **Fixed** (replaced with sanitized `_logger.warning` logging) |
| `F-AUD-04` | **Medium** | `web/next.config.ts` | Missing baseline `Content-Security-Policy` response header | **Fixed** (added restrictive `base-uri`, `frame-ancestors`, `object-src`, `form-action`) |
| `F-AUD-05` | **Medium** | `expanded-comparison-dialog.tsx` | Missing `Tab`/`Shift+Tab` keyboard focus trap inside `aria-modal="true"` dialog | **Fixed** (added focus cycling trap) |
| `F-AUD-06` | **Medium** | `api/app/services/ai_cost_controls.py` | `AIRateLimitService` uses in-process memory instead of Redis for multi-worker sharing | **Open** |
| `F-AUD-07` | **High** | `api/app/dependencies/admin.py` | No trusted server-side admin RBAC role system exists (`403` fail-closed) | **Open (Blocker for admin dashboard)** |
| `F-AUD-08` | **High** | Live Infra / Pricing / PoC | Migrations `20261218000100`–`20261219000300` unapplied; pricing rows unverified (`verified_at=NULL`); zero live DB concurrency or paid AI evaluations run | **Open (Blocker)** |
| `F-AUD-09` | **Low** | Runtime / Tooling | Node `v20.19.5` deprecation warning from `@supabase/supabase-js`; Starlette `httpx` TestClient warning; no Playwright E2E suite | **Open** |
| `F-AUD-10` | **Low** | `api/tests/test_worker.py` | `test_worker_sigterm_graceful_shutdown_returns_zero` raced startup with fixed `time.sleep(0.5)` before `SIGTERM` handler registration (`-15 != 0` under load) | **Fixed** (waits for `"Worker started"` on `stdout` with bounded timeout before `SIGTERM`) |
