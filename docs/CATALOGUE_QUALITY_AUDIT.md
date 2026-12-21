# Ruumivo — Catalogue Quality Audit (`PART 13.14`)

> **Verdict:** **`CONDITIONAL PASS`** — Zero critical/high blocking defects remain in offline-verified code paths; three confirmed defects (`CAT-AUD-001`–`003`) were fixed with regression tests. Live PostgreSQL/Storage/Redis execution, `PART 13.3` `AdminLayout`, and approved AI vision provider evaluation remain pending.

## 1. Audit Scope & Methodology
Audited actual source files, SQL migrations (`20261219000400`–`20261220000900`), SQL verification scripts, FastAPI endpoints/services, Next.js App Router pages/proxies/components, dependency manifests, SEO files, and test suites across `PART 13.1`–`PART 13.13`.
No prior prompt or document was assumed complete without inspecting code and running verification commands.
Local infrastructure check confirmed:
- PostgreSQL: `/var/run/postgresql:5432 - no response`
- Redis: `127.0.0.1:6379 - Connection refused`
- Supabase CLI: `supabase CLI not found`

## 2. Module-by-Module Classification (13 Modules)

| Module | Title | Classification | Key Evidence & Pending Gap |
| --- | --- | --- | --- |
| `13.1` | Catalogue Architecture & DB Schema | Partially implemented | `20261219000400_furniture_catalogue_schema.sql`, taxonomy seed, `test_catalogue_schemas.py`; live PG/RLS pending |
| `13.2` | Admin Auth & RBAC | Partially implemented | `20261220000100_admin_rbac_and_audit.sql` (8/8 `SECURITY DEFINER` + `SET search_path = ''`), FastAPI RBAC deps; live PG/MFA/bootstrap pending |
| `13.3` | Admin Dashboard & Layout | Not implemented | No `web/src/app/(protected)/admin/layout.tsx` sidebar shell (`admin/page.tsx` renders `AdminFoundationOverview` only) |
| `13.4` | Category & Subcategory Management | Partially implemented | `20261220000200_furniture_category_management.sql` (max depth `3`, subtree cycle check), `/admin/categories`; live PG & `13.3` pending |
| `13.5` | Product CRUD & Management APIs | Partially implemented | `20261220000300_furniture_product_management.sql`, `admin_can_edit_furniture_product` draft-only guard, `/admin/products*`; live PG & `13.3` pending |
| `13.6` | Product Images & Media Management | Partially implemented | `20261220000400_furniture_media_management.sql`, private `catalogue-media`, Pillow WebP pipeline; rights approval disabled & live Storage pending |
| `13.7` | Attributes, Pricing & Availability | Partially implemented | `20261220000500_furniture_attributes_pricing_availability.sql`, `ON DELETE RESTRICT` on offer observations, Decimal pricing; live PG pending |
| `13.8` | Brand & Retailer Management | Partially implemented | `20261220000600_furniture_brand_retailer_management.sql`, `RetailerUrlValidator`; domain approval disabled & live PG/Storage pending |
| `13.9` | Public Furniture Catalogue | Partially implemented | Read-only `/api/v1/catalogue/*`, `/furniture*`, `ProductPreviewDialog`, hardened `robots.ts`/`sitemap.ts`; live PG/Storage pending |
| `13.10` | Product Details, Search & Filters | Partially implemented | `20261220000700_furniture_search_and_facets.sql` (`tsvector` + `GIN`), safe JSON-LD, same-variant/offer filters; live PG plans & `pg_trgm` decision pending |
| `13.11` | Bulk Product Import & Validation | Partially implemented | `20261220000800_catalogue_bulk_imports.sql`, hardened stdlib CSV/XLSX parser (`CAT-AUD-001` fixed), `/admin/import*`; live DB/Storage/Redis & `openpyxl` decision pending |
| `13.12` | AI Furniture Recognition & Matching | Blocked | `20261220000900`, `DisabledVisualSimilarityService`, deterministic ranking, fail-closed `503` APIs; blocked by vision provider approval & live DB/Storage |
| `13.13` | Recommendations & Interactive Hotspots | Blocked | `recommendations.py`, `hotspots.ts`, `<ShopYourDesignSection />`, Decimal summary, fail-closed `503` APIs; blocked by `13.12` approval & live E2E |

