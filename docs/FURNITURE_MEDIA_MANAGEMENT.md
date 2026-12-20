# Ruumivo — Product Images & Catalogue Media Management (`PART 13.6`)

> **Status:** **`CONDITIONAL PASS` — Private `catalogue-media` Storage Migration, Pillow WebP Optimization Service, Admin & Public Delivery APIs, `/admin/media` Library & Gallery UI Complete; Live Supabase Storage/PostgreSQL/RLS/Concurrency, `PART 13.3` `AdminLayout` & `catalogue.media.approve_rights` Approval Workflow Pending**

---

## 1. Storage Architecture & Object Path Conventions

- **Dedicated Private Bucket:** `catalogue-media` (`public = false`, `file_size_limit = 15728640`, `allowed_mime_types = ['image/webp']`) created in [20261220000400_furniture_media_management.sql](../supabase/migrations/20261220000400_furniture_media_management.sql).
- **Complete Isolation:** Separate from `avatars`, `room-originals`, and `generated-designs`. Zero direct `anon`/`authenticated` `storage.objects` policies exist for `catalogue-media`; all uploads, deletes, and signed URL generation run through FastAPI (`service_role`).
- **Server-Generated Immutable Object Paths:**
  - Canonical product: `products/{product_id}/{media_id}/{revision_id}.webp` (+ `_thumb.webp`, `_card.webp`, `_detail.webp`)
  - Variant: `variants/{product_id}/{variant_id}/{media_id}/{revision_id}.webp` (+ `_thumb.webp`, `_card.webp`, `_detail.webp`)
  - Category: `categories/{category_id}/{media_id}/{revision_id}.webp` (+ `_thumb.webp`, `_card.webp`, `_detail.webp`)
- **Original-File Retention Policy:** Raw uploaded JPEG/PNG binaries are **not** retained in Storage; only EXIF-stripped, orientation-corrected WebP derivatives are persisted.

---

## 2. Database Extensions & Authoritative Records

- Reuses `public.furniture_product_images` (`revision_id`, `thumbnail_path`, `card_path`, `detail_path`, `size_bytes`, `content_sha256`, `media_status`, `source_attribution`, `license_reference`, `usage_restrictions`, `rights_verified_at`, `uploaded_by`).
- Reuses `public.furniture_categories` (`image_media_id`, `image_revision_id`, `image_thumbnail_path`, `image_card_path`, `image_detail_path`, `image_alt_text`, `image_width`, `image_height`, `image_size_bytes`, `image_content_type`, `image_sha256`, `image_rights_status`, `image_source_reference`, `image_source_attribution`, `image_license_reference`, `image_usage_restrictions`, `image_is_public_eligible`, `image_media_status`, `image_uploaded_by`).
- Column-level `GRANT SELECT (...)` from `PART 13.1` remains unchanged so internal paths/rights/uploader metadata stay hidden from public Data API callers.
- Adds `public.catalogue_media_orphan_objects` (`service_role`-only) for durable cleanup reconciliation when Storage removals fail or DB commits are uncertain.

---

## 3. Image Validation & Optimization (`CatalogueImageService`)

Implemented in [catalogue_images.py](../api/app/services/catalogue_images.py) reusing Pillow and `_detect_unsupported_container()` from [image_processing.py](../api/app/services/image_processing.py):

- **Accepted inputs:** Single-frame JPEG, PNG, WebP (`<= 15 MB`, `256..8192 px`, `<= 32 MP`, gallery caps `12` product / `6` variant, concurrency semaphore `4`).
- **Rejected:** SVG, animated GIF/WebP, BMP, TIFF, ICO, HEIC/HEIF/AVIF, PDF, executables (`MZ`, `ELF`, Mach-O), corrupted/truncated bytes, decompression bombs.
- **Processing:** EXIF orientation transpose, EXIF/GPS/XMP/IPTC stripping, aspect-ratio preservation, alpha transparency preserved for PNG/WebP, **zero upscaling**, WebP `quality = 85`:
  - `thumb`: max `320px`
  - `card`: max `640px`
  - `detail`: max `1600px`
  - `full`: max `2048px`

---

## 4. Image Rights, Provenance & Fail-Closed Approval Gate

Reuses `PART 13.1` authoritative `rights_status` values: `pending_verification`, `licensed`, `manufacturer_authorized`, `owned`, `restricted`, `rejected`.

