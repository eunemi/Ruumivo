# Ruumivo — Brand & Retailer Management (`PART 13.8`)

> **Status:** **`CONDITIONAL PASS` — Forward Migration, Normalized `furniture_retailer_domains`, `RetailerUrlValidator`, Admin Brand/Retailer APIs, Logo Pipeline & Protected `/admin/brands*`/`/admin/retailers*` UI Complete; Live PostgreSQL/Storage/RLS/Concurrency, `PART 13.3` `AdminLayout` & Verification/Domain Approval Permissions Pending**

---

## 1. Domain & Database Architecture

- Maintains strict separation: **`Brand → Product → Variant → Retailer Offer → Retailer`**.
- Reuses `public.furniture_brands` (`name` `2..120`, `slug` `2..80`, `description <= 2000`, `country_code` ISO 3166-1 alpha-2) and `public.furniture_retailers` (extended with `description`, `verification_status` `unverified|pending_review|verified|rejected`, `source_reference`, `verified_at`, and internal logo metadata omitted from public column-level `GRANT SELECT`).
- Adds normalized **`public.furniture_retailer_domains`** (RLS enabled, `service_role`-only, `ON DELETE RESTRICT`, `UNIQUE(retailer_id, hostname)`, `allow_subdomains DEFAULT false`, active requires `verification_status = 'verified'`).

---

## 2. External URL Security (`RetailerUrlValidator`)

Implemented in [retailer_urls.py](../api/app/services/retailer_urls.py):
- Safe IDNA ASCII normalization; rejects wildcards (`*`), broad public suffixes (`com`, `co.in`, `co.uk`, etc.), IPv4/IPv6 literals, `.localhost`/`.local`/`.internal`/`.arpa`/`.home.arpa`, embedded credentials (`@`), explicit ports (`:`), and non-HTTPS schemes.
- **Exact hostname matching by default**; subdomains match only when `allow_subdomains = true`, `is_active = true`, and `verification_status = 'verified'`.
- Zero server-side HTTP fetching or unrestricted redirect endpoints.
- **Known limitation:** Hostname validation cannot guarantee safety of third-party redirects occurring after a user leaves Ruumivo.

---

## 3. Logo Management (`catalogue-media`)

- Reuses private `catalogue-media` bucket and Pillow pipeline (`process_logo_bytes`, max `5 MB`, JPEG/PNG/WebP, SVG rejected, max `1024px`, alpha preserved, EXIF stripped, immutable paths `brands/{brand_id}/{media_id}/{revision_id}.webp` and `retailers/{retailer_id}/{media_id}/{revision_id}.webp`).
- Replacement preserves existing logos on failure and records uncleaned superseded keys in `catalogue_media_orphan_objects`.

---

## 4. Lifecycle, Governance & Affiliate Boundaries

- **Fail-Closed Disabled Operations:**
  - Permanent deletion (`DELETE /api/v1/admin/brands/{id}`, `DELETE /api/v1/admin/retailers/{id}`) → `403`.
  - Domain approval (`PATCH .../domains/{domain_id}` with `action="approve"`) → `403 DOMAIN_APPROVAL_DISABLED` until `catalogue.retailers.approve_domains` exists.
  - Brand/retailer verification approval stays unavailable until dedicated verify permissions exist.
- Deactivating a brand is blocked (`409`) if published products reference it; deactivating a retailer preserves offers/history while excluding active offers from eligibility; restoring never auto-reactivates inactive/expired offers.
- **Affiliate Integration (Deferred):** Zero tracking parameters, affiliate keys, or commission claims exist in schema or code. Future activation requires separate commercial agreements, disclosure policies, and explicit approval.

---

## 5. Endpoints & Frontend

- Brand APIs (`/api/v1/admin/brands*`): `GET/POST ""`, `GET/PATCH/DELETE(403) /{brand_id}`, `POST /archive`, `POST /restore`, `GET /products`, `POST/DELETE /logo`.
- Retailer APIs (`/api/v1/admin/retailers*`): `GET/POST ""`, `GET/PATCH/DELETE(403) /{retailer_id}`, `POST /archive`, `POST /restore`, `GET /offers`, `GET/POST /domains`, `PATCH /domains/{domain_id}`, `POST/DELETE /logo`.
- Protected pages: `/admin/brands`, `/admin/brands/new`, `/admin/brands/[brandId]`, `/admin/retailers`, `/admin/retailers/new`, `/admin/retailers/[retailerId]` + 14 CSRF-guarded Next.js proxy routes.
- Offline tests: `api/tests/test_brands_retailers.py`, `web/tests/brands-retailers.test.mjs`. Live DB/Storage script: `supabase/tests/furniture_brand_retailer_verification.sql` (not executed in workspace).