**Summary Counts:** Verified (full live acceptance): `0` · Partially implemented: `10` · Not implemented: `1` · Blocked: `2` · Failed verification: `0` (Total: `13`).

## 3. Database Integrity, Search & Pricing Findings
- **Historical & Audit Protection:** `furniture_offer_observations.offer_id` uses `ON DELETE RESTRICT`; `admin_user_roles.user_id`/`role_id` and `catalogue_import_jobs.created_by` use `ON DELETE RESTRICT`; `admin_audit_logs.actor_user_id` uses `ON DELETE SET NULL`. `furniture_catalogue_matches` enforces composite FKs `(variant_id, product_id)` and `(retailer_offer_id, variant_id) ON DELETE SET NULL (retailer_offer_id)` (PostgreSQL 15+ column-list syntax).
- **Pricing Precision:** All authoritative monetary calculations use Python `Decimal` and PostgreSQL `NUMERIC`. Stale, unknown, and cross-currency offers are excluded from `estimated_subtotal` and mark `is_subtotal_incomplete=True`.
- **Search Correctness:** `public_search.py` enforces Unicode NFKC normalization, bounded query/token counts, word-start prefix matching, same-variant and same-offer filtering, and zero `pg_trgm`/`pgvector` extensions.

## 4. Defect Register & Resolutions

| ID | Severity | Module | Finding & Root Cause | Status | Evidence |
| --- | --- | --- | --- | --- | --- |
| `CAT-AUD-001` | MEDIUM | `13.11` | `import_parser.py` accepted `TargetMode="External"` or `..` in `xl/_rels/workbook.xml.rels` and allowed malformed non-integer `r`/`s` indices to raise unhandled `ValueError`. | **Fixed** | Explicit rejection + `ImportFileSecurityError`; regression test `test_xlsx_external_relationship_and_malformed_row_index_rejected` passed (`6/6`) |
| `CAT-AUD-002` | MEDIUM | `13.9` | `web/src/app/sitemap.ts` queried only `page: 1, limit: 100`, silently dropping products beyond 100. | **Fixed** | Bounded loop (`MAX_SITEMAP_PAGES = 10`, up to `1,000` eligible products); verified in `web/tests/public-catalogue.test.mjs` |
| `CAT-AUD-003` | LOW | `13.9` | `web/src/app/robots.ts` omitted `sitemap:` directive when indexing is enabled with an explicit HTTPS `NEXT_PUBLIC_SITE_URL`. | **Fixed** | Added `resolveConfiguredHttpsSitemap()` emitting `sitemap` only for explicit HTTPS origins |
| `CAT-AUD-004` | LOW | `13.12` | `furniture_catalogue_matches` uses `ON DELETE CASCADE` on `product_id`/`(variant_id, product_id)` (safe via API since product deletion is disabled, but direct DB deletes would cascade historical matches). | Open (documented) | Noted in `docs/CATALOGUE_QUALITY_AUDIT.md`; revisit only if direct product deletion is ever enabled |
| `CAT-AUD-005` | INFORMATIONAL | `13.13` | `DesignFurnishingSummaryService.estimate_summary()` builds `products_by_id` over all `snap.products` per call (`est_p50=5.38ms` at `10,000` products vs `0.11ms` at `1,000`). | Open (optimization) | Pre-index `products_by_id` on `_Snapshot` in a future optimization |
| `CAT-AUD-006` | HIGH (Scope Gap) | `13.3` | Unified `AdminLayout` sidebar shell is not implemented (`admin/` has no `layout.tsx`). | Open (not started) | Verified via directory listing |
