# Ruumivo — PostgreSQL Database Schema & Security Architecture

> **Status:** **SQL Migration Files Prepared (`supabase/migrations/` & `supabase/seed.sql`) — Execution Pending.**
> Database migrations, live RLS verification, and automated TypeScript type generation (`web/src/types/database.ts`) have **not** been applied yet because neither the Supabase CLI nor an authorized local/development PostgreSQL instance is configured in this workspace. Do not treat database functionality as live until migrations are applied and verified.

---

## 1. Entity Relationship Diagram

```mermaid
erDiagram
  AUTH_USERS ||--|| PROFILES : "1:1 (CASCADE)"
  AUTH_USERS ||--o{ PROJECTS : "1:N (CASCADE)"
  PROJECTS ||--o{ ROOMS : "1:N (CASCADE)"
  INTERIOR_STYLES ||--o{ ROOMS : "0..N optional (RESTRICT)"

  AUTH_USERS {
    uuid id PK
  }

  PROFILES {
    uuid id PK,FK
    text full_name
    text avatar_path
    text preferred_currency
    text preferred_locale
    timestamptz created_at
    timestamptz updated_at
  }

  INTERIOR_STYLES {
    uuid id PK
    text slug UK
    text name
    text description
    text category
    text image_path
    boolean is_active
    integer sort_order
    timestamptz created_at
    timestamptz updated_at
  }

  PROJECTS {
    uuid id PK
    uuid user_id FK
    text title
    text description
    text status
    timestamptz created_at
    timestamptz updated_at
  }

  ROOMS {
    uuid id PK
    uuid project_id FK
    text name
    text room_type
    text original_image_path
    uuid current_image_version_id FK
    uuid preferred_style_id FK
    numeric budget_min
    numeric budget_max
    text currency
    text design_notes
    timestamptz created_at
    timestamptz updated_at
  }

  ROOMS ||--o{ ROOM_IMAGE_VERSIONS : "photo revisions"
  ROOM_IMAGE_VERSIONS ||--o{ ROOM_ANALYSES : "vision analysis"
  ROOM_IMAGE_VERSIONS ||--o{ DESIGN_GENERATION_REQUESTS : "source revision"
  ROOM_ANALYSES ||--o{ DESIGN_GENERATION_REQUESTS : "context"
  DESIGN_GENERATION_REQUESTS ||--o{ GENERATED_DESIGNS : "1..3 outputs"
  GENERATED_DESIGNS ||--o{ GEOMETRY_EVALUATIONS : "structural validation"
```

---

## 2. Implemented Schema Tables (`supabase/migrations/20261210000100_initial_schema.sql`)

### 2.1 `public.profiles` (1:1 with `auth.users`)
Stores minimal user application preferences without duplicating Supabase Auth credentials, password hashes, or email addresses.

| Column | Type | Nullable | Default | Constraints / Notes |
| --- | --- | --- | --- | --- |
| `id` | `UUID` | No | — | `PRIMARY KEY`, `REFERENCES auth.users(id) ON DELETE CASCADE` |
| `full_name` | `TEXT` | Yes | `NULL` | Trimmed non-empty, length `1..120` when non-null |
| `avatar_path` | `TEXT` | Yes | `NULL` | Relative storage object key (`1..512` chars, no `..`, no leading `/`, no `http(s)://`) |
| `preferred_currency` | `TEXT` | No | `'INR'` | `IN ('INR', 'USD', 'EUR', 'GBP', 'AED', 'SGD')` |
| `preferred_locale` | `TEXT` | No | `'en-IN'` | Matches `^[a-z]{2}(-[A-Z]{2})?$`, length `2..10` |
| `created_at` | `TIMESTAMPTZ` | No | `pg_catalog.now()` | Server timestamp |
| `updated_at` | `TIMESTAMPTZ` | No | `pg_catalog.now()` | Maintained by `trg_profiles_set_updated_at` |

- **Signup Trigger (`public.handle_new_user()`):** Executes `AFTER INSERT ON auth.users` with `SECURITY DEFINER`, `SET search_path = ''`, and fully qualified references. Extracts and trims/truncates `raw_user_meta_data ->> 'full_name'` to `120` characters (`NULL` if blank) using `ON CONFLICT (id) DO NOTHING` so unusual signup metadata never blocks account registration, and never reads or grants administrative roles from metadata.

