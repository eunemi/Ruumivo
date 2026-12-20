# Ruumivo — Furniture Product CRUD & Management (`PART 13.5`)

> **Status:** **`CONDITIONAL PASS` — Forward Migration, FastAPI Product & Variant APIs, Publication Readiness Policy (`pub-policy-v1.0.0`), Protected `/admin/products*` UI & Offline Tests Complete; Live PostgreSQL/RLS/Concurrency, `PART 13.3` `AdminLayout`, `PART 13.6` Media Upload & `PART 13.7` Attribute UI Pending**

---

## 1. Prerequisite Verification Status (`PART 13.1`–`PART 13.4`)

- **`PART 13.1` (Furniture Catalogue Schema):** Authored offline ([FURNITURE_CATALOGUE_ARCHITECTURE.md](./FURNITURE_CATALOGUE_ARCHITECTURE.md)); live PostgreSQL execution pending. Reuses `furniture_products`, `furniture_product_variants`, `furniture_categories`, `furniture_brands`, `furniture_product_images`, `furniture_product_styles`, `furniture_product_room_types`, `furniture_retailer_offers`, and attribute tables. Existing DB constraints take precedence (`name` `2..180`, `slug` `2..120`, `short_description <= 320`, `description <= 5000`, `manufacturer_model_number` `1..120`, variant `sku` `2..100`, `variant_name` `1..180`, `color_hex` `#RRGGBB`, dimensions `1..50000` mm, weight `1..5000000` g).
- **`PART 13.2` (Admin RBAC):** Authored offline ([ADMIN_AUTHENTICATION_AND_RBAC.md](./ADMIN_AUTHENTICATION_AND_RBAC.md)); live DB/MFA pending. Reuses exact permissions `catalogue.read`, `catalogue.products.create`, `catalogue.products.update_draft`, `catalogue.products.update_published`, `catalogue.products.publish`, `catalogue.products.archive`, and `catalogue.variants.manage`.
- **`PART 13.3` (`AdminLayout` & `ADMIN_DASHBOARD_AND_LAYOUT.md`):** **Not implemented in repository.** `/admin/products*` pages inherit `(protected)/layout.tsx` (`AppShell`).
- **`PART 13.4` (Furniture Categories):** Implemented offline in the working tree ([FURNITURE_CATEGORY_MANAGEMENT.md](./FURNITURE_CATEGORY_MANAGEMENT.md)); live PostgreSQL execution pending.

---

## 2. Database Migration & Audited RPCs

Migration: [20261220000300_furniture_product_management.sql](../supabase/migrations/20261220000300_furniture_product_management.sql) (forward-only, non-destructive). Transactional verification script: [furniture_product_management_verification.sql](../supabase/tests/furniture_product_management_verification.sql) (`ROLLBACK;`).

- Adds partial case-insensitive index `idx_furniture_products_model_number` on `public.furniture_products (lower(manufacturer_model_number)) WHERE manufacturer_model_number IS NOT NULL`.
- All 8 `SECURITY DEFINER` RPCs declare `SET search_path = ''`, revoke execution from `PUBLIC`, `anon`, and `authenticated`, and grant `EXECUTE` solely to `service_role`:
  1. `admin_check_product_readiness(p_product_id)` — deterministic policy `pub-policy-v1.0.0`.
  2. `admin_create_furniture_product(...)` — always inserts `publication_status = 'draft'`; requires `catalogue.products.create`.
  3. `admin_update_furniture_product(...)` — checks `update_draft` vs `update_published`, `expected_updated_at` OCC, locks slug on published products, and rolls back edits that invalidate published readiness.
  4. `admin_create_furniture_variant(...)` — calls `admin_can_edit_furniture_product(actor, product_id, 'catalogue.variants.manage')` so `PRODUCT_EDITOR` cannot modify variants of published products; clears prior `is_default` atomically when creating an active default variant.
  5. `admin_update_furniture_variant(...)` — checks OCC, RBAC, and prevents deactivating the final active variant on a published product.
  6. `admin_delete_furniture_variant(...)` — checks RBAC, blocks deletion if referenced by `furniture_product_images` or `furniture_retailer_offers` (`has_dependencies`), and prevents deleting the final active variant of a published product.
  7. `admin_replace_product_classifications(...)` — checks `update_draft` vs `update_published`, atomically replaces `furniture_product_styles` and `furniture_product_room_types` with `source_type = 'manual_curated'`.
  8. `admin_transition_furniture_product_status(...)` — enforces `publish`/`unpublish` (`catalogue.products.publish`), `archive`/`restore` (`catalogue.products.archive`), forbids `archived -> published` (must restore to `draft` first), and revalidates readiness atomically inside the `FOR UPDATE` lock on `publish`.
