# Ruumivo Room Photograph Upload & Private Storage API (`docs/ROOM_IMAGE_API.md`)

> **Status:** Implemented in `api/` (`CONDITIONAL PASS` — unit, image validation, lifecycle concurrency, and mock storage authorization tests pass offline; live hosted/local Supabase Storage bucket, trigger, and RPC execution via `20261215000200_room_originals_storage.sql` remains pending DB credentials). AI room analysis, AI redesign generation, Redis workers, and frontend upload components remain **deferred**.

---

## 1. Storage Architecture & Trust Boundary

Room photographs depict private home interiors and are strictly isolated under private storage and server-enforced validation:

1. **Private Bucket (`room-originals`):** `public = false`, `file_size_limit = 15728640` (15 MB), `allowed_mime_types = ['image/jpeg']`.
2. **Server-Generated Canonical Path:** `{user_id}/{project_id}/{room_id}/{generated_file_id}.jpg` (`uuid4()`). Client-supplied filenames, extensions, and arbitrary paths are ignored and rejected.
3. **Closed Direct-Bypass Trust Boundary ([20261215000200_room_originals_storage.sql](../supabase/migrations/20261215000200_room_originals_storage.sql)):**
   - Direct `authenticated` `INSERT`, `UPDATE`, and `DELETE` policies on `storage.objects` in `room-originals` are omitted (`403` denied), preventing ordinary user tokens from uploading unstripped EXIF files or overwriting images outside FastAPI.
   - `authenticated` `SELECT` on `room-originals` enforces 4-segment UUID regex, zero `..`, caller `auth.uid()`, and live `JOIN` onto owned `projects` + `rooms.original_image_path = name`. Anonymous `anon` access is denied completely. Existing `avatars` policies remain untouched.
   - `UPDATE (original_image_path)` on `public.rooms` is revoked from `authenticated`, and trigger `public.enforce_room_image_path_trust_boundary()` blocks direct client `INSERT`/`UPDATE` modifications to `original_image_path`.
   - FastAPI verifies the user's Supabase JWT (`get_current_user`) + verifies ownership and project status via the caller's RLS `AsyncClient`, decodes/strips/normalizes in memory/spool, and ONLY then delegates object upload, signed URL signing, and `service_role`-only compare-and-set RPCs (`set_room_original_image_path`, `clear_room_original_image_path`) via `SUPABASE_SECRET_KEY`.

> **Privileged Credential Isolation:** `SUPABASE_SECRET_KEY` exists solely in server-side `api/.env`, is never returned in `safe_summary()` or error responses, and must never be added to `web/` or `NEXT_PUBLIC_*` environment variables.

---

## 2. Endpoints Contract (`/api/v1/projects/{project_id}/rooms/{room_id}/image`)

All endpoints require `Authorization: Bearer <supabase_access_token>`, enforce parent project + room ownership, and set `Cache-Control: private, no-store` & `Pragma: no-cache`.

### 2.1 Upload or Replace Photograph (`POST`)
- **Request:** `multipart/form-data` with binary field `file`.
- **Pre-checks:** Runs authentication (`401`/`403`), RLS project/room ownership (`404`), and archived check (`409`) BEFORE parsing/buffering upload streams.
- **Response Status:** `201 Created` on initial upload; `200 OK` on replacement.
- **Response Body:**
  ```json
  {
    "room_id": "verified-room-uuid",
    "has_image": true,
    "width": 2048,
    "height": 1365,
    "content_type": "image/jpeg",
    "size_bytes": 524288,
    "updated_at": "2026-12-15T12:00:00+00:00"
  }
  ```

### 2.2 Retrieve Short-Lived Preview URL (`GET`)
- Allowed for `draft`, `active`, and `archived` owned projects; returns `404 room_image_not_found` when `original_image_path IS NULL` or inaccessible.
- Generates a short-lived signed URL via Supabase Storage (`ROOM_IMAGE_SIGNED_URL_TTL_SECONDS`, default `300` seconds).
- **Important Security Note:** Signed URLs are never stored in PostgreSQL and never logged in backend logs. Because a signed URL acts as a temporary bearer link for `expires_in` seconds, clients must request fresh links as needed and never cache or share URLs publicly.
- **Response (`200 OK`):**
  ```json
  {
    "room_id": "verified-room-uuid",
    "image_url": "https://.../storage/v1/object/sign/room-originals/...",
    "expires_in": 300
  }
  ```

### 2.3 Remove Photograph (`DELETE`)
- Blocks `archived` projects (`409 project_state_conflict`).
- Atomically clears `original_image_path` via `clear_room_original_image_path` only when matching the verified active path, then deletes the single object from `room-originals`.
- Returns `204 No Content`; repeated `DELETE` calls on rooms without an image return `204` consistently.

