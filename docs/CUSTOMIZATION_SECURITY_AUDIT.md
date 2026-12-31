# Customization Security Audit (`PART 14.1`–`14.13`)

**Audit Date:** 2026-12-31 · **Git Baseline:** `977cb08` (`origin/main`) · **Mode:** Offline static, unit, and config audit (live PostgreSQL/Supabase/Redis unavailable).

## 1. Environment & Identity Matrix Status
- **Present binaries:** `psql`, `redis-cli`, `redis-server`, `docker`, `playwright`.
- **Absent / not running:** PostgreSQL (`:5432` no response), Redis (`127.0.0.1:6379` refused), `supabase` CLI, `axe` CLI, `pip` inside `api/.venv`.
- **Identity testing:** Cross-user isolation (`User A` vs `User B`), unauthenticated (`401`/`503`), and fail-closed gates were verified in offline unit/FastAPI `TestClient` suites. Live isolated-role testing against Supabase Data API, Storage buckets, RPCs, `admin`, `revoked_admin`, and `worker` identities remains **pending live infrastructure**.

## 2. Static & Structural Security Verification
- **Endpoint Auth Coverage (`get_current_user`):**
  - `customization.py`: `17/17` routes authenticated (fail-closed `503` without wiring).
  - `budget.py`: `18/18` routes authenticated.
  - `wishlists.py`: `14/14` routes authenticated.
  - `shopping_lists.py`: `17/17` routes authenticated.
  - `retailer_comparison.py`: `4/4` private routes authenticated (`2` public read-only catalogue endpoints).
  - `room_workspace.py`: `1/1` route authenticated.
- **Next.js Proxy Guards:** Automated scan across `/api/budget`, `/api/wishlists`, `/api/shopping-lists`, and `/api/projects` returned **0 missing `mutating: true` CSRF checks** on mutating handlers and **0 missing `validateUuidParams`** on dynamic segments.
- **Browser Storage / Secrets / Sinks:** `0` `localStorage`/`sessionStorage` occurrences across `PART 14` components/types/loaders; `0` wildcard CORS; `0` `NEXT_PUBLIC_` secret leaks; `0` unsafe DDL (`DROP TABLE`, `TRUNCATE`, `DELETE FROM`, `GRANT ... TO anon/PUBLIC`) in `20261221*`–`20261222*` migrations; `jsonLd` in `web/src/app/furniture/product/[slug]/page.tsx:96` escapes `<` to `\u003c`.
- **RLS & `SECURITY DEFINER`:** All `PART 14` tables enable RLS with owner `SELECT`-only policies for `authenticated` and `REVOKE ALL` from `PUBLIC, anon, authenticated`. All `SECURITY DEFINER` functions in `20261221*`–`20261222*` specify `SET search_path = ''`.
- **Dependencies:** `cd web && npm audit --omit=dev` → `found 0 vulnerabilities`. Python `pip-audit` unavailable offline (`api/.venv/bin/python` lacks `pip`).

## 3. Security Findings Register
| ID | Severity | Module | Location | Summary | Status |
| --- | --- | --- | --- | --- | --- |
| `P14-AUD-001` | **HIGH** | `PART 14.12` | Repo-wide (absent) | Shopping list export (PDF/XLSX/CSV/print) & secure sharing tokens are **not implemented**. | **Open** (unbuilt) |
| `P14-AUD-002` | **HIGH** | `PART 13.12`/`14.1–14.5` | [config.py](file:///home/rudra/Music/arya%20yadav%20project/api/app/core/config.py) | `APP_ENV=production` did not reject `PART 13.12` / `PART 14` AI mutation and `*_live_tests_enabled` flags if accidentally set. | **Fixed & Verified** (`test_config.py`) |
| `P14-AUD-003` | **MEDIUM** | `PART 14.9`/`14.10` | [robots.ts](file:///home/rudra/Music/arya%20yadav%20project/web/src/app/robots.ts) | `robots.ts` disallowed `/dashboard`, `/designer`, `/projects`, `/settings`, etc., but omitted `/wishlist` and `/shopping-list`. | **Fixed & Verified** (`public-catalogue.test.mjs`) |
| `P14-AUD-004` | **LOW** | `PART 14.7`/`14.9`/`14.10` | `supabase/migrations/20261222000100`, `000300`, `000400` | Omit explicit `GRANT ALL ... TO service_role` (present in `20261221000100`). Relies on Supabase default privileges. | Open (document/verify on live apply) |
| `P14-AUD-005` | **MEDIUM** | `PART 14.1`–`14.13` | Infra / CI | Live PostgreSQL/Supabase migration execution, RLS/RPC/Storage tests, Redis worker runtime, and `axe`/browser E2E not executed in this environment. | **Blocked** (pending infra) |
| `P14-AUD-006` | **LOW** | Pre-existing (`PART 13.3` / UI) | `web/src/components/react-bits/` | Unrelated pre-existing ESLint issues & `AdminLayout` (`CAT-AUD-006`) remain untouched outside `PART 14`. | Open (pre-existing) |

## 4. Detailed Remediations Applied in This Audit
- **`P14-AUD-002`:** Added strict production validation in [config.py](file:///home/rudra/Music/arya%20yadav%20project/api/app/core/config.py#L818-L847) blocking `ai_furniture_recognition_enabled`, all 5 `*_live_tests_enabled` flags, and all 9 `PART 14` customization flags when `APP_ENV=production`. Regression test `test_production_rejects_unapproved_part14_ai_and_live_test_flags` added in [test_config.py](file:///home/rudra/Music/arya%20yadav%20project/api/tests/test_config.py).
- **`P14-AUD-003`:** Added `"/shopping-list"` and `"/wishlist"` to `disallow` in [robots.ts](file:///home/rudra/Music/arya%20yadav%20project/web/src/app/robots.ts). Regression assertions added in [public-catalogue.test.mjs](file:///home/rudra/Music/arya%20yadav%20project/web/tests/public-catalogue.test.mjs).
