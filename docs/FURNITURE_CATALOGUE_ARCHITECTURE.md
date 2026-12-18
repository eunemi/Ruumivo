# Ruumivo — Furniture Catalogue Architecture & Database Schema (`PART 13.1`)

> **Status:** **`CONDITIONAL PASS` — SQL Migration, Separate Taxonomy Seed, Verification Script, and Pydantic Contracts Authored & Offline-Tested; Live PostgreSQL/RLS Execution & Admin RBAC Pending**
>
> - Migration: [20261219000400_furniture_catalogue_schema.sql](../supabase/migrations/20261219000400_furniture_catalogue_schema.sql)
> - Proposed Taxonomy Seed (separate, opt-in dev only): [furniture_taxonomy_seed.sql](../supabase/seeds/furniture_taxonomy_seed.sql)
> - Transactional SQL Verification Script: [furniture_catalogue_verification.sql](../supabase/tests/furniture_catalogue_verification.sql)
> - Typed Backend Contracts: [catalogue.py](../api/app/schemas/catalogue.py)
> - Offline Unit & Static SQL Hygiene Tests: [test_catalogue_schemas.py](../api/tests/test_catalogue_schemas.py)

---

## 1. Catalogue Domain Model

Ruumivo discovers **real Indian and international furniture products** without owning inventory, fulfilling orders, or claiming unverified brand/retailer partnerships. The domain strictly separates:

1. **Category (`furniture_categories`)** — hierarchical browsing taxonomy.
2. **Brand (`furniture_brands`)** — manufacturer or marketed brand (optional when unverified; distinct from merchants).
3. **Retailer (`furniture_retailers`)** — external merchant/seller listing a product variant (zero affiliate keys/secrets in public records).
4. **Canonical Product (`furniture_products`)** — design identity independent of how many merchants sell it.
5. **Product Variant (`furniture_product_variants`)** — concrete purchasable configuration (color, finish, material, upholstery, size, configuration).
6. **Product Image (`furniture_product_images`)** — rights- and provenance-gated media metadata (`PART 13.6` owns Storage bucket creation & delivery).
7. **Controlled Attributes** — typed definitions + per-category applicability + product/variant typed values (no unvalidated JSON as sole source of truth).
8. **Style & Room Compatibility** — many-to-many catalogue classifications reusing `public.interior_styles` and canonical `rooms.room_type` identifiers.
9. **Retailer Offer (`furniture_retailer_offers`)** — external merchant listing, `NUMERIC` price, ISO currency, observation timestamps, availability, and lifecycle state.
10. **Publication Lifecycle vs. Availability** — product publication (`draft` / `published` / `archived`), offer lifecycle (`active` / `inactive` / `expired`), and merchant availability (`in_stock` / `out_of_stock` / `preorder` / `unknown`) are independent.

> **Fictional Landing Page Isolation:** Illustrative demo records in `web/src/data/furniture.ts` (`luna-fabric-sofa`, `terra-oak-coffee-table`, `aura-floor-lamp`) are **not** migrated into PostgreSQL or seeded as real catalogue inventory.

---

## 2. Entity Relationship Diagram