---

## 3. Image Validation, Normalization & Metadata Removal

Configured in `app/core/config.py` and executed off the FastAPI event loop via `asyncio.to_thread` in `app/services/image_processing.py`:

| Rule | Default Limit | Config Env Var | Failure HTTP / Code |
| :--- | :--- | :--- | :--- |
| Max Upload Size | `15 MB` (`15728640` B) | `ROOM_IMAGE_MAX_BYTES` | `413 image_too_large` |
| Accepted Input Formats | JPEG, PNG, WebP (single frame) | Decoded strictly (`PIL.Image.open(..., formats=...)`) | `415 unsupported_image_format` (SVG, GIF, TIFF, BMP, HEIC/HEIF/AVIF, PDF, animated WebP, video) |
| Integrity Checks | Non-empty, non-truncated valid pixels | Streaming byte cap + `img.load()` | `422 invalid_image_content` |
| Min Dimensions | `256 x 256` px | `ROOM_IMAGE_MIN_DIMENSION` | `422 invalid_image_dimensions` |
| Max Input Dimensions | `8192` px per side | `ROOM_IMAGE_MAX_DIMENSION` | `422 invalid_image_dimensions` |
| Decompression Bomb Cap | `32,000,000` pixels (32 MP) | `ROOM_IMAGE_MAX_PIXELS` | `422 invalid_image_dimensions` |
| Output Max Dimension | `2048` px (LANCZOS, aspect preserved, no crop) | `ROOM_IMAGE_OUTPUT_MAX_DIMENSION` | Normalized |
| Output Encoding & Transparency | JPEG quality `90`, alpha composited onto white `#FFFFFF` RGB | `ROOM_IMAGE_JPEG_QUALITY` | Normalized |

- **Normalized Representation Notice:** The file stored in `room-originals` is a **normalized JPEG copy** (orientation corrected via `ImageOps.exif_transpose`, oversized dimensions proportionally scaled, RGB flattened) rather than the user's byte-for-byte original upload.
- **Metadata Removal:** EXIF tags (GPS coordinates, camera make/model, timestamps, device serials), IPTC/XMP metadata, ICC profiles, and embedded comments are stripped completely before Storage upload (`rgb_img.info.clear()` + clean JPEG re-encoding).
- **Resource Bounding:** Uploads stream in 64 KB chunks against bounded multipart limits into `tempfile.SpooledTemporaryFile` and close unconditionally in `finally` blocks.

---

## 4. Concurrency, Failure Handling & Cleanup Limitations

- **No Shared DB+Storage Transaction:** Storage uploads always precede atomic PostgreSQL CAS (`set_room_original_image_path`), and `DELETE` clears PostgreSQL (`clear_room_original_image_path`) before deleting from Storage.
- **Replacement Race Protection:** Simultaneous uploads compare against `expected_old_path`. A slower racing upload receives `409 image_state_conflict` and immediately deletes its own unreferenced upload without touching or deleting the winner's active image.
- **Compensating Cleanup & Pending Worker Limitation:** If deleting an obsolete object or rolling back a failed DB commit encounters a Storage error, the API logs a structured `"Orphaned room image cleanup required"` warning (containing `bucket`, `project_id`, `room_id`, `object_path`, never credentials or URLs) rather than falsely claiming deletion succeeded. **Automatic background retry reconciliation remains deferred** until Redis and worker queues are introduced in Phase 3.

---

## 5. Future Privacy, Retention & Frontend Integration Contract

- **Future AI & Retention Policy:** Room photos must never be forwarded to third-party AI APIs without explicit user consent, privacy-notice acknowledgement, verified EXIF removal, and retention/deletion controls. Zero AI calls occur in this API.
- **Frontend Upload Integration Contract (Pending UI Phase):**
  - Endpoint: `POST /api/v1/projects/{project_id}/rooms/{room_id}/image` (`multipart/form-data`, field `file`, `Authorization: Bearer <access_token>`).
  - Client pre-checks recommended for UX only: `JPEG`/`PNG`/`WebP`, `<= 15 MB` (server enforces all validation).
  - Track XHR/fetch upload progress for user feedback without faking AI processing stages.
  - Refresh expired `GET .../image` preview URLs when `expires_in` (`300s`) elapses or `403`/`400` image load occurs.
  - Handle `413` (oversized), `415` (unsupported file type), `422` (corrupt/small/huge dimensions), and `409` (archived project or concurrent update — prompt user refresh).