### 2.2 `public.interior_styles`
Catalog of supported Indian, International, and Aesthetic design themes.

| Column | Type | Nullable | Default | Constraints / Notes |
| --- | --- | --- | --- | --- |
| `id` | `UUID` | No | `gen_random_uuid()` | `PRIMARY KEY` |
| `slug` | `TEXT` | No | — | `UNIQUE`, kebab-case (`^[a-z0-9]+(-[a-z0-9]+)*$`), `2..80` chars |
| `name` | `TEXT` | No | — | Trimmed `2..80` chars |
| `description` | `TEXT` | No | — | Trimmed `10..500` chars |
| `category` | `TEXT` | No | — | `CHECK (category IN ('Indian', 'International', 'Aesthetic'))` (preferred over `ENUM` for low-friction future category expansion) |
| `image_path` | `TEXT` | Yes | `NULL` | Relative asset/object key (`1..512` chars, no `..`, no leading `/`, no `http(s)://`) |
| `is_active` | `BOOLEAN` | No | `true` | Soft visibility switch (`false` retires styles without breaking historical rooms) |
| `sort_order` | `INTEGER` | No | `0` | `>= 0` |
| `created_at` | `TIMESTAMPTZ` | No | `pg_catalog.now()` | Server timestamp |
| `updated_at` | `TIMESTAMPTZ` | No | `pg_catalog.now()` | Maintained by `trg_interior_styles_set_updated_at` |

### 2.3 `public.projects` (1:N from `auth.users`)
Top-level container owned by one user capable of organizing multiple rooms.

| Column | Type | Nullable | Default | Constraints / Notes |
| --- | --- | --- | --- | --- |
| `id` | `UUID` | No | `gen_random_uuid()` | `PRIMARY KEY` |
| `user_id` | `UUID` | No | — | `REFERENCES auth.users(id) ON DELETE CASCADE` |
| `title` | `TEXT` | No | — | Trimmed `1..120` chars |
| `description` | `TEXT` | Yes | `NULL` | Length `<= 2000` chars |
| `status` | `TEXT` | No | `'draft'` | `CHECK (status IN ('draft', 'active', 'archived'))` |
| `created_at` | `TIMESTAMPTZ` | No | `pg_catalog.now()` | Server timestamp |
| `updated_at` | `TIMESTAMPTZ` | No | `pg_catalog.now()` | Maintained by `trg_projects_set_updated_at` |

### 2.4 `public.rooms` (1:N from `public.projects`)
Individual space belonging to a project with optional target budget, style preference, and private photo object key.

| Column | Type | Nullable | Default | Constraints / Notes |
| --- | --- | --- | --- | --- |
| `id` | `UUID` | No | `gen_random_uuid()` | `PRIMARY KEY` |
| `project_id` | `UUID` | No | — | `REFERENCES public.projects(id) ON DELETE CASCADE` |
| `name` | `TEXT` | No | — | Trimmed `1..120` chars |
| `room_type` | `TEXT` | No | — | `IN ('living_room', 'bedroom', 'kitchen', 'dining_room', 'home_office', 'bathroom', 'balcony', 'other')` |
| `original_image_path` | `TEXT` | Yes | `NULL` | Private storage object key inside `room-originals` (`{user_id}/{project_id}/{room_id}/{uuid}.jpg`, `1..512` chars, no `..`, no leading `/`, no `http(s)://`) |
| `preferred_style_id` | `UUID` | Yes | `NULL` | `REFERENCES public.interior_styles(id) ON DELETE RESTRICT` |
| `budget_min` | `NUMERIC(12, 2)` | Yes | `NULL` | `>= 0` |
| `budget_max` | `NUMERIC(12, 2)` | Yes | `NULL` | `>= 0`, and `budget_max >= budget_min` when both set |
| `currency` | `TEXT` | No | `'INR'` | `IN ('INR', 'USD', 'EUR', 'GBP', 'AED', 'SGD')` |
| `design_notes` | `TEXT` | Yes | `NULL` | Length `<= 2000` chars |
| `created_at` | `TIMESTAMPTZ` | No | `pg_catalog.now()` | Server timestamp |
| `updated_at` | `TIMESTAMPTZ` | No | `pg_catalog.now()` | Maintained by `trg_rooms_set_updated_at` |

