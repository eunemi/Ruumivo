# Design-to-Shop Final Test & Performance Report (`PART 14.1`–`14.13`)

**Date:** 2026-12-31 · **Commit Baseline:** `977cb08` + audit remediations (`P14-AUD-002`, `P14-AUD-003`)

## 1. Automated Verification Commands & Observed Results
| Suite | Command | Exit Code | Result |
| --- | --- | --- | --- |
| Backend unit & integration + compileall | `cd api && .venv/bin/python -m unittest discover -s tests -p "test_*.py" && .venv/bin/python -m compileall -q app tests` | `0` | **`348/348` passed** (`54.541s`, `AUDIT_BACKEND_OK`; non-blocking `StarletteDeprecationWarning`) |
| Web typecheck | `cd web && npm run typecheck` | `0` | `tsc --noEmit` clean |
| Scoped ESLint (changed audit files) | `cd web && npx eslint src/app/robots.ts tests/public-catalogue.test.mjs` | `0` | `0` errors, `0` warnings |
| Web guardrail/unit tests | `cd web && npm test` | `0` | **`92/92` passed** across `14` suites (`AUDIT_WEB_OK`) |
| Web production build | `cd web && npm run build` | `0` | Next.js 16.5.0 Turbopack build succeeded (`ƒ /projects/[projectId]/rooms/[roomId]` & `ƒ /api/projects/[projectId]/rooms/[roomId]/workspace-summary`) |
| JS dependency audit | `cd web && npm audit --omit=dev` | `0` | `found 0 vulnerabilities` |

## 2. Measured Synthetic In-Memory Performance Benchmarks
Environment: Linux, Python 3.12 (`api/.venv`), in-memory test fixtures (`n=30` samples per microbenchmark, zero PostgreSQL/network latency included):
| Operation | Dataset | Samples | p50 | p95 | Max |
| --- | --- | --- | --- | --- | --- |
| `workspace_summary` | Full 18-step room summary | `30` | `0.23 ms` | `0.36 ms` | `0.66 ms` |
| `budget_recalc_50_items` | 50 budget items, 1 category | `30` | `0.12 ms` | `0.16 ms` | `0.17 ms` |
| `wishlist_list_items` | 3 saved items (2 variants + 1 product) | `30` | `0.29 ms` | `0.35 ms` | `0.42 ms` |
| `shopping_list_summary_30_items` | 30 manual items linked to budget | `30` | `0.49 ms` | `0.62 ms` | `0.67 ms` |
| `retailer_comparison_62_offers` | 62 eligible offers (top 50 returned) | `30` | `1.90 ms` | `2.33 ms` | `3.49 ms` |
| `budget_alternatives` (full-suite run) | 100 candidates (`PART148_SYNTH_100_CANDIDATES_MS`) | `1` | `12.84 ms` | N/A | N/A |
| Report generation (`PART 14.12`) | Not implemented | `0` | N/A | N/A | N/A |

## 3. Verification Not Executed (Environment Blockers)
- PostgreSQL migrations (`20261210`–`20261222000500`) & `supabase/tests/*.sql` (`:5432` not running)
- Supabase Auth/Data API/Storage/RPC multi-identity live tests (`supabase` CLI absent)
- Redis/RQ live worker failure tests (`127.0.0.1:6379` refused)
- Real AI provider visual quality evaluation (`0` approved paid calls)
- `pip-audit` (`pip` missing inside `api/.venv`), Playwright browser E2E, and `axe` CLI accessibility scan (`axe` absent)
