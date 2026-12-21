# Ruumivo — Bulk Product Import & Validation (`PART 13.11`)

> **Status:** **`CONDITIONAL PASS` — Private `catalogue-imports` Storage & Staging Migration, Hardened Stdlib CSV/XLSX Parser & Templates, `CatalogueImportValidationService`, Dependency-Aware Executor, Worker Registration, Admin APIs & `/admin/import*` UI Complete; Live PostgreSQL/Storage/Redis Worker Wiring, `PART 13.3` `AdminLayout`, `catalogue.import.execute` Role Grant & Optional `openpyxl` Approval Pending**

---

## 1. Formats, Templates & Dependency Policy

- **No unapproved dependencies installed:** `openpyxl` and `defusedxml` are **not** installed or approved in `api/pyproject.toml`.
  - **CSV:** Python stdlib `csv` (`utf-8-sig` BOM handling, quoted fields, Unicode names, strict cell/row/column caps).
  - **XLSX:** Hardened stdlib `zipfile` + entity-safe `xml.etree.ElementTree` parser/generator. Rejects legacy `.xls` (OLE2), macro-enabled `.xlsm`, `vbaProject.bin`, `xl/macrosheets/`, `xl/externalLinks/`, executables, path traversal, XML `<!DOCTYPE`/`<!ENTITY`, ZIP bombs (`> 50 MB` uncompressed or `> 25×` ratio), and `<f>` formula cells.
- **Versioned Templates (`v1.0.0`):** `products`, `variants`, `attributes`, `offers`, `price_availability`, and multi-sheet `workbook` (`Products`, `Variants`, `Attributes`, `Offers`, `Instructions`). Every example row is explicitly synthetic.

---

## 2. Database & Private Storage (`20261220000800_catalogue_bulk_imports.sql`)

- Private bucket `catalogue-imports` (`public = false`, `20 MB`, zero direct client policies).
- `public.catalogue_import_jobs` (`service_role` only, RLS enabled, partial unique index limiting `<= 1` active import per admin, `7-day` retention default, all 11 lifecycle states: `uploaded`, `validating`, `validation_failed`, `ready_for_import`, `queued`, `processing`, `completed`, `partially_completed`, `failed`, `cancelled`, `reconciliation_required`).
- `public.catalogue_import_rows` (`service_role` only, RLS enabled, separates `validation_status` from `execution_status`, `UNIQUE(import_job_id, sheet_name, row_number)`).
- Audited `service_role`-only RPCs: `admin_create_catalogue_import_job` and `admin_request_catalogue_import_cancel`.

---

## 3. Validation, Execution, Recovery & RBAC

- **Permissions:** Requires `admin.access`, `catalogue.read`, and `catalogue.import.execute` (`requires_mfa = true`, **intentionally unassigned by default** in `PART 13.2` until explicitly granted via governance). Execution also revalidates resource-specific permissions (`catalogue.products.create`, `catalogue.variants.manage`, `catalogue.attributes.manage`, `catalogue.offers.manage`) before every batch.
- **Dry-Run Snapshots (`CatalogueImportValidationService`):** Pure mutation-free validator binding `validation_snapshot_hash` to `(source_sha256, mapping_config, import_mode, validation_version)`. Rejects stale snapshots, duplicate SKUs/slugs/offers, arbitrary column mappings, inactive categories, unapproved retailer domains (`RetailerUrlValidator`), invalid Decimal prices, missing timestamps, and unknown references.
- **Dependency-Aware Executor (`execute_validated_import_batches`):**
  - Order: `products -> variants -> attributes -> offers -> price_availability`.
  - Newly imported products are **forced to `draft`**.
  - Parent failures skip dependent child rows.
  - Uncertain commit outcomes (`UncertainCommitError`) halt immediately with `reconciliation_required` (zero blind retry; `auto_retry_allowed = False` in `TASK_REGISTRY`).
  - Cooperative cancellation between safe boundaries (`cancelled`).
- **Retention Guard (`is_import_eligible_for_retention_purge`):** Never deletes active imports or unresolved `reconciliation_required` records.
- **CSV Export Security (`build_csv_error_report`):** Neutralizes formula-triggering prefixes (`=`, `+`, `-`, `@`, `\t`, `\r`).

---

## 4. API Endpoints & Admin UI

- FastAPI (`/api/v1/admin/imports`): `GET /templates`, `GET /templates/{template_type}?format=csv|xlsx`, `POST ""`, `GET ""`, `GET /{import_id}`, `PUT /{import_id}/mapping`, `POST /{import_id}/validate` (`202`), `GET /{import_id}/preview`, `POST /{import_id}/execute` (`202`), `POST /{import_id}/cancel`, `GET /{import_id}/errors?format=json|csv`, `GET /{import_id}/report`.
- Frontend: `/admin/import` and `/admin/import/[importId]` (+ 11 CSRF-guarded/binary-streaming Next.js proxy routes). Fails closed with `503 IMPORT_BACKEND_NOT_CONFIGURED` until live DB/Storage/worker adapter is attached.

---

## 5. Measured Offline Benchmarks (`api/tests/test_catalogue_imports.py`)

Measured locally on Python 3.12 (`parse_csv_bytes` + `CatalogueImportValidationService.validate`, in-memory reference snapshot — **NOT** live PostgreSQL throughput):
- `100` rows: `0.0008s` (`126,607.4` rows/s)
- `1,000` rows: `0.0060s` (`166,092.5` rows/s)
- `10,000` rows: `0.1201s` (`83,257.5` rows/s)

---

## 6. Pending Prerequisites & Limitations

- No live PostgreSQL server, `supabase` CLI, or Storage bucket configured in workspace (`/var/run/postgresql:5432 - no response`); live migration, RLS, Storage, Redis worker E2E, and batch-transaction recovery tests remain pending.
- `run_catalogue_import_task` fails closed (`import_worker_db_not_configured`) until live DB execution hooks are attached.
- `PART 13.3` `AdminLayout` is not yet implemented (`/admin/import*` inherits `(protected)/layout.tsx`).
- Optional `openpyxl` adoption awaits explicit dependency approval if rich Excel formatting is required.
