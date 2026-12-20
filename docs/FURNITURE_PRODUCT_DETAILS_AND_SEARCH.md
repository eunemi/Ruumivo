# Ruumivo — Product Details, Search & Advanced Filters (`PART 13.10`)

> **Status:** **`CONDITIONAL PASS` — Search Document Migration, PDP/Variants/Offers/Related/Search/Suggestions/Facets APIs, `/furniture/product/[slug]`, `/furniture/search`, Accessible Combobox/Gallery/Drawer & Offline Security Tests Complete; Live PostgreSQL/RLS/Query-Plan/Storage Verification & `pg_trgm` Decision Pending**

---

## 1. Product Detail & Variant Architecture

- **Route:** `/furniture/product/[slug]` (`dynamic = "force-dynamic"`, `notFound()` on unknown/draft/archived/inactive-ancestor slugs).
- **Variant Selection (`ProductDetailWorkspace`):** Renders only actual active eligible variants (`role="radiogroup"`), syncs selection to `?variant=<id>`, and updates photographs, SKU, dimensions (`cm`), variant-specific specs, observed price summaries, and eligible retailer offers synchronously.
- **Image Gallery (`ProductImageGallery`):** Large primary image, thumbnails, prev/next buttons, mobile touch swipe (`±48px`), zoom toggle, fullscreen accessible dialog (`Escape`, `Tab`/`Shift+Tab` focus trap, focus restoration). Variant views without dedicated variant photography explicitly show a warning notice when falling back to canonical product images.
- **Retailer Comparison:** Scoped strictly per `(variant_id, currency)`. Flags `is_lowest_observed_for_variant_currency` **only** when `>= 2` fresh eligible offers exist for that exact variant and currency, stating the comparison scope explicitly. External checkout disclosure always reminds users purchases occur on external retailer websites.
- **Grouped Specifications:** Reuses `PART 13.7` dynamic attributes grouped into `General`, `Materials & Upholstery`, `Color & Finish`, `Construction & Technical`, `Assembly & Installation`, and `Care Instructions`. Unknown dimensions/weights display `"Not recorded"` (never `0`).

---

## 2. Native PostgreSQL Search Architecture (`20261220000700_furniture_search_and_facets.sql`)

- **No unapproved extensions:** Does **not** enable `pg_trgm` or `pgvector`. Uses built-in PostgreSQL `tsvector` + `GIN` combining `english` (stemmed) and `simple` (preserves Indian/multilingual furniture terms like *sheesham*, *charpai*, *jhoola*) configurations.
- **Maintained Search Document Table (`public.furniture_product_search_documents`):**
  - RLS enabled, `service_role` write-only, zero private/internal fields (`internal_notes`, `source_reference`, `approved_hosts`, `external_product_identifier` excluded).
  - Weights: `A` (product name), `B` (brand name, category + ancestor names, model number, short description), `C` (style names, room labels, filterable public attributes), `D` (description).
  - Synchronized by triggers across `furniture_products`, `furniture_product_styles`, `furniture_product_room_types`, `furniture_product_attribute_values`, `furniture_brands`, `furniture_categories`, `interior_styles`, and `furniture_attribute_definitions`. Draft/archived/hidden-category products are deleted immediately from the search document table.
- **New Composite Indexes:**
  - `idx_prod_search_docs_vector_gin` (`GIN`)
  - `idx_prod_search_docs_name_lower` (`B-Tree`)
  - `idx_furniture_variants_dims_active` (`(product_id, width_mm, depth_mm, height_mm) WHERE is_active = true`)
  - `idx_furniture_offers_variant_curr_avail_price` (`(variant_id, currency, availability_status, current_price) WHERE offer_status = 'active'`)
- **Typo Tolerance Status:** Not enabled because `pg_trgm` is not authorized in this repository. Unicode NFKC normalization and case-insensitive substring/prefix matching are implemented in the service layer.

---

## 3. Variant-Aware & Offer-Aware Filtering + Disjunctive Facets

