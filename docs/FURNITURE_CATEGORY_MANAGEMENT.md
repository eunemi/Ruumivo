# Ruumivo — Furniture Category & Subcategory Management (`PART 13.4`)

> **Status:** **`CONDITIONAL PASS` — Forward Migration, Reviewable 2-Level Taxonomy Proposal, FastAPI Category APIs, Protected `/admin/categories` UI & Offline Tests Complete; Live PostgreSQL/RLS/Concurrency & `PART 13.3` `AdminLayout` Pending**

---

## 1. Prerequisite Verification Status (`PART 13.1`–`PART 13.3`)

- **`PART 13.1` (Furniture Catalogue Schema):** Implemented offline ([FURNITURE_CATALOGUE_ARCHITECTURE.md](./FURNITURE_CATALOGUE_ARCHITECTURE.md)); live PostgreSQL execution pending. Existing `public.furniture_categories` constraints take precedence (`name` `2..100`, `slug` `2..80`, `description <= 1000`, `sort_order >= 0`).
- **`PART 13.2` (Admin RBAC):** Implemented offline ([ADMIN_AUTHENTICATION_AND_RBAC.md](./ADMIN_AUTHENTICATION_AND_RBAC.md)); live DB/MFA pending. Reuses `catalogue.read`, `catalogue.categories.create`, `catalogue.categories.update`, and `catalogue.categories.archive`.
- **`PART 13.3` (`AdminLayout` & `ADMIN_DASHBOARD_AND_LAYOUT.md`):** **Not implemented in repository.** `/admin/categories` currently inherits `(protected)/layout.tsx` (`AppShell`).

---

## 2. Category Hierarchy Architecture & Constraints

- **Single Table (`public.furniture_categories`):** Root categories (`parent_id IS NULL`) and nested subcategories live in one table (no competing `subcategories` table).
- **Maximum Depth = `3`:** Tightened in [20261220000200_furniture_category_management.sql](../supabase/migrations/20261220000200_furniture_category_management.sql) (`root = 1`, `child = 2`, `grandchild = 3`).
- **Complete Subtree & Cycle Safety:** `enforce_furniture_category_no_cycle()` serializes mutations under `pg_advisory_xact_lock(hashtext('public.furniture_categories.hierarchy'))`, blocks self-parents and ancestor cycles, and validates `ancestor_depth + 1 + descendant_height <= 3` whenever moving a category.
- **Reviewable Taxonomy Proposal:** [furniture_category_hierarchy_proposal.sql](../supabase/seeds/furniture_category_hierarchy_proposal.sql) proposes all 11 roots + requested subcategories (never auto-run in production). Overlap rules keep `dining-tables` under `tables`, ergonomic `office-chairs` under `office-furniture`, weather-rated `balcony-chairs` under `outdoor-and-balcony-furniture`, and dining sets/storage under `kitchen-and-dining-furniture`.

---

## 3. Slug, Ordering, Archive/Restore & Deletion Semantics

- **Slug Policy:** Deterministic ASCII kebab-case (`normalize_category_slug`). Non-Latin inputs without ASCII letters fail explicitly instead of silently generating empty slugs. Renaming a category **never** auto-changes its existing slug; explicit edits check uniqueness (`409 CATEGORY_SLUG_EXISTS`).
- **Atomic Sibling Ordering:** `POST /api/v1/admin/categories/reorder` calls `admin_reorder_furniture_categories()`, validating the **exact** sibling ID set (no duplicates, missing, or cross-parent IDs) under advisory lock and assigning `sort_order = 0, 10, 20, ...`.
- **Optimistic Concurrency:** `PATCH` and archive/restore accept `expected_updated_at`; stale timestamps return `409 CATEGORY_CONFLICT` without overwriting concurrent edits.
- **Archive & Restore + Effective Visibility:** Uses `is_active`. Archiving does **not** overwrite descendants' stored `is_active` flags or delete products. `public.is_furniture_category_effectively_active(UUID)` hides descendants and linked products across all public catalogue RLS `SELECT` policies while an ancestor is inactive. Restoring a parent never auto-reactivates independently inactive descendants.
- **Permanent Deletion:** `DELETE /api/v1/admin/categories/{category_id}` stays **disabled fail-closed (`403 CATEGORY_DELETE_DISABLED`)** until a separate `catalogue.categories.delete` permission and safe media-cleanup policy are approved. Foreign keys enforce `ON DELETE RESTRICT` against child categories and products.

