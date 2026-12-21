# Ruumivo — Catalogue Security & Privacy Audit (`PART 13.14`)

> **Verdict:** **`CONDITIONAL PASS`** — Zero exploitable critical/high bypasses found in offline static & automated audits, and `npm audit --omit=dev` reported `0` vulnerabilities. Live PostgreSQL RLS, Supabase Storage, direct Data API bypass tests, MFA enforcement, and external AI privacy verification remain pending live infrastructure.

## 1. Administrative RBAC & `SECURITY DEFINER` Audit
Programmatic audit across migrations `20261219000400`–`20261220000900`:
- Every `SECURITY DEFINER` function across all migrations specifies `SET search_path = ''`:
  - `20261220000100_admin_rbac_and_audit.sql`: 8/8 `SECURITY DEFINER` functions have `SET search_path = ''` and explicit `REVOKE ALL ... FROM PUBLIC, anon` (and `authenticated` on all 6 `service_role`-only RPCs). Trigger `prevent_protected_admin_role_mutation` is non-DEFINER with `SET search_path = ''`.
  - `20261220000200`–`20261220000800`: All `SECURITY DEFINER` RPCs set `SET search_path = ''`, revoke `PUBLIC`/`anon`/`authenticated`, and grant `EXECUTE` strictly to `service_role`.
- **`PRODUCT_EDITOR` Draft-Only Isolation:** `admin_can_edit_furniture_product` guards product updates, variants (`20261220000300`), media (`20261220000400`), and product/variant attributes (`20261220000500`). Editors lack `catalogue.offers.manage`, `catalogue.import.execute`, and publish permissions.
- **Fail-Closed Sensitive Operations:**
  - Media rights approval (`catalogue.media.approve_rights`) disabled fail-closed.
  - Retailer domain approval (`catalogue.retailers.approve_domains`) disabled fail-closed (`admin_retailers.py:170`).
  - Bulk import permission (`catalogue.import.execute`, `requires_mfa = true`) unassigned on default roles.

## 2. Media, External Retailer URL & Import Security
- **Retailer URL Validation (`RetailerUrlValidator` in [retailer_urls.py](file:///home/rudra/Music/arya%20yadav%20project/api/app/services/retailer_urls.py)):**
  - Enforces HTTPS only, `12..2048` length, no whitespace/backslashes/control chars, no embedded credentials (`@`), no explicit ports (`:`), no IP literals (`ipaddress.ip_address`), IDNA ASCII normalization, blocked suffixes (`.localhost`, `.local`, `.internal`, `.arpa`, `.test`, `.invalid`), broad public-suffix blocklist, active retailer check, active verified domain check, and dot-bounded subdomain matching (`host.endswith(f".{approved}")`).
  - **Limitation:** Ruumivo validates outbound destination URLs without fetching them and cannot guarantee downstream security or third-party HTTP redirects on external retailer websites.
- **Bulk Import Hardening ([import_parser.py](file:///home/rudra/Music/arya%20yadav%20project/api/app/services/import_parser.py)):**
  - Rejects legacy binary `.xls`, macro-enabled `.xlsm`/`vbaProject.bin`, external workbook references, formula cells (`<f>`), zip bombs (`max_zip_uncompressed_bytes`, ratio check, `_MAX_ZIP_ENTRIES`), formula injection cells, and (fixed in `CAT-AUD-001`) `TargetMode="External"` / `..` rels targets and malformed non-integer `r`/`s` indices.
- **Static Frontend Scan:**
  - Zero `localStorage`, `sessionStorage`, `NEXT_PUBLIC_`, or unsafe HTML injection across `web/src/components/{admin,catalogue,designer/shop}/`, `web/src/lib/{admin,catalogue}/`, `hotspots.ts`, and `web/src/app/api/`. (Only JSON-LD uses `dangerouslySetInnerHTML` in `product/[slug]/page.tsx` with `<` escaped as `\u003c`.)
  - Signed URLs render via native `<img>` (never `/_next/image`) with `Cache-Control: private, no-store` on private endpoints.

## 3. AI Privacy, Cost Controls & Authorization
- Opening an existing design, clicking hotspots, switching recommendation views, refreshing deterministic matches, and estimating furnishing subtotals execute **zero** paid AI vision calls.
- `ai_furniture_recognition_enabled=False` and `ai_furniture_matching_enabled=False` default fail-closed (`503` with `Cache-Control: private, no-store`).
- `POST /api/v1/designs/{design_id}/furniture-summary/estimate` rejects client-submitted price/score fields (`extra="forbid"` → `422`).
- Unauthenticated `next start` smoke checks verified:
  - `GET /projects/<uuid>/rooms/<uuid>/designs/<uuid>` → `307` redirect to `/login`, `cache-control: private, no-store`.
  - `GET /api/designer/designs/<uuid>/furniture-recommendations` → `503`, `cache-control: private, no-store`.
  - `POST /api/designer/designs/<uuid>/furniture-summary/estimate` → `503`, `cache-control: private, no-store`.

## 4. Dependency & Configuration Audit
- `cd web && timeout 10 npm audit --omit=dev --json` → `{'info': 0, 'low': 0, 'moderate': 0, 'high': 0, 'critical': 0, 'total': 0}`.
- Python `api/pyproject.toml`: approved stack only (`fastapi`, `pydantic`, `pydantic-settings`, `uvicorn`, `supabase`, `httpx`, `pyjwt[crypto]`, `python-multipart`, `pillow`, `rq`, `redis`). Zero unapproved ML/vector/Excel SDKs installed.
- Note: Node.js 20 deprecation warnings emitted by `@supabase/supabase-js` during `next build` (plan upgrade to Node.js 22+).