```mermaid
erDiagram
  FURNITURE_CATEGORIES ||--o{ FURNITURE_CATEGORIES : "parent_id (RESTRICT)"
  FURNITURE_CATEGORIES ||--o{ FURNITURE_PRODUCTS : "category_id (RESTRICT)"
  FURNITURE_BRANDS ||--o{ FURNITURE_PRODUCTS : "optional brand_id (RESTRICT)"
  FURNITURE_PRODUCTS ||--o{ FURNITURE_PRODUCT_VARIANTS : "1:N variants (RESTRICT)"
  FURNITURE_PRODUCTS ||--o{ FURNITURE_PRODUCT_IMAGES : "product/variant media (CASCADE)"
  FURNITURE_PRODUCT_VARIANTS ||--o{ FURNITURE_PRODUCT_IMAGES : "composite (variant_id, product_id)"
  FURNITURE_PRODUCT_VARIANTS ||--o{ FURNITURE_RETAILER_OFFERS : "1:N merchant offers (RESTRICT)"
  FURNITURE_RETAILERS ||--o{ FURNITURE_RETAILER_OFFERS : "merchant listings (RESTRICT)"
  FURNITURE_CATEGORIES ||--o{ FURNITURE_CATEGORY_ATTRIBUTES : "applicable/required"
  FURNITURE_ATTRIBUTE_DEFINITIONS ||--o{ FURNITURE_CATEGORY_ATTRIBUTES : "reusable attrs"
  FURNITURE_PRODUCTS ||--o{ FURNITURE_PRODUCT_ATTRIBUTE_VALUES : "product-level attrs"
  FURNITURE_ATTRIBUTE_DEFINITIONS ||--o{ FURNITURE_PRODUCT_ATTRIBUTE_VALUES : "typed check"
  FURNITURE_PRODUCT_VARIANTS ||--o{ FURNITURE_VARIANT_ATTRIBUTE_VALUES : "variant-level attrs"
  FURNITURE_ATTRIBUTE_DEFINITIONS ||--o{ FURNITURE_VARIANT_ATTRIBUTE_VALUES : "typed check"
  FURNITURE_PRODUCTS ||--o{ FURNITURE_PRODUCT_STYLES : "style tags"
  INTERIOR_STYLES ||--o{ FURNITURE_PRODUCT_STYLES : "reuses existing styles"
  FURNITURE_PRODUCTS ||--o{ FURNITURE_PRODUCT_ROOM_TYPES : "canonical room_type"
```

---

## 3. Table Definitions & Relationships (`13` Normalized Tables)

| Table | Purpose | Key Integrity Rules & `ON DELETE` |
| --- | --- | --- |
| `public.furniture_categories` | Hierarchical taxonomy (11 top-level slugs proposed in separate seed) | `parent_id` `RESTRICT`, `UNIQUE(slug)`, no self-parent `CHECK`, `pg_advisory_xact_lock` cycle & max-depth (`16`) trigger |
| `public.furniture_brands` | Manufacturers / marketed brands | `UNIQUE(slug)`, `country_code ~ '^[A-Z]{2}$'`, internal provenance (`verification_status`, `source_reference`, `last_verified_at`) excluded from public grants |
| `public.furniture_retailers` | External merchants (no affiliate secrets/credentials) | `UNIQUE(slug)`, `approved_hosts TEXT[]` validated as public lowercase DNS names (excluded from public grants) |
| `public.furniture_products` | Canonical products + stored native `tsvector` (`english`) | `category_id` `RESTRICT`, optional `brand_id` `RESTRICT`, `UNIQUE(slug)`, publication lifecycle timestamp checks, internal `spec_*`/`internal_notes` excluded publicly |
| `public.furniture_product_variants` | Color, finish, size, upholstery, configuration | `product_id` `RESTRICT`, `UNIQUE(sku)`, `UNIQUE(id, product_id)`, partial unique **one active `is_default` per product**, canonical `width_mm`/`depth_mm`/`height_mm` (`1..50000`, `NULL`=unknown) & `weight_grams` (`1..5000000`, `NULL`=unknown) |
| `public.furniture_product_images` | Rights- and provenance-gated media metadata | `product_id` `CASCADE`, composite FK `(variant_id, product_id)` `CASCADE`, max 1 `primary` per product scope & per `(product_id, variant_id)` scope, `is_public_eligible = true` requires `rights_status IN ('licensed','manufacturer_authorized','owned')` |
| `public.furniture_attribute_definitions` | Typed reusable attribute schema (`text`, `integer`, `decimal`, `boolean`, `enum`, `multi_enum`) | `UNIQUE(code)`, `scope IN ('product','variant','both')`, `allowed_options` required iff `enum`/`multi_enum`, safe `validation_rules` JSONB check |
| `public.furniture_category_attributes` | Category-to-attribute applicability & `is_required` flag | `PK(category_id, attribute_id)`, category `CASCADE`, attribute `RESTRICT` |
| `public.furniture_product_attribute_values` | Product-level single-column typed values | `UNIQUE(product_id, attribute_id)`, `num_nonnulls(...) = 1`, trigger checks `is_active`, `scope`, `data_type`, `allowed_options`, duplicate multi-enum, `min`/`max`/`max_length` |
| `public.furniture_variant_attribute_values` | Variant-level single-column typed values | Same guarantees at `variant` scope |
| `public.furniture_product_styles` | M:N association reusing `public.interior_styles` | `PK(product_id, style_id)`, product `CASCADE`, style `RESTRICT`; internal `source_type` hidden publicly |
| `public.furniture_product_room_types` | M:N compatibility reusing `rooms.room_type` enum list (8 values) | `PK(product_id, room_type)`, product `CASCADE`; internal `source_type` hidden publicly |
| `public.furniture_retailer_offers` | External merchant listings, prices, availability & freshness | `variant_id`/`retailer_id` `RESTRICT`, `UNIQUE(retailer_id, external_product_identifier)`, `NUMERIC(14,2)` prices (`>= 0`, `NULL`=unknown), `current_price` requires `price_observed_at`, `reference_price_type` requires `reference_price`, active offer URL host trigger checks retailer `approved_hosts` |