---

## 3. Foreign Key & Lifecycle Consequences

| Relationship | `ON DELETE` Rule | Operational & Storage Impact |
| --- | --- | --- |
| `auth.users(id) -> public.profiles(id)` | `CASCADE` | Account deletion removes the profile row immediately. |
| `auth.users(id) -> public.projects(user_id)` | `CASCADE` | Account deletion removes all user projects (and transitively `rooms`). |
| `public.projects(id) -> public.rooms(project_id)` | `CASCADE` | Hard-deleting a project removes child room rows. Users should prefer `status = 'archived'` unless permanent deletion is intended. |
| `public.interior_styles(id) -> public.rooms(preferred_style_id)` | `RESTRICT` | Prevents accidentally deleting styles still referenced by rooms. Operators should retire styles via `is_active = false`. |

> **Important Storage Boundary:** Deleting `profiles`, `projects`, or `rooms` rows in PostgreSQL does **not** automatically delete binary objects stored in Supabase Storage (`avatars`, future `room-uploads`, `redesign-outputs`). Profile avatar replacements/removals trigger immediate object cleanup via `DELETE` policy on `/api/settings/avatar` only after database updates succeed, while future account/project deletion workers must purge remaining room storage objects before or right after row deletion.

---

## 4. Indexing Strategy

- `profiles_pkey` (`id`) — supports 1:1 user lookup and `(SELECT auth.uid()) = id` RLS checks.
- `interior_styles_slug_key` (`slug`) — unique route/API lookup.
- `idx_interior_styles_active_category_sort` (`category, sort_order, name WHERE is_active = true`) — partial composite index serving active public catalog queries.
- `idx_projects_user_id_updated_at` (`user_id, updated_at DESC`) — covers user dashboard listings sorted by recent edits and RLS user scoping.
- `idx_projects_user_id_status` (`user_id, status`) — covers filtered `draft` / `active` / `archived` queries per user.
- `idx_rooms_project_id_created_at` (`project_id, created_at`) — covers per-project room lists, project cascades, and `EXISTS` RLS joins.
- `idx_rooms_preferred_style_id` (`preferred_style_id WHERE preferred_style_id IS NOT NULL`) — supports `ON DELETE RESTRICT` integrity checks and future style analytics.

---

## 5. Row Level Security (RLS) & Grant Matrix

Migration `supabase/migrations/20261210000200_rls_and_grants.sql` enables RLS on all four tables, revokes default `PUBLIC`/`anon`/`authenticated` grants, and applies explicit table + column privileges:

| Table | `anon` | `authenticated` | Ownership / Visibility Rule | Server / Trusted Admin (`service_role`) |
| --- | --- | --- | --- | --- |
| `public.profiles` | None | `SELECT`, `UPDATE (full_name, avatar_path, preferred_currency, preferred_locale)` | `(SELECT auth.uid()) = id`; `id` & `created_at` immutable | Bypasses RLS only inside trusted server/backend processes |
| `public.interior_styles` | `SELECT` | `SELECT` | `is_active = true` only; inactive rows hidden | Managed via migrations or trusted admin backend |
| `public.projects` | None | `SELECT`, `INSERT`, `UPDATE (title, description, status)`, `DELETE` | `(SELECT auth.uid()) = user_id`; `user_id` immutable on update | Trusted backend operations |
| `public.rooms` | None | `SELECT`, `INSERT` (`original_image_path IS NULL`), `UPDATE (project_id, name, room_type, preferred_style_id, budget_min, budget_max, currency, design_notes)`, `DELETE` | `EXISTS (SELECT 1 FROM public.projects p WHERE p.id = rooms.project_id AND p.user_id = (SELECT auth.uid()))`; `original_image_path` mutations gated strictly to FastAPI -> `service_role` CAS RPCs | Trusted backend operations (`set_room_original_image_path`, `clear_room_original_image_path`) |
| `public.background_jobs` | None | `SELECT` only (filtered by `auth.uid() = user_id`; direct writes blocked by grants & `enforce_background_job_integrity` trigger) | `(SELECT auth.uid()) = user_id`; immutable identity/terminal fields; forbidden secret payload keys rejected | Exclusive worker/API lifecycle mutations via `service_role`-only `SECURITY DEFINER` RPCs (`create_or_get_background_job`, `claim_background_job_attempt`, etc.) |