- Every mutating RPC records a sanitized event in `public.admin_audit_logs` via `record_admin_audit_log(...)`.

---

## 3. Publication Readiness Policy (`pub-policy-v1.0.0`)

Implemented identically in SQL (`admin_check_product_readiness`) and Python (`ProductPublicationValidator.evaluate` in [products.py](../api/app/services/products.py)):

- **Blocking issues (must all be empty to publish):**
  - `invalid_identity` / `invalid_name`: valid product name (`>= 2`) and slug (`>= 2`).
  - `category_inactive`: assigned category (or any ancestor) is inactive via `is_furniture_category_effectively_active`.
  - `brand_inactive`: non-null assigned brand is inactive or missing.
  - `missing_short_description`: blank `short_description`.
  - `missing_description`: blank `description`.
  - `missing_active_variant`: fewer than `1` active variant.
  - `missing_required_attributes`: one or more active required category attributes not satisfied on either the product or an active variant.
  - `missing_primary_verified_image`: fewer than `1` `primary` image with `is_public_eligible = true` and `rights_status IN ('licensed', 'manufacturer_authorized', 'owned')`.
- **Non-blocking warnings:**
  - `no_active_offers`: no active retailer offers exist; product must not be presented as purchasable.

Because `PART 13.6` (Product Images & Media Management) is not yet implemented, publishing a new product is intentionally blocked by `missing_primary_verified_image` rather than weakening publication rules.

---

## 4. Administrative API Endpoints & Permissions

All endpoints under `/api/v1/admin/products` ([admin_products.py](../api/app/api/v1/endpoints/admin_products.py)) return `Cache-Control: private, no-store` and `Pragma: no-cache`. Static route `/options` is declared before `/{product_id}`.

| Method & Path | Permission | Notes |
| --- | --- | --- |
| `GET /api/v1/admin/products` | `catalogue.read` | Paginated (`page=1`, `limit=20`, max `100`), search (name/slug/model/SKU, zero duplicate rows), filters (`publication_status`, `category_id`, `brand_id`, `style_id`, `room_type`, `has_active_variant`), sort + stats |
| `GET /api/v1/admin/products/options` | `catalogue.read` | Active brands/styles, categories, and room types |
| `POST /api/v1/admin/products` | `catalogue.products.create` | Creates draft (`201`); auto-derives ASCII kebab-case slug if omitted |
| `GET /api/v1/admin/products/{product_id}` | `catalogue.read` | Full detail incl. variants, media/attribute/offer counts & readiness |
| `PATCH /api/v1/admin/products/{product_id}` | `update_draft` or `update_published` *(in RPC)* | Partial PATCH (`model_fields_set`), OCC, published slug lock (`409`), published integrity check (`409`) |
| `PUT /api/v1/admin/products/{product_id}/classifications` | `update_draft` or `update_published` *(in RPC)* | Deduplicated atomic style & room-type replacement |
| `GET /api/v1/admin/products/{product_id}/publication-readiness` | `catalogue.read` | Evaluates `pub-policy-v1.0.0` |
| `POST /api/v1/admin/products/{product_id}/publish` | `catalogue.products.publish` | Revalidates readiness atomically; rejects `archived -> published` (`409`) |
| `POST /api/v1/admin/products/{product_id}/unpublish` | `catalogue.products.publish` | Transitions `published -> draft` |
| `POST /api/v1/admin/products/{product_id}/archive` | `catalogue.products.archive` | Transitions to `archived` |
| `POST /api/v1/admin/products/{product_id}/restore` | `catalogue.products.archive` | Restores `archived -> draft` only |
| `DELETE /api/v1/admin/products/{product_id}` | `catalogue.read` *(always `403`)* | Disabled fail-closed (`PRODUCT_DELETE_DISABLED`) |
| `GET /api/v1/admin/products/{product_id}/variants` | `catalogue.read` | Lists variants sorted default-first |
| `POST /api/v1/admin/products/{product_id}/variants` | `catalogue.variants.manage` + product-status edit | Normalizes SKU (uppercase), rejects `0`/negative dims (`422`), `NULL` = unknown |
| `GET /api/v1/admin/products/{product_id}/variants/{variant_id}` | `catalogue.read` | Returns `404` on product/variant mismatch |
| `PATCH /api/v1/admin/products/{product_id}/variants/{variant_id}` | `catalogue.variants.manage` + product-status edit | OCC, duplicate SKU (`409`), final active variant guard (`409`) |
| `DELETE /api/v1/admin/products/{product_id}/variants/{variant_id}` | `catalogue.variants.manage` + product-status edit | Blocks deps & final active variant on published product (`409`) |