---

## 4. Administrative API Endpoints & Permissions

All endpoints under `/api/v1/admin/categories` enforce `Cache-Control: private, no-store`, static routes `/tree` and `/reorder` declared before `/{category_id}`:

| Method & Path | Permission | Behavior |
| --- | --- | --- |
| `GET /api/v1/admin/categories` | `catalogue.read` | Paginated (`page=1`, `limit=20`, max `100`), search, status/parent/root filters, deterministic sort + actual DB stats |
| `GET /api/v1/admin/categories/tree` | `catalogue.read` | Full depth `<= 3` tree preserving ancestor context on matching search/filter |
| `POST /api/v1/admin/categories` | `catalogue.categories.create` | Creates category via audited RPC |
| `POST /api/v1/admin/categories/reorder` | `catalogue.categories.update` | Atomic sibling reorder via audited RPC |
| `GET /api/v1/admin/categories/{category_id}` | `catalogue.read` | Returns direct & recursive subtree product counts (zero double counting) |
| `PATCH /api/v1/admin/categories/{category_id}` | `catalogue.categories.update` *(+ `.archive` if setting `is_active=false`)* | Partial PATCH distinguishing omitted vs explicit `null`; slug/move audited |
| `POST /api/v1/admin/categories/{category_id}/archive` | `catalogue.categories.archive` | Archives & returns `affected_descendants` / `affected_products` |
| `POST /api/v1/admin/categories/{category_id}/restore` | `catalogue.categories.update` | Restores category only |
| `DELETE /api/v1/admin/categories/{category_id}` | `catalogue.read` *(always `403`)* | Disabled fail-closed |

All mutating RPCs write sanitized entries atomically to `public.admin_audit_logs`.

---

## 5. Administrative Frontend (`/admin/categories`)

- Route: [page.tsx](../web/src/app/(protected)/admin/categories/page.tsx) (independently checks `catalogue.read` server-side via `getServerAdminAccess()`).
- CSRF-guarded proxy routes under `web/src/app/api/admin/categories/**` (protected by `PROTECTED_API_ROUTES` including `"/api/admin"`).
- Components: `CategoryManagementWorkspace` (heading `Categories`, stats cards, search/filter, semantic nested `<ul>` tree w/ disclosure buttons, list view, keyboard-accessible ↑/↓ ordering, permission-aware actions), `CategoryFormDialog` (live ASCII slug preview only on create, valid parent filter excluding self/descendants/depth-overflow, unsaved-changes guard, input preserved on error), and `CategoryConfirmDialog` (actual direct/nested counts).
- Images: displays placeholders only; category image upload/replacement belongs to `PART 13.6` (zero public buckets created).

---

## 6. Verification & Known Limitations

- **Offline Backend (`api/tests/test_admin_categories.py`):** Tests slug rules, non-Latin rejection, static route ordering, depth `<= 3`, subtree move overflow, circular move, duplicate slug `409`, rename slug preservation, stale OCC `409`, atomic reorder, ancestor-preserving search, archive/restore effective visibility, disabled `DELETE`, RBAC denials, audit actions, and SQL hygiene.
- **Offline Frontend (`web/tests/categories.test.mjs`):** Tests slug preview, form bounds, parent exclusion, non-color status badges, and `/api/admin` route protection.
- **Not Executed:** Live PostgreSQL migration/RLS/advisory-lock concurrency tests (`supabase/tests/furniture_category_management_verification.sql`), authenticated `320px–1440px` browser screenshots, and axe accessibility audit (no running PostgreSQL/Supabase CLI in workspace).
- **Known Limitations:** `PART 13.3` `AdminLayout` is absent; category image upload awaits `PART 13.6`; permanent deletion disabled pending approved permission; `PRODUCT_EDITOR` remains read-only on categories.