---

## 6. Migrations, Development Seed, Verification & Type Generation

### 6.1 Migration & Seed Layout
- `supabase/migrations/20261210000100_initial_schema.sql` — tables, constraints, indexes, triggers, `handle_new_user()`.
- `supabase/migrations/20261210000200_rls_and_grants.sql` — RLS enablement, privilege revocations/grants, and ownership policies.
- `supabase/migrations/20261211000100_avatars_storage.sql` — private `avatars` storage bucket (`5 MB`, `image/jpeg`, `image/png`, `image/webp`) and per-user `{auth.uid()}/{uuid}.{ext}` RLS policies (`SELECT`, `INSERT`, `DELETE`).
- `supabase/migrations/20261214000100_safe_project_deletion.sql` — atomic `SECURITY INVOKER` `public.delete_empty_project(UUID)` RPC preventing concurrent room creation cascades during project deletion.
- `supabase/migrations/20261215000100_room_integrity_and_safe_ops.sql` — `public.enforce_room_project_lifecycle()` trigger (blocking room mutations while parent project `status = 'archived'` and enforcing immutable `project_id`) plus atomic `SECURITY INVOKER` `public.delete_eligible_room(UUID, UUID)` RPC checking uploaded photo dependencies.
- `supabase/migrations/20261215000200_room_originals_storage.sql` — private `room-originals` bucket (`15 MB`, `image/jpeg` normalized outputs), direct-bypass blocking `storage.objects` policies, revoked client `UPDATE(original_image_path)` + `enforce_room_image_path_trust_boundary()` trigger, and `service_role`-only atomic CAS RPCs (`set_room_original_image_path`, `clear_room_original_image_path`).
- `supabase/migrations/20261217000100_background_jobs.sql` — authoritative `public.background_jobs` table (`queued`, `running`, `retrying`, `succeeded`, `failed`, `cancelled`), scoped `(user_id, job_type, idempotency_key)` uniqueness, `SELECT`-only `authenticated` RLS, secret/terminal-immutability integrity trigger, and 10 `service_role`-only atomic CAS/lease/recovery RPCs.
- `supabase/migrations/20261217000200_audit_remediations.sql` — hardens `enforce_background_job_integrity()` for `projects ON DELETE SET NULL` cascade compatibility (`room_id := NULL`), enforces `(project_id, room_id)` pairing integrity, and blocks direct client `DELETE` on non-empty `public.projects` via `enforce_project_safe_delete()`.
- `supabase/migrations/20261218000100_ai_design_persistence_schema.sql` — PART 12.7 AI persistence schema (`room_image_versions`, `room_analyses`, `design_generation_requests`, `generated_designs`, `geometry_evaluations`, `ai_usage_records`), additive `rooms.current_image_version_id` sync + non-fabricating backfill, `SELECT`-only RLS, secret/base64 rejection, and `service_role` atomic RPCs (documented in [AI_DESIGN_PERSISTENCE.md](./AI_DESIGN_PERSISTENCE.md)).
- `supabase/migrations/20261218000200_generated_designs_storage.sql` — private `generated-designs` Storage bucket (`20 MB`, `image/jpeg`, `image/png`, `image/webp`), strict 5-segment hierarchy `storage.objects` `SELECT`-only RLS, and `delete_eligible_room()` guard preventing orphaned generated Storage assets.
- `supabase/migrations/20261219000100_ai_workflow_orchestration.sql` — PART 12.8 workflow orchestration schema (`design_generation_workflows`, `ai_spending_ceilings`, `ai_provider_operations`), allows `generate_room_design` in `background_jobs.job_type`, enforces fail-closed spending guards & duplicate-billing prevention, and adds atomic `service_role` orchestration RPCs (documented in [AI_WORKFLOW_ORCHESTRATION.md](./AI_WORKFLOW_ORCHESTRATION.md)).
- `supabase/seed.sql` — idempotent (`ON CONFLICT (slug) DO NOTHING`) development seed data for 24 `interior_styles` across `Indian` (7), `International` (10), and `Aesthetic` (7), with `image_path = NULL` until storage buckets and brand imagery are provisioned.
- `supabase/tests/{rls_verification,avatar_storage_verification,project_deletion_verification,room_integrity_verification,room_storage_verification,background_jobs_verification,ai_persistence_and_storage_verification,ai_workflow_orchestration_verification}.sql` — transactional verification scripts (rolling back cleanly via `ROLLBACK`) checking `anon`, User A, User B cross-tenant isolation, ownership immutability, safe project/room deletion, archived-project room mutation locks, `room-originals` & `generated-designs` trust boundaries, CAS/versioning/idempotency/deletion/workflow/spending-ceiling RPCs, background job RLS/fencing/recovery RPCs, and FK integrity.