### 3.1 Default Variant Strategy
Products with only one standard configuration still persist **one active default row** in `furniture_product_variants` (`is_default = true`, `is_active = true`) so images, SKUs, dimensions, and retailer offers attach uniformly to variants without branching logic.

### 3.2 Category Hierarchy & Proposed Top-Level Taxonomy
Seeded **separately** in [furniture_taxonomy_seed.sql](../supabase/seeds/furniture_taxonomy_seed.sql) (never auto-run by `supabase/seed.sql` or production migrations):
`sofas-and-seating`, `beds-and-bedroom-furniture`, `tables`, `chairs`, `storage-and-cabinets`, `lighting`, `rugs-and-textiles`, `home-decor`, `office-furniture`, `outdoor-and-balcony-furniture`, `kitchen-and-dining-furniture`.
- **Concurrent Cycle Prevention:** `enforce_furniture_category_no_cycle()` acquires a transaction-scoped `pg_advisory_xact_lock(hashtext('public.furniture_categories.hierarchy'))` before running a recursive ancestor walk (max depth `16`), preventing MVCC write-skew cycles (`A -> B` and `B -> A` in parallel transactions).
- **Safe Deletion:** `ON DELETE RESTRICT` blocks deleting any category with subcategories or products.

### 3.3 Pricing, Currency, Availability & Freshness Semantics
- `INR` is the default display currency in backend contracts; foreign currencies (`USD`, `EUR`, etc.) are **never silently converted**.
- `reference_price` carries explicit `reference_price_type` (`unverified`, `mrp_verified`, `list_price_verified`). Unverified reference prices must **never** be labelled MRP or used for misleading discount claims.
- `tax_included`, `delivery_included`, and `installation_included` default to `NULL` (unknown) — never assumed true/false without source confirmation.
- `evaluate_offer_freshness()` (`api/app/schemas/catalogue.py`) computes `is_price_stale` and `is_availability_stale` against configurable UTC thresholds (`OfferFreshnessPolicy`, default `24h`) so stale observations are never displayed as verified current prices.
- **External Purchase Destination Policy:** Both SQL (`is_safe_https_url` + `enforce_furniture_offer_url_host`) and Python (`validate_retailer_destination_url`) allow only public `https://` DNS hostnames (no `http:`, `javascript:`, `data:`, userinfo `@`, explicit ports, raw IPv4/IPv6 literals, or `.localhost`/`.local`/`.internal`/`.arpa`/`.home.arpa`) matching the owning retailer's `approved_hosts` (exact match or dot-prefixed subdomain) — with **zero** network fetching during validation.