- **Zero cross-variant false matches:** Color, dimensions (`width_mm`/`depth_mm`/`height_mm`), variant-scoped attributes, and offer constraints must all match on the **same eligible variant**.
- **Zero cross-offer false matches:** Retailer, availability, currency, and numeric price bounds must all match on the **same eligible offer** of that variant.
- **Unknown values excluded:** Unknown dimensions (`NULL`) never match numeric dimension filters; unknown prices (`NULL`) or other currencies never match numeric price filters.
- **Dynamic Inherited Category Attributes:** When a single category is selected, `_effective_filterable_attr_defs()` walks up to depth `3` (child override wins) and exposes only active attributes with `is_filterable = true`.
- **Disjunctive Facet Counts:** `OR` within a facet, `AND` across independent facets; each facet's counts exclude that facet's own selection while counting **distinct canonical products**.
- **Sorting & Pagination:** `relevance` (default when `q` is present), `newest` (default browse), `price_asc`, `price_desc`, `name_asc`, `name_desc`. Default `limit = 24`, max `100`.

---

## 4. Public API Endpoints (`api/app/api/v1/endpoints/public_search.py`)

All endpoints return `Cache-Control: private, no-store` (signed Storage URLs must not enter shared caches) and enforce sliding-window rate limits reusing `AIRateLimitService` (`60/min` on search/facets, `90/min` on suggestions → `429 CATALOGUE_RATE_LIMITED` + `Retry-After`):

- `GET /api/v1/catalogue/products/{slug}`
- `GET /api/v1/catalogue/products/{slug}/variants`
- `GET /api/v1/catalogue/products/{slug}/offers` (`?variant_id&currency`)
- `GET /api/v1/catalogue/products/{slug}/related` (`?currency&limit<=12`)
- `GET /api/v1/catalogue/search`
- `GET /api/v1/catalogue/search/suggestions` (`?q`)
- `GET /api/v1/catalogue/search/facets`
- Next.js suggestion proxy: `GET /api/catalogue/search/suggestions`

---

## 5. Related Products, SEO & Caching

- **`RelatedProductsService`:** Deterministic non-AI scoring (same category `+40`, shared style `+15`, shared room `+12`, compatible price band `0.5×–1.5×` `+10`, shared attribute `+6`), excludes self and ineligible records, labeled `"Related Furniture"` (zero similarity `%` or personalized AI claims).
- **SEO:** `/furniture/product/[slug]` emits unique metadata, canonical URL, `BreadcrumbList` + `Product` JSON-LD containing **only** fresh eligible offers and **zero** fabricated ratings/reviews or signed URLs. `/furniture/search` sets `robots: { index: false, follow: true }` and is disallowed in `robots.ts`. `sitemap.ts` includes eligible published product URLs only.
- **Caching Limitation:** Already-issued signed Storage URLs remain valid until `CATALOGUE_SIGNED_URL_TTL_SECONDS` (`300s`) expires.

---

## 6. Verification & Known Limitations

- Offline backend suite: `api/tests/test_public_search_and_pdp.py`.
- Offline frontend suite: `web/tests/public-search-pdp.test.mjs`.
- SQL verification script (unexecuted in workspace): `supabase/tests/furniture_search_and_pdp_verification.sql`.
- **Not executed / pending:** Live PostgreSQL `EXPLAIN ANALYZE` query plans, live trigger sync, RLS/Data API bypass tests, live Storage tests, `pg_trgm` approval decision, and populated-catalogue browser/accessibility/Lighthouse benchmarks.
- **Known architectural limitation:** `SupabasePublicSearchRepository` currently operates over `SupabasePublicCatalogueRepository._load_snapshot()` so offline unit tests and initial small catalogues work deterministically without external search engines; migrating `search_products()` to query `furniture_product_search_documents` directly via SQL RPC (`websearch_to_tsquery` + `ts_rank_cd`) should be completed when live PostgreSQL is attached and catalogue scale grows.