### 6.2 Execution Commands (Requires Authorized Supabase CLI + Local/Dev DB)
1. **Install/verify Supabase CLI (requires owner approval before installation)** and start local Supabase stack (`supabase start`).
2. **Apply migrations and development seed data locally:**
   ```bash
   supabase db reset
   ```
   *(Applies `supabase/migrations/*.sql` in lexical order and executes `supabase/seed.sql` in local development only. Production pushes via `supabase db push` apply `supabase/migrations/` without overwriting production with dev seed data.)*
3. **Run RLS & constraint verification inside a clean rollback transaction:**
   ```bash
   psql "$SUPABASE_DB_URL" -v ON_ERROR_STOP=1 -f supabase/tests/rls_verification.sql
   ```
4. **Regenerate TypeScript database types (`web/src/types/database.ts`):**
   ```bash
   # Against local Supabase instance:
   supabase gen types typescript --local > web/src/types/database.ts

   # Or against linked remote dev project:
   supabase gen types typescript --project-id <project-ref> > web/src/types/database.ts
   ```
5. **Rollback / Recovery Considerations:**
   - Migrations follow a forward-only model. If an unapplied/dev migration needs adjustment before production push, edit and re-run `supabase db reset` locally.
   - After a migration reaches staging or production, create a new compensating forward migration (e.g., `ALTER TABLE ... DROP CONSTRAINT ...`) rather than rewriting committed migration history, and take a logical snapshot (`pg_dump`) before any schema alteration affecting existing rows.

---

## 7. Future Schema Expansion *(Implemented Proposals vs. Deferred)*