- Every new upload and replacement starts at `rights_status = 'pending_verification'` and `is_public_eligible = false`.
- **Approval Disabled Fail-Closed:** Because `catalogue.media.approve_rights` does **not** exist in `PART 13.2`, transitions into `licensed` / `manufacturer_authorized` / `owned` return **`403 MEDIA_RIGHTS_APPROVAL_DISABLED`** in both API and SQL RPC.
- **Revocation Allowed:** Authorized editors can transition media to `restricted` or `rejected` (clearing `is_public_eligible = false`), unless doing so would break a published product's sole verified primary image (`409 PUBLISHED_MEDIA_INTEGRITY_VIOLATION`).

---

## 5. API Endpoints

### Administrative (`api/app/api/v1/endpoints/admin_media.py`, `Cache-Control: private, no-store`)
- `GET /api/v1/admin/products/{product_id}/images` (`catalogue.read`)
- `POST /api/v1/admin/products/{product_id}/images` (`catalogue.media.manage`; bounded multi-file upload returning `201` / `207 Multi-Status` / `422` per-file results)
- `POST /api/v1/admin/products/{product_id}/images/reorder` (`catalogue.media.manage`)
- `GET /api/v1/admin/products/{product_id}/images/{image_id}` (`catalogue.read`)
- `PATCH /api/v1/admin/products/{product_id}/images/{image_id}` (`catalogue.media.manage`; approval disabled `403`)
- `DELETE /api/v1/admin/products/{product_id}/images/{image_id}` (`catalogue.media.manage`)
- `POST /api/v1/admin/products/{product_id}/images/{image_id}/replace` (`catalogue.media.manage`; immutable revision swap)
- `POST /api/v1/admin/products/{product_id}/images/{image_id}/primary` (`catalogue.media.manage`; scope-local atomic swap)
- `GET /api/v1/admin/categories/{category_id}/image` (`catalogue.read`)
- `POST /api/v1/admin/categories/{category_id}/image` (`catalogue.categories.update` — independent from product media)
- `DELETE /api/v1/admin/categories/{category_id}/image` (`catalogue.categories.update`)
- `GET /api/v1/admin/media` (`catalogue.read`; paginated DB records only, never raw bucket listing)

### Restricted Public Delivery (`api/app/api/v1/endpoints/catalogue_media.py`)
- `GET /api/v1/catalogue/products/{product_id}/images` (`?variant_id=...` optional; explicit `fallback_notice` when falling back to canonical product images)
- `GET /api/v1/catalogue/categories/{category_id}/image`
- Emits short-lived signed URLs (`300s` TTL) with `Cache-Control: private, no-store` **only** for published products in effectively active categories, active variants, `media_status = 'ready'`, `is_public_eligible = true`, and approved rights. Never exposes `storage_path`, `rights_status`, `source_reference`, `license_reference`, `usage_restrictions`, or `uploaded_by`.
- **Caching & Revocation Note:** Previously issued signed URLs remain usable bearer links until `expires_in` (`300s`) elapses or caches evict; admin UI renders signed URLs via standard `<img>` (bypassing shared Next.js `_next/image` caches).

---

## 6. Safe Replacement, Deletion & Orphan Reconciliation

PostgreSQL and Supabase Storage do **not** share one atomic transaction:
- **Upload/Replace:** Uploads new immutable objects first → commits PostgreSQL RPC (`admin_create_product_image` / `admin_replace_product_image`) → cleans up superseded objects after commit. Any DB error triggers compensating object deletion, and failed cleanups write to `catalogue_media_orphan_objects`.
- **Delete:** Deletes DB row inside lock (blocking removal of a published product's sole verified primary image) → removes Storage objects or logs orphans.

---

## 7. Frontend UI & Verification

- Integrated `<ProductMediaPanel />` inside `ProductEditorForm` (`mode="edit"`) with drag-and-drop, real XHR upload progress (indeterminate when non-computable), object URL cleanup, role/alt-text editing, keyboard ↑/↓ reorder, replace/remove, and accessible preview dialog (`Escape` + focus restoration).
- Integrated `<CategoryImageDialog />` inside `CategoryManagementWorkspace`.
- Added `/admin/media` (`MediaLibraryWorkspace`), 7 CSRF-guarded proxy routes under `web/src/app/api/admin/`, and overview link card.
- **Automated Offline Tests:** `api/tests/test_catalogue_media.py` (real Pillow JPEG/PNG/WebP/EXIF/alpha tests + endpoint/RBAC/delivery/orphan/SQL hygiene) and `web/tests/media.test.mjs`.
- **Not Executed / Pending:** Live Supabase Storage bucket/policy tests, PostgreSQL execution of `supabase/tests/furniture_media_management_verification.sql`, authenticated browser walkthrough (`320px–1440px`), axe accessibility audit, `PART 13.3` `AdminLayout`, and approved `catalogue.media.approve_rights` permission.
