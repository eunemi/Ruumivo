# Ruumivo — Catalogue Integration Test & Performance Report (`PART 13.14`)

> **Environment Note:** Offline / isolated verification only. No live PostgreSQL server (`/var/run/postgresql:5432 - no response`), Redis (`127.0.0.1:6379 - Connection refused`), Supabase CLI, or approved external AI provider exists in this workspace. All mocked/fixture tests are explicitly distinguished from pending live E2E workflows.

## 1. Executed Test Commands & Exact Results

| Suite | Command | Exit | Count / Result |
| --- | --- | --- | --- |
| Import regression (`CAT-AUD-001`) | `cd api && .venv/bin/python -m unittest tests/test_catalogue_imports.py -v` | `0` | `6/6` passed (`0.788s`) |
| Full backend suite (`13.1`–`13.13`) | `cd api && .venv/bin/python -m unittest discover -s tests -p "test_*.py"` | `0` | **`301/301`** passed (`46.326s`, `0` skipped) |
| Web typecheck, scoped ESLint, unit tests & build (`CAT-AUD-002`/`003`) | `cd web && npm run typecheck && npx eslint src/app/sitemap.ts src/app/robots.ts tests/public-catalogue.test.mjs && npm test && npm run build` | `0` | **`66/66`** web tests passed (`830.45ms`, `0` skipped); `next build` clean (`.next/static/chunks/`: `1.6M` total, largest chunk `224K`) |
| Production HTTP auth-gate smoke (`next start -p 3113`) | `curl` against design detail page, recommendations proxy, estimate proxy | `0` | `307` -> `/login`, `503`, `503` — all `cache-control: private, no-store` |
| Dependency audit | `cd web && timeout 10 npm audit --omit=dev --json` | `0` | `0` vulnerabilities |

## 2. Actual Measured Performance Benchmarks (Synthetic In-Memory Fixtures)
*Conditions:* Local Linux host, Python 3.12 virtualenv, synthetic in-memory `_Snapshot` / CSV payloads (**not** production PostgreSQL, network, or Storage latency).

**Bulk CSV Parse + Validate Throughput (`test_catalogue_imports.py`):**
| Rows | Elapsed (`s`) | Throughput (`rows/s`) |
| --- | --- | --- |
| `100` | `0.0014` | `71,330.8` |
| `1,000` | `0.0142` | `70,317.8` |
| `10,000` | `0.2513` | `39,791.5` |

**Recommendation & Furnishing Summary Latency (`samples=15` per scale, Python in-memory):**
| Products (`n`) | `recommend_for_design` `p50` | `recommend_for_design` `p95` | `estimate_summary` `p50` | `estimate_summary` `p95` |
| --- | --- | --- | --- | --- |
| `100` | `1.62ms` | `2.98ms` | `0.07ms` | `0.20ms` |
| `1,000` | `1.26ms` | `1.59ms` | `0.11ms` | `0.34ms` |
| `10,000` | `2.03ms` | `2.92ms` | `5.38ms` | `6.63ms` |

*Single cold `TestClient` call measured in `PART 13.13` (`test_furniture_recommendations.py`):* `GET /furniture-recommendations` = `61.58ms`; `POST /furniture-summary/estimate` = `2.12ms`.

## 3. End-to-End Workflows A–E Status
| Workflow | Status | Reason |
| --- | --- | --- |
| A — Admin Catalogue Creation | **Offline unit-verified only** | Live PostgreSQL RPC execution & Storage bucket missing |
| B — Public Furniture Discovery | **Offline + earlier unconfigured browser check** | Live seeded catalogue DB/Storage missing |
| C — Bulk Catalogue Import | **Offline unit-verified only** | Live DB/Storage/Redis worker & `catalogue.import.execute` grant missing |
| D — AI Design-to-Shop | **Blocked (offline verified)** | Approved vision provider, DPDP consent ledger & live DB/Storage missing |
| E — Security & Revocation | **Offline unit + `next start` gate verified** | Live PostgreSQL RLS, direct Supabase Data API bypass & Storage revocation tests pending |