### 3.4 Image Metadata, Rights & Storage Boundary
- `rights_status` tracks `pending_verification`, `licensed`, `manufacturer_authorized`, `owned`, `restricted`, or `rejected`.
- Only `licensed`, `manufacturer_authorized`, or `owned` images may set `is_public_eligible = true`.
- **Zero Storage buckets created in `PART 13.1`.** Public/curated catalogue media upload, sanitization, and delivery belong to `PART 13.6`, kept strictly separate from private user buckets (`avatars`, `room-originals`, `generated-designs`).

---

## 4. Indexing Strategy & Search Evaluation

| Index | Target Query Pattern | Trade-off |
| --- | --- | --- |
| `idx_furniture_categories_parent_sort`, `idx_furniture_categories_active_sort` | Hierarchy navigation & active nav ordering | Tiny table; negligible write cost |
| `idx_furniture_brands_active_name`, `idx_furniture_retailers_active_name` | Active dropdown/facet listing | Partial index keeps size minimal |
| `idx_furniture_products_pub_category_created`, `idx_furniture_products_pub_brand_created` | Public browse by category/brand sorted newest | Partial (`published`) avoids indexing drafts/archives |
| `idx_furniture_products_status_updated` | Future admin list filtering by lifecycle | Covers editorial workflows |
| `idx_furniture_products_search_vector` (`GIN`) | Native PostgreSQL FTS across `name` (A), `short_description` (B), `manufacturer_model_number` (C), `description` (D) | Higher write cost per product update, zero external extension dependency |
| `idx_furniture_variants_product_active`, `idx_furniture_variants_color_name_active` | Active variant lists & case-insensitive color filter | Partial (`is_active = true`) |
| `idx_furniture_images_product_sort` | Rights-eligible ordered gallery fetch | Partial (`is_public_eligible = true`) |
| `idx_furniture_prod_attr_lookup_*`, `idx_furniture_var_attr_lookup_*` | Filter facets on `text`, `enum`, `multi_enum` (`GIN`) | Scoped to non-null columns |
| `idx_furniture_product_styles_style_id`, `idx_furniture_product_room_types_lookup` | Style & room-type catalogue filters | Covering reverse lookup PKs |
| `idx_furniture_offers_variant_active_price`, `idx_furniture_offers_retailer_status`, `idx_furniture_offers_active_freshness` | Lowest active price per `(variant, currency)`, merchant status, stale offer sweep | Partial (`active`) keeps sweep compact |

- **Trigram (`pg_trgm`) & Vector (`pgvector`) Evaluation *(Deferred — Not Enabled)*:** Native PostgreSQL `tsvector` FTS covers exact/stemmed keyword search without installing extensions. Fuzzy typo-tolerance (`pg_trgm`) or embedding similarity (`pgvector`) require explicit approval and live workload benchmarking before enabling.

---

## 5. Row Level Security, Data API Surface & Admin Boundary

- **RLS Enabled on All `13` Tables:** Default `PUBLIC`/`anon`/`authenticated` grants are revoked; **zero** `INSERT`, `UPDATE`, `DELETE`, or `TRUNCATE` privileges or policies exist for `anon`/`authenticated`.
- **Row Visibility:** Public reads require active categories, `publication_status = 'published'` products, `is_active = true` variants/brands/retailers/attributes, `is_public_eligible = true` images, active `interior_styles`, and `offer_status = 'active'` offers.
- **Column Protection (RLS ≠ Column Security):** Because RLS only filters rows, internal/provenance columns (`verification_status`, `source_reference`, `last_verified_at`, `approved_hosts`, `spec_source_reference`, `spec_verification_status`, `internal_notes`, `rights_status`, `is_public_eligible`, `validation_rules`, `source_type`, `external_product_identifier`, `price_source_reference`, `availability_source_reference`) are **omitted from column-level `GRANT SELECT`**.
- **Public `SECURITY INVOKER` Views:** Six clean views (`public_catalogue_brands`, `public_catalogue_retailers`, `public_catalogue_products`, `public_catalogue_variants`, `public_catalogue_images`, `public_catalogue_offers`) expose only safe public columns with `WITH (security_invoker = true)` so RLS always runs as the caller. `public_catalogue_images` intentionally omits `is_public_eligible` from its `WHERE` clause (relying on table RLS) so `security_invoker` queries never fail with `insufficient_privilege` on the ungranted column.
- **Admin Authorization Boundary (`PART 13.2` Pending):** `api/app/dependencies/admin.py` (`require_ai_admin`) fails closed (`403 ADMIN_AUTHORIZATION_NOT_CONFIGURED`). No temporary email/metadata-based admin bypass is introduced. Full admin RBAC belongs to `PART 13.2`; product CRUD APIs belong to `PART 13.5`.