- **Implemented Migration Prepared (`PART 13.1` — Execution Pending):** `supabase/migrations/20261219000400_furniture_catalogue_schema.sql` adds the 13 normalized Furniture Catalogue entities (`furniture_categories`, `furniture_brands`, `furniture_retailers`, `furniture_products`, `furniture_product_variants`, `furniture_product_images`, `furniture_attribute_definitions`, `furniture_category_attributes`, `furniture_product_attribute_values`, `furniture_variant_attribute_values`, `furniture_product_styles`, `furniture_product_room_types`, `furniture_retailer_offers`), 6 `SECURITY INVOKER` public views, separate opt-in taxonomy seed (`supabase/seeds/furniture_taxonomy_seed.sql`), and transactional SQL verification script (`supabase/tests/furniture_catalogue_verification.sql`). See [FURNITURE_CATALOGUE_ARCHITECTURE.md](./FURNITURE_CATALOGUE_ARCHITECTURE.md).
- **Implemented Migration Prepared (`PART 13.2` — Execution Pending):** `supabase/migrations/20261220000100_admin_rbac_and_audit.sql` adds `admin_roles`, `admin_permissions`, `admin_role_permissions`, `admin_user_roles`, and append-only `admin_audit_logs` alongside `SECURITY DEFINER` governance RPCs (`bootstrap_initial_super_admin`, `assign_admin_role_atomic`, `revoke_admin_role_atomic`, `admin_has_permission`, `admin_can_edit_furniture_product`). See [ADMIN_AUTHENTICATION_AND_RBAC.md](./ADMIN_AUTHENTICATION_AND_RBAC.md).
- **Implemented Migration Prepared (`PART 13.4` — Execution Pending):** `supabase/migrations/20261220000200_furniture_category_management.sql` tightens `furniture_categories` max depth to `3` with full moved-subtree checks, introduces `is_furniture_category_effectively_active(UUID)` across public catalogue RLS policies, and adds audited `service_role` category lifecycle/reorder RPCs (separate 2-level proposal seed: `supabase/seeds/furniture_category_hierarchy_proposal.sql`). See [FURNITURE_CATEGORY_MANAGEMENT.md](./FURNITURE_CATEGORY_MANAGEMENT.md).
- **Implemented Migration Prepared (`PART 13.5` — Execution Pending):** `supabase/migrations/20261220000300_furniture_product_management.sql` adds `idx_furniture_products_model_number` and 8 `service_role`-only audited RPCs for product/variant CRUD, classification replacement, publication readiness (`pub-policy-v1.0.0`), and status transitions (transactional SQL test: `supabase/tests/furniture_product_management_verification.sql`). See [FURNITURE_PRODUCT_MANAGEMENT.md](./FURNITURE_PRODUCT_MANAGEMENT.md).
- **Implemented Migration Prepared (`PART 13.6` — Execution Pending):** `supabase/migrations/20261220000400_furniture_media_management.sql` creates private bucket `catalogue-media` (`image/webp`, 15 MB, zero direct client policies), extends `furniture_product_images` and `furniture_categories` with media/provenance columns (hidden from public column grants), adds `catalogue_media_orphan_objects`, requires `media_status = 'ready'` in RLS/readiness, and adds 9 audited `service_role` media RPCs (rights approval disabled fail-closed). See [FURNITURE_MEDIA_MANAGEMENT.md](./FURNITURE_MEDIA_MANAGEMENT.md).
- **Implemented Migration Prepared (`PART 13.7` — Execution Pending):** `supabase/migrations/20261220000500_furniture_attributes_pricing_availability.sql` adds currency allowlist (`INR`/`USD`/`EUR`/`GBP`), append-only `furniture_offer_observations`, `get_effective_category_attributes(UUID)` (child overrides parent), `pub-policy-v1.1.0` readiness, and 8 audited `service_role` attribute/offer RPCs (transactional SQL test: `supabase/tests/furniture_attributes_pricing_verification.sql`). See [FURNITURE_ATTRIBUTES_PRICING_AND_AVAILABILITY.md](./FURNITURE_ATTRIBUTES_PRICING_AND_AVAILABILITY.md).
- **Implemented Migration Prepared (`PART 13.8` — Execution Pending):** `supabase/migrations/20261220000600_furniture_brand_retailer_management.sql` extends `furniture_brands` and `furniture_retailers` with internal logo/verification metadata, creates `service_role`-only `furniture_retailer_domains` (exact match default, active requires verified), and adds 8 audited `service_role` RPCs (transactional SQL test: `supabase/tests/furniture_brand_retailer_verification.sql`). See [FURNITURE_BRAND_AND_RETAILER_MANAGEMENT.md](./FURNITURE_BRAND_AND_RETAILER_MANAGEMENT.md).
- **Implemented Migration Prepared (`PART 13.10` — Execution Pending):** `supabase/migrations/20261220000700_furniture_search_and_facets.sql` adds `public.furniture_product_search_documents` (`english` + `simple` weighted `tsvector` + `GIN` index, `service_role` write-only, zero private fields, zero `pg_trgm` extension), cross-entity sync triggers (deleting draft/archived/hidden-category docs), and composite variant/offer indexes (transactional SQL test: `supabase/tests/furniture_search_and_pdp_verification.sql`). See [FURNITURE_PRODUCT_DETAILS_AND_SEARCH.md](./FURNITURE_PRODUCT_DETAILS_AND_SEARCH.md).
- **Implemented Migration Prepared (`PART 13.11` — Execution Pending):** `supabase/migrations/20261220000800_catalogue_bulk_imports.sql` creates private bucket `catalogue-imports` (20 MB, CSV/XLSX), `service_role`-only `catalogue_import_jobs` & `catalogue_import_rows` (11 lifecycle states, max 1 concurrent active import per admin), and audited lifecycle RPCs (transactional SQL test: `supabase/tests/catalogue_bulk_imports_verification.sql`). See [FURNITURE_BULK_IMPORT_AND_VALIDATION.md](./FURNITURE_BULK_IMPORT_AND_VALIDATION.md).
- **Implemented Migration Prepared (`PART 13.12` — Execution Pending):** `supabase/migrations/20261220000900_ai_furniture_recognition_and_matching.sql` adds `uq_furniture_offer_id_variant` on `furniture_retailer_offers(id, variant_id)` and owner-RLS-scoped `furniture_recognition_runs`, `recognized_furniture_objects`, and `furniture_catalogue_matches` with composite FKs (using PostgreSQL 15+ `ON DELETE SET NULL (retailer_offer_id)`), zero `pgvector`, and zero public catalogue exposure (transactional SQL test: `supabase/tests/furniture_recognition_verification.sql`). See [AI_FURNITURE_RECOGNITION.md](./AI_FURNITURE_RECOGNITION.md) and [FURNITURE_CATALOGUE_MATCHING.md](./FURNITURE_CATALOGUE_MATCHING.md).
- **Implemented Migration Prepared (`PART 14.1` — Execution Pending):** `supabase/migrations/20261221000100_room_customization_foundation.sql` adds additive composite UNIQUE targets on `projects`, `rooms`, and `generated_designs`, creates owner-RLS-scoped `customization_sessions`, `design_edit_requests`, immutable branching `design_revisions`, and append-only `design_revision_events` with immutability/cycle triggers and `service_role`-only advisory-locked OCC RPCs (transactional SQL test: `supabase/tests/room_customization_foundation_verification.sql`). See [ROOM_CUSTOMIZATION_ARCHITECTURE.md](./ROOM_CUSTOMIZATION_ARCHITECTURE.md), [DESIGN_REVISION_ARCHITECTURE.md](./DESIGN_REVISION_ARCHITECTURE.md), and [ROOM_CUSTOMIZATION_API.md](./ROOM_CUSTOMIZATION_API.md).
- **Deferred Entities (Not Implemented):**
  - **Recommendations & Interactive Hotspots (`PART 13.13`):** `product_recommendations`, room hotspot pins, and shoppable design overlays
  - **Shopping, Budgeting & Saved Items:** `wishlists`, `shopping_lists`, `shopping_list_items`, `budget_estimates` (`board_items`)
  - **Operations & Future AR/Billing:** `administrative_audit_logs`, `subscription_and_credit_records`, `3d_model_assets`

