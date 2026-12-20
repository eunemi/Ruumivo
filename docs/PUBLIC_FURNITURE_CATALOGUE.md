# Ruumivo — Public Furniture Catalogue (`PART 13.9`)

> **Status:** **`CONDITIONAL PASS` — Read-Only Public FastAPI APIs, Anonymous `/furniture*` App Router Pages, Product Preview Modal, Budget/Room/Style/Category/Brand Discovery & SEO Infrastructure Complete; Live PostgreSQL/Storage/RLS/Browser Verification & `PART 13.10` Full Product Detail/Search Pending**

---

## 1. Public Route Architecture

All routes are anonymously accessible (zero login redirect required) and export `dynamic = "force-dynamic"` so short-lived signed Storage URLs are never cached into static/ISR build artifacts:

- `/furniture` — Editorial catalogue homepage (`Furniture That Feels Like Home`), category navigation, rule-based collections, room discovery, style discovery, INR budget brackets, filtered directory grid, brand discovery, AI Room Designer CTA.
- `/furniture/category/[slug]` — Category landing view with ancestor breadcrumbs, child category pills, and scoped product grid (`notFound()` for inactive/unknown slugs).
- `/furniture/style/[slug]` — Interior style collection scoped to active `interior_styles` (`notFound()` for inactive/unknown slugs).
- `/furniture/brand/[slug]` — Brand listing page with approved logo and non-partnership disclosure (`notFound()` for inactive/unknown slugs).
- `GET /api/catalogue/products/[slug]/summary` — Public read-only Next.js proxy backing the accessible `<ProductPreviewDialog />` modal (full `/furniture/product/[slug]` detail page belongs to `PART 13.10`).

---

## 2. Read-Only Public FastAPI APIs (`api/app/api/v1/endpoints/public_catalogue.py`)

| Endpoint | Cache-Control | Purpose |
| --- | --- | --- |
| `GET /api/v1/catalogue/categories` | `private, no-store` | Effectively active category tree (depth ≤ 3) with eligible counts & rights-approved signed images. |
| `GET /api/v1/catalogue/categories/{slug}` | `private, no-store` | Category detail, breadcrumbs, and active children (`404` if inactive/ancestor inactive). |
| `GET /api/v1/catalogue/products` | `private, no-store` | Filtered/sorted/paginated public product cards (`category`, `brand`, `style`, `room_type`, `currency`, `budget_range`, `min_price`, `max_price`, `max_price_exclusive`, `sort_by`, `page`, `limit` default `24` / max `100`). |
| `GET /api/v1/catalogue/products/{slug}/summary` | `private, no-store` | Lightweight preview payload (gallery, active variants, specs, per-currency price summaries, verified-domain offers, external checkout disclosure). |
| `GET /api/v1/catalogue/brands` | `private, no-store` | Active brands with rights-approved logos and eligible product counts (no partnership claims). |
| `GET /api/v1/catalogue/styles` | `public, max-age=60, s-maxage=120` | Active `interior_styles` and eligible product counts (contains **zero** signed URLs). |
| `GET /api/v1/catalogue/collections` | `private, no-store` | Rule-based collections using real records only (`recently-added`, `living-room-essentials`, `small-space-furniture`, `minimalist-furniture`, `bedroom-essentials`, `budget-friendly-furniture`). |

---

## 3. Eligibility, Pricing, Media & Outbound Link Security

- **Publication & Visibility:** Requires `publication_status = 'published'`, effectively active category ancestor chain, active variants, and active brands (inactive brands are omitted as `null` on products).
- **Zero-Leak Response Models (`api/app/schemas/public_catalogue.py`):** Strict `extra="forbid"` Pydantic v2 models exclude `storage_path`, `rights_status`, `source_reference`, `verification_status`, `approved_hosts`, `external_product_identifier`, `internal_notes`, `uploaded_by`, and audit/AI financial fields.
- **Image Delivery (`CatalogueSignedImage`):** Signs only `is_public_eligible = true`, `media_status = 'ready'`, `rights_status IN ('licensed', 'manufacturer_authorized', 'owned')` images in `catalogue-media`. Rendered via native `<img>` (`loading="lazy"`, `decoding="async"`, `referrerPolicy="no-referrer"`) so private signed URLs never enter Next.js's shared `/_next/image` optimization cache.
- **Pricing & Discounts:** Reuses `ProductPriceSummaryService.summarize()` and `compute_verified_discount()`. Never mixes currencies, never converts unknown prices to `0`, labels stale observations honestly with last-checked dates, and discloses external retailer checkout.
- **Budget Brackets (INR):** Non-overlapping half-open `[min_price, max_price_exclusive)` brackets (`under-5000`, `5000-15000`, `15000-30000`, `30000-50000`, `50000-plus`). Unknown or non-INR prices are excluded from numeric INR filters.
- **Retailer Link Revalidation:** Every outbound offer URL is revalidated against active retailers AND active verified `furniture_retailer_domains` via `RetailerUrlValidator.validate_url()` (fail-closed if no verified domain exists), plus client-side `isSafeHttpsExternalUrl()` and `target="_blank" rel="noopener noreferrer nofollow ugc"`.

---

## 4. Collections Criteria (No Fabricated Popularity Labels)

- `recently-added`: Published products sorted by `published_at DESC, created_at DESC, id DESC`.
- `living-room-essentials`: Tagged `room_type = living_room`.
- `small-space-furniture`: Active variant with `width_mm <= 1600` and `depth_mm <= 1600`.
- `minimalist-furniture`: Associated with active style slug `minimalist`.
- `bedroom-essentials`: Tagged `room_type = bedroom`.
- `budget-friendly-furniture`: Active verified-domain INR offer with `current_price < 15000`.
- Zero `Bestseller`, `Trending`, `Most Popular`, `Top Rated`, review, or sales-volume labels.

---

## 5. SEO, Caching & Invalidation

- Route-specific `generateMetadata` / `metadata` with clean base-path canonical URLs (filtered/paginated URLs canonicalize to the base path).
- `web/src/app/robots.ts` gates indexing behind `NODE_ENV === "production" && ALLOW_INDEXING === "true"` and disallows `/admin`, `/api`, `/auth`, `/dashboard`, `/designer`, `/projects`, `/settings`, and auth pages.
- `web/src/app/sitemap.ts` (`force-dynamic`) emits `/`, `/furniture`, and active category/style/brand routes only (never drafts, admin routes, or signed URLs).
- **Caching & Invalidation:** Signed-URL responses use `private, no-store` and pages use `force-dynamic` so publication changes, category deactivation, brand archival, retailer deactivation, domain revocation, media rights revocation, and price updates take effect immediately on next request without stale shared cache exposure. `/api/v1/catalogue/styles` (unsigned metadata) uses `public, max-age=60, s-maxage=120`.
- **Unavoidable Signed-URL Limitation:** Already-issued signed Storage URLs remain valid until `CATALOGUE_SIGNED_URL_TTL_SECONDS` (`300s`) expires.

---

## 6. Verification & Known Limitations

- Offline backend test suite: `api/tests/test_public_catalogue.py`.
- Offline frontend test suite: `web/tests/public-catalogue.test.mjs`.
- **Not executed / pending:** Live PostgreSQL/Supabase migration & RLS bypass testing, live `catalogue-media` Storage access testing, live `RUUMIVO_API_BASE_URL` E2E walkthrough with real approved furniture photographs, automated accessibility/Lighthouse audit against populated catalogue pages, and `PART 13.10` (full product detail pages, advanced search & faceted filtering).