---

## 6. Future AI Furniture Matching Compatibility (`PART 13.12`)

Authoritative catalogue records provide clean structured inputs for future matching without modifying core tables:
- Category, product descriptions (`search_vector`), variant dimensions (`mm`), weight (`grams`), `color_name`/`color_hex`, typed material/suitability attributes, rights-eligible image metadata, `furniture_product_styles`, `furniture_product_room_types`, and active `furniture_retailer_offers`.
- Future visual embeddings, object detection, and match confidence scores belong in **separate** `PART 13.12` tables — never overwriting authoritative specifications or fabricating similarity scores.

---

## 7. Data Provenance & Commercial Accuracy Policy

Future imports and editorial entries must track: `spec_source_reference` + `spec_verification_status` + `last_verified_at` (products), `manufacturer_model_number` / `manufacturer_variant_identifier` (brands/variants), `external_product_identifier` + `price_source_reference` + `availability_source_reference` + `*_observed_at` (offers), and `rights_status` + `source_reference` (images). Presence in PostgreSQL does **not** imply verification.

---

## 8. Migration Execution, Rollback & Verification Status

### 8.1 Dependencies & Execution Commands *(Authorized Local/Dev Only)*
- **Prerequisites:** Prior migrations `20261210000100` (`public.set_updated_at()`, `public.interior_styles`, `public.rooms`) through `20261219000300` (specifically `public.jsonb_has_disallowed_persistence_content` from `20261218000100`).
- **Apply Migration + Optional Dev Taxonomy Seed:**
  ```bash
  supabase db reset   # Local dev only; applies supabase/migrations/*.sql
  psql "$SUPABASE_DB_URL" -v ON_ERROR_STOP=1 -f supabase/seeds/furniture_taxonomy_seed.sql
  psql "$SUPABASE_DB_URL" -v ON_ERROR_STOP=1 -f supabase/tests/furniture_catalogue_verification.sql
  ```
- **Rollback / Remediation:** Forward-only migrations. Never drop committed catalogue tables in production; issue compensating forward migrations (e.g., deactivate rows, `ALTER TABLE ... DROP CONSTRAINT`, or add columns) after taking a `pg_dump` snapshot.

### 8.2 Actual Verification Results (`2026-12-19`)
- **Offline Pydantic & Static SQL Hygiene (`api/tests/test_catalogue_schemas.py`):** Verified via `python -m unittest tests/test_catalogue_schemas.py -v` (see completion report for exact pass count).
- **Live PostgreSQL / Supabase Migration & RLS Execution:** **NOT EXECUTED** — `/var/run/postgresql:5432 - no response`, `postgres`/`initdb`/`supabase` CLI absent, and no authorized database credentials exist in this workspace.
- **Known Limitations:**
  - Live concurrent advisory-lock cycle testing, RLS row-filtering execution, Data API column-privilege rejection tests, and `supabase gen types typescript` remain pending live PostgreSQL.
  - Note: `furniture_products_select_published` checks `is_active = true` on the product's direct `category_id`, not recursively across ancestor categories (recursively checking ancestors on every SELECT adds join overhead; operators deactivating a parent category should deactivate descendants or enforce cascading deactivation in `PART 13.5` admin services).
  - Catalogue image binary storage & delivery (`PART 13.6`), admin RBAC (`PART 13.2`), product CRUD APIs (`PART 13.5`), scraping/sync, and AI matching (`PART 13.12`) are intentionally out of scope.