---

## 8. Known Limitations

- **Pending Execution:** Migrations (`initial_schema` through `20261219000400_furniture_catalogue_schema`), `seed.sql`, `supabase/seeds/furniture_taxonomy_seed.sql`, and SQL verification scripts have not been executed against a running PostgreSQL/Supabase instance in this environment yet.
- **Placeholder Types:** [web/src/types/database.ts](file:///home/rudra/Music/arya%20yadav%20project/web/src/types/database.ts) currently remains a strict placeholder until `supabase gen types typescript` runs against an applied schema.
- **Private Storage Buckets & Deferred Buckets:** Private `avatars`, `room-originals`, and `generated-designs` (`20261218000200_generated_designs_storage.sql`) buckets are authored; `furniture-assets` bucket remains deferred to Phase 4.


---

## Room Budget Planner Tables (`supabase/migrations/20261222000100_room_budget_planner.sql`, `PART 14.7`)
- `public.room_budget_plans`: owner-scoped room budget headers (`NUMERIC(14,2)` `total_budget`, `contingency_amount <= total_budget`, `currency IN ('INR','USD','EUR','GBP','AED','SGD')`, `status IN ('active','archived')`, OCC `version >= 1`, optional `design_revision_id`, composite FKs to `projects(id, user_id)` and `rooms(id, project_id)`).
- `public.room_budget_allocations`: unique `(budget_plan_id, category_id)` category allocations with deferrable constraint trigger `public.enforce_budget_allocation_cap()` verifying `SUM(allocated_amount) + contingency_amount <= total_budget`.
- `public.room_budget_items`: catalogue-linked (`product_id`, `variant_id`, `retailer_offer_id`, `recognized_object_id`, `source_design_revision_id`) and manual expenses (`quantity >= 1`, `NUMERIC(14,2)` nullable prices, `price_source`, `expense_status IN ('planned','purchased','excluded')`) with composite FKs to `furniture_product_variants` and `furniture_retailer_offers`.
- RLS: `SELECT`-only owner policies for `authenticated`; zero `anon`/`PUBLIC` access. Execution pending live PostgreSQL connection.

## Budget Item Locks (`supabase/migrations/20261222000200_budget_item_locks.sql`, `PART 14.8`)
- Adds `public.room_budget_items.is_locked BOOLEAN NOT NULL DEFAULT false` and partial index `idx_rbi_plan_unlocked_planned` `(budget_plan_id, category_id) WHERE expense_status = 'planned' AND is_locked = false`.
- Preserves existing `SELECT`-only owner RLS; zero direct client write grants. Verification script: `supabase/tests/budget_alternatives_optimization_verification.sql`. Execution pending live PostgreSQL connection.

## Furniture Wishlist Tables (`supabase/migrations/20261222000300_furniture_wishlists.sql`, `PART 14.9`)
- `public.furniture_wishlists`: owner-scoped collections with `uq_fw_one_default_per_user`, `uq_fw_user_name_lower`, room ownership trigger, and default Favorites deletion protection trigger.
- `public.furniture_wishlist_items`: saved associations with `NUMERIC(14,2)` price/currency snapshot pair check, nullable-safe uniqueness `uq_fwi_wishlist_product_variant` (`COALESCE(variant_id, ...)`), composite variant/offer FKs, `ON DELETE RESTRICT` on `product_id`, design-revision ownership trigger, `priority IN ('normal','high','low')`, and `notes <= 1000`.
- RLS: `SELECT`-only owner policies for `authenticated`; zero `anon`/`PUBLIC` access. Verification script: `supabase/tests/furniture_wishlist_verification.sql`. Execution pending live PostgreSQL connection.

## Room-Based Shopping List Tables (`supabase/migrations/20261222000400_room_shopping_lists.sql`, `PART 14.10`)
- Extends `public.room_budget_items` additively with `purchased_quantity INTEGER NOT NULL DEFAULT 0`, `confirmed_actual_total NUMERIC(14,2) NULL`, and `'partially_purchased'` in `rbi_status_valid`.
- `public.room_shopping_lists`: owner-scoped room shopping lists with ownership/currency trigger (`enforce_shopping_list_ownership()`).
- `public.room_shopping_list_items`: catalogue-linked & manual items with nullable-safe `uq_rsli_list_catalogue_tuple` and composite variant/offer FKs.
- `public.shopping_list_purchase_records`: authoritative purchase ledger with `uq_slpr_item_idempotency` and `sync_shopping_list_item_from_purchases()` trigger deriving `purchased_quantity` & `purchase_status`.
- RLS: `SELECT`-only owner policies for `authenticated`; zero `anon`/`PUBLIC` access. Verification script: `supabase/tests/room_shopping_list_verification.sql`. Execution pending live PostgreSQL connection.

## Offer Comparability Fields (`supabase/migrations/20261222000500_offer_comparability_fields.sql`, `PART 14.11`)
- Extends `public.furniture_retailer_offers` additively with nullable `package_quantity INTEGER`, `product_condition TEXT` (`new|open_box|refurbished|floor_model|used`), `pricing_basis TEXT` (`unit|set|pair|bundle`), `shipping_charge NUMERIC(14,2)`, and `mandatory_additional_charge NUMERIC(14,2)` plus CHECK constraints (unknown remains `NULL`, never treated as `0` or default).
- Adds partial index `idx_fro_variant_currency_active` on `(variant_id, currency, current_price ASC) WHERE offer_status = 'active'`.
- Reuses existing append-only `public.furniture_offer_observations` (`20261220000500_furniture_attributes_pricing_availability.sql`). Verification script: `supabase/tests/offer_comparability_verification.sql`. Execution pending live PostgreSQL connection.