`SupabaseProductRepository._load_snapshot()` uses batched table selects (zero N+1 loops).

---

## 5. Administrative Frontend (`/admin/products*`)

- Protected App Router pages (each checks `getServerAdminAccess()` server-side and validates UUID path params with `notFound()`):
  - `/admin/products` — [page.tsx](../web/src/app/(protected)/admin/products/page.tsx) → `ProductListWorkspace` (heading `Furniture Products`)
  - `/admin/products/new` — [new/page.tsx](../web/src/app/(protected)/admin/products/new/page.tsx) → `ProductEditorForm` (`mode="create"`, checks `catalogue.products.create`)
  - `/admin/products/[productId]` — [page.tsx](../web/src/app/(protected)/admin/products/[productId]/page.tsx) → `ProductDetailView`
  - `/admin/products/[productId]/edit` — [edit/page.tsx](../web/src/app/(protected)/admin/products/[productId]/edit/page.tsx) → `ProductEditorForm` (`mode="edit"`)
- 11 CSRF-guarded Next.js proxy routes under `web/src/app/api/admin/products/**` covered by `PROTECTED_API_ROUTES` (`"/api/admin"`).
- Components under `web/src/components/admin/products/` display honest placeholders noting that media uploads belong to `PART 13.6` and full flexible attribute editing belongs to `PART 13.7`.
- `web/src/config/routes.ts` allowlists `/admin/products`, `/admin/products/new`, and `ADMIN_PRODUCT_PATH_PATTERN`.

---

## 6. Verification & Known Limitations

- **Offline Backend ([test_admin_products.py](../api/tests/test_admin_products.py)):** Covers slug/SKU normalization, static `/options` ordering, draft creation, duplicate slug/SKU (`409`), `0` dimension rejection (`422`), mismatched product/variant (`404`), deduplicated classifications, multi-filter search with zero duplicates, readiness policy blocking missing verified primary image (`409`), `PRODUCT_EDITOR` draft-only isolation across product/classifications/variants, published slug lock (`409`), final active variant deactivation/deletion guards (`409`), OCC (`409`), `archived -> published` rejection (`409`), `archived -> draft` restore, variant dependency guard (`409`), disabled product `DELETE` (`403 PRODUCT_DELETE_DISABLED`), audit actions, and SQL migration hygiene.
- **Offline Frontend ([products.test.mjs](../web/tests/products.test.mjs)):** Covers `normalizeProductSlug`, `normalizeSku`, `validateProductForm`, `validateVariantForm`, `getPublicationStatusMeta`, and route/API protection checks.
- **Not Executed:** Live PostgreSQL/Supabase migration, RLS, and concurrency verification ([furniture_product_management_verification.sql](../supabase/tests/furniture_product_management_verification.sql)), authenticated browser screenshots, and axe accessibility audit (no running PostgreSQL/Supabase CLI in workspace).
- **Known Limitations:** `PART 13.3` `AdminLayout`, `PART 13.6` product media upload, `PART 13.7` flexible attribute management UI, and brand management UI are not yet implemented. Permanent product deletion remains disabled fail-closed pending an approved retention/cleanup policy.
