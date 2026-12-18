# Ruumivo — System Architecture

> **Status:** Architecture blueprint for Ruumivo. The `web/` Next.js App Router frontend, Supabase SSR/browser client foundation (`@supabase/supabase-js`, `@supabase/ssr`), versioned PostgreSQL/RLS + `avatars` & `room-originals` Storage + project/room integrity SQL migrations (`supabase/migrations/`, `supabase/seed.sql`, `docs/DATABASE_SCHEMA.md`), Supabase SSR authentication, route classification (`web/src/config/routes.ts`), protected `AppShell` (`/dashboard`, `/settings`, `/api/settings/avatar`), security regression tests (`docs/AUTH_SECURITY_AUDIT.md`), and the Python 3.12 FastAPI backend (`api/`, `/api/v1/health`, `/api/v1/auth/me`, `/api/v1/projects*`, `/api/v1/projects/{project_id}/rooms*`, `/api/v1/projects/{project_id}/rooms/{room_id}/image`) are implemented in code. Live Supabase project setup, migration execution, live Auth/DB/Storage/RLS verification, frontend upload UI (`/studio`, `/projects`), AI orchestration, and Redis background workers remain **pending**. Unresolved decisions are explicitly flagged in Section 8.

## 1. Proposed Technology Stack *(Proposed Until Approved)*
- **Web Frontend:** Next.js (App Router), TypeScript (`strict: true`), Tailwind CSS, `shadcn/ui`
- **Platform / Data / Auth / Storage:** Supabase (PostgreSQL with Row Level Security, Supabase Auth, Supabase Storage)
- **Backend / AI Services:** FastAPI (Python) when backend/AI development begins
- **Future Mobile Client:** React Native + Expo (deferred until after Web MVP)

## 2. Frontend, Backend & Database Architecture

```text
+-----------------------------------+      +-----------------------------------+
|      Web Client (Next.js)         |      |   Future Mobile (RN + Expo)       |
|  TypeScript, Tailwind, shadcn/ui  |      |   (Deferred Phase)                |
+-----------------+-----------------+      +-----------------+-----------------+
                  |                                          |
                  +--------------------+---------------------+
                                       |
          +----------------------------+----------------------------+
          |                                                         |
          v                                                         v
+---------+-------------------------+             +-----------------+-----------------+
|   Supabase Platform               |             |   FastAPI Backend (Python)        |
|   - Auth (JWT / Sessions)         |<----------->|   - JWT Verification              |
|   - PostgreSQL + RLS              | Service/JWT |   - Image Validation & EXIF Strip |
|   - Private Storage Buckets       |             |   - AI Redesign Orchestration     |
+-----------------------------------+             |   - Furniture Catalog Matching    |
                                                  +-----------------+-----------------+
                                                                    |
                                                                    v
                                                  +-----------------+-----------------+
                                                  |   Background Worker & Queue       |
                                                  |   - Async Redesign Jobs           |
                                                  |   - External AI & Catalog APIs    |
                                                  +-----------------------------------+
```

### 2.1 Web Frontend (`Next.js` + `TypeScript`)
- **App Router:** Server Components for initial authenticated data fetching and SEO-friendly public pages (inspiration gallery); Client Components for interactive design studio, before/after slider, variant pickers, and budget board.
- **UI Layer:** Tailwind CSS + `shadcn/ui` following `docs/DESIGN_SYSTEM.md`.
- **Supabase Client Foundation (Implemented):**
  - `web/src/lib/supabase/env.ts`: Validates `NEXT_PUBLIC_SUPABASE_URL` and `NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY` lazily via `isSupabaseConfigured()` and `getSupabaseEnv()` so public static/marketing routes render even before credentials exist.
  - `web/src/lib/supabase/client.ts`: `createSupabaseBrowserClient()` built on `createBrowserClient<Database>` (`@supabase/ssr`) for Client Components using only public/publishable keys and RLS-scoped queries.
  - `web/src/lib/supabase/server.ts`: Async `createSupabaseServerClient()` built on `createServerClient<Database>` (`@supabase/ssr`) and Next.js `await cookies()` for Server Components, Server Actions, and Route Handlers. Never imported in Client Components.
  - `web/src/types/database.ts`: Typed `Database` schema contract (currently a strict placeholder until `supabase gen types typescript` runs against live/local migrations).
- **Authentication UI, Route Classification & Protected Studio Workspace (Code Implemented — Live Verification Pending):**
  - Central route registry (`web/src/config/routes.ts`) separating public (`/`), guest-only (`/login`, `/signup`), auth-lifecycle (`/forgot-password`, `/reset-password`, `/auth/confirm`), implemented protected (`/dashboard`, `/settings`, API `/api/settings/*`), and planned protected (`/studio`, `/projects`, `/designer`, `/saved-designs`, `/wishlist`, `/shopping-list`) paths, alongside `web/src/config/dashboard-navigation.ts`.
  - Multi-layer verification via Next.js 16 SSR `web/src/proxy.ts` (`Cache-Control: private, no-store`, session cookie refresh, `401`/`503` JSON for protected APIs), reusable server guards (`web/src/lib/supabase/guards.ts`: `getCurrentUser`, `getCurrentProfile`, `requireUser`, `requireVerifiedProfile`), `(protected)/layout.tsx` (`AppShell`), `(protected)/dashboard/page.tsx` + `getDashboardOverviewData()`, `(protected)/settings/page.tsx` + `getSettingsPageData()` + `web/src/lib/settings/actions.ts`, authenticated avatar upload/removal (`web/src/app/api/settings/avatar/route.ts` with same-origin CSRF and binary JPEG/PNG/WebP inspection), hardened redirect sanitization (`web/src/lib/supabase/redirects.ts`), and auth-aware `Navbar`. See `docs/AUTHENTICATION.md`.
- **Pending Auth & Workspace Execution:** Live end-to-end Supabase Auth, Storage (`avatars`), & authenticated database verification against a configured project, full project/room CRUD (`/projects`, `/studio`), AI design generation tables, email change confirmation templates, full localization beyond `hi-IN` formatting preference, account deletion workers, and production SMTP remain pending.

### 2.2 Database (`Supabase PostgreSQL + RLS`)
Initial foundation tables authored in `supabase/migrations/20261210000100_initial_schema.sql` and secured in `supabase/migrations/20261210000200_rls_and_grants.sql` (execution and live RLS verification pending local/hosted database setup; see `docs/DATABASE_SCHEMA.md` for full columns, constraints, ERD, and RLS matrix):
- `profiles`: Per-user preferences linked 1:1 to `auth.users` (`ON DELETE CASCADE`), auto-provisioned via `public.handle_new_user()`.
- `interior_styles`: Curated Indian, International, and Aesthetic design themes (public `SELECT` when `is_active = true`; dev seed records in `supabase/seed.sql`).
- `projects`: User-owned interior design projects (`draft`, `active`, `archived`) supporting multiple rooms.
- `rooms`: Individual spaces within a project (`living_room`, `bedroom`, etc.), fixed-precision `NUMERIC(12, 2)` budget bounds, private photo object keys, and optional `preferred_style_id`.

- **Furniture Catalogue Foundation Prepared (`PART 13.1` — Migration Execution Pending):** `supabase/migrations/20261219000400_furniture_catalogue_schema.sql` defines the 13 normalized catalogue tables, `SECURITY INVOKER` public views, column-restricted `SELECT` grants, and zero public write access (reusing `interior_styles` and `rooms.room_type`), paired with `api/app/schemas/catalogue.py` and separate dev taxonomy seed `supabase/seeds/furniture_taxonomy_seed.sql`. See [docs/FURNITURE_CATALOGUE_ARCHITECTURE.md](./FURNITURE_CATALOGUE_ARCHITECTURE.md).
- **Planned future entities (not yet created):**
  - `admin RBAC`, `product_recommendations`, `design_to_product_mappings` (`PART 13.2`–`13.12`)
  - `wishlists`, `shopping_lists`, `shopping_list_items`, `budget_estimates` (`board_items`)
  - `administrative_audit_logs`, `subscription_and_credit_records`, `3d_model_assets`
- **Authorization:** Strict Row Level Security (`(SELECT auth.uid()) = user_id` or inherited parent project ownership) paired with least-privilege table/column grants.
- **Schema & Type Generation Workflow:** Versioned forward-only SQL migrations and RLS policies live under `supabase/migrations/`. Once applied to an authorized local or dev Supabase database, regenerate `web/src/types/database.ts` via `supabase gen types typescript` instead of hand-maintaining production database types.

### 2.3 Backend Services (`FastAPI` / Python — Auth, JWT, RLS, Project, Room, Image & Background Jobs Foundation Implemented in `api/`)
- **Current Foundation (`api/`):** Python **3.12** service built with FastAPI, Uvicorn (ASGI), Pydantic v2, `pydantic-settings`, `python-multipart`, `Pillow`, `supabase` (`AsyncClient`), `pyjwt[crypto]`, `httpx`, `rq==3.1.0`, and `redis==8.2.1`. Implements centralized validated configuration (`app/core/config.py`), structured text/JSON logging (`app/core/logging.py`), UUID4 `X-Request-ID` correlation (`app/middleware/request_id.py`), sanitized error envelopes (`app/core/errors.py`), asymmetric JWKS / optional legacy `HS256` verification (`app/core/security.py`), `HTTPBearer` & RLS database dependencies (`app/dependencies/{auth,database}.py`), isolated per-request user & trusted storage/job Supabase clients (`app/integrations/{supabase,storage,redis}.py`), layered Project Management (`app/schemas/projects.py`, `app/repositories/projects.py`, `app/services/projects.py`, `app/api/v1/endpoints/projects.py`), layered Room Management (`app/schemas/rooms.py`, `app/repositories/rooms.py`, `app/services/rooms.py`, `app/api/v1/endpoints/rooms.py`), Room Photograph Validation, EXIF Removal & Storage (`app/schemas/room_images.py`, `app/services/{image_processing,room_images}.py`, `app/api/v1/endpoints/room_images.py`), Redis + RQ Background Job Foundation (`app/jobs/{lifecycle,registry,dispatcher,worker,demo_cli}.py`, `app/jobs/tasks/diagnostic.py`, `app/repositories/jobs.py`, `app/services/jobs.py`, `app/schemas/jobs.py`, `app/api/v1/endpoints/jobs.py`), public `GET /api/v1/health`, dependency probe `GET /api/v1/health/ready`, `GET /api/v1/auth/me`, and `/api/v1/jobs/{job_id}*`. See [api/README.md](../api/README.md), [docs/API_AUTHENTICATION.md](./API_AUTHENTICATION.md), [docs/PROJECT_API.md](./PROJECT_API.md), [docs/ROOM_API.md](./ROOM_API.md), [docs/ROOM_IMAGE_API.md](./ROOM_IMAGE_API.md), and [docs/BACKGROUND_JOBS.md](./BACKGROUND_JOBS.md).
- **Planned Responsibilities:** Decoupled from Next.js so upcoming AI redesign generation and catalog matching tasks register cleanly inside `app/jobs/tasks/` without reworking queue dispatch or durable PostgreSQL tracking.

## 3. API Communication
- **Web <-> Supabase:** Direct authenticated queries via Supabase SSR/client SDK for standard CRUD (projects, boards, saved inspirations), protected by RLS.
- **Web <-> FastAPI:** Authenticated JSON/REST calls carrying the verified Supabase user token in `Authorization: Bearer <access_token>` over HTTPS (enforced by CORS allowlist, `allow_credentials=False`, never in URL query strings) for compute operations (image sanitization, triggering AI redesigns, furniture matching). Frontend-to-backend integration remains deferred until feature APIs are built.
- **Job Status Updates:** Web client receives async job progress via polling or Supabase Realtime subscriptions on `redesign_jobs` (final mechanism to be confirmed in unresolved decisions).

## 4. AI Processing Pipeline (Proposed Specification — Pending Approval)
See [docs/AI_ARCHITECTURE.md](./AI_ARCHITECTURE.md), [docs/AI_PROVIDER_EVALUATION.md](./AI_PROVIDER_EVALUATION.md), and [docs/AI_COST_ESTIMATION.md](./AI_COST_ESTIMATION.md) for the full 8-stage asynchronous pipeline design, PoC protocol, and cost model. High-level stages:
1. **Input Acquisition & Sanitization:** Validate image format (`JPEG`, `PNG`, `WebP`) and size; strip EXIF/GPS metadata; normalize resolution inside private `room-originals` storage.
2. **Structured Vision Analysis (`RoomAnalysisV1`):** Extract room type, immovable architectural constraints, semantic furniture zones, lighting direction, and privacy flags into strict validated JSON (proposed primary: `gemini-2.5-flash` on Vertex AI `asia-south1`).
3. **Deterministic Design & Prompt Composition:** Combine selected catalog style (`public.interior_styles`), optional palette/budget tier guidance, structural lock constraints, and delimiter-isolated `design_notes` without free-form prompt injection.
4. **Geometry-Preserving Image Transformation:** Invoke asynchronous AI image-to-image editing via RQ workers (proposed primary: `gemini-3.1-flash-image`; proposed fallback/co-tested PoC: OpenAI `gpt-image-2.5-flare` / `sunburst`).
5. **Post-Processing, Storage & Delivery:** Re-verify aspect ratios and clean JPEG bytes via Pillow, persist metadata cleanly, upload to private `redesign-outputs`, and serve via short-lived (`300s`) signed URLs.
6. **Furniture Detection & Matching (Deferred to Phase 4):** Extract furniture categories/regions from the approved redesign outputs and match against `products` / `product_variants`.

## 5. Storage & Privacy
- **Private Avatar Storage (`avatars` Bucket — Migration Prepared):** `supabase/migrations/20261211000100_avatars_storage.sql` defines a private (`public = false`) `avatars` bucket capped at 5 MB (`image/jpeg`, `image/png`, `image/webp`) with RLS policies restricting `SELECT`, `INSERT`, and `DELETE` strictly to `{auth.uid()}/{uuid}.{ext}`. Server-side binary validation rejects SVGs/executables, verifies pixel dimensions, swaps DB references safely before removing superseded avatars, and serves short-lived signed URLs (`900s`) without `/_next/image` public caching.
- **Private Room Originals Storage (`room-originals` Bucket — Migration Prepared):** `supabase/migrations/20261215000200_room_originals_storage.sql` defines the private (`public = false`) `room-originals` bucket (`15 MB` max, `image/jpeg` normalized outputs), revokes direct `authenticated` `UPDATE(original_image_path)` and upload/overwrite/delete rights on `room-originals` so uploads flow exclusively through FastAPI streaming limits + Pillow EXIF removal/JPEG normalization (`90` quality, `<= 2048 px`), commits `original_image_path` atomically via `service_role` CAS RPCs, and serves short-TTL signed preview URLs (`300s`). See [docs/ROOM_IMAGE_API.md](./ROOM_IMAGE_API.md).
- **Future Generated & Catalog Buckets (Planned):** `redesign-outputs` and `furniture-assets` buckets remain deferred to Phases 3–4.
- **EXIF Stripping:** All GPS coordinates, device identifiers, and camera metadata are stripped before persistent storage or external AI API transmission.
- **Short-Lived Signed URLs:** Images are served via short-TTL signed URLs generated only after verifying project ownership.
- **Deletion Hygiene:** Deleting a room photo clears the reference and deletes the single storage object safely; deferred reconciliation for rare failed cleanup operations awaits Phase 3 background workers.
- **Secrets Isolation:** `SUPABASE_SECRET_KEY` (server-side FastAPI storage/CAS only) and future AI provider keys live strictly in server-side/backend environment variables and are never placed in `NEXT_PUBLIC_*` variables or imported into browser bundles.

## 6. Background Job Architecture *(Foundation Implemented in `api/app/jobs/` + `public.background_jobs`)*
- AI redesign generation and future batch catalog matching are long-running operations that execute asynchronously in an independent RQ worker process (`python -m app.jobs.worker`), never blocking FastAPI request handlers.
- **Flow (Implemented Foundation — See [docs/BACKGROUND_JOBS.md](./BACKGROUND_JOBS.md)):**
  1. FastAPI validates task allowlist, sanitized payload (free of tokens/signed URLs/secrets), ownership, pending quota, and Redis readiness, then atomically creates a durable row in `public.background_jobs` (`status='queued'`, `enqueue_state='pending_enqueue'`) via `service_role` RPC.
  2. FastAPI dispatches **only the job UUID** onto the environment-isolated RQ queue (`{app_env}-{job_queue_name}`) using `rq.serializers.JSONSerializer` (pickle disabled) and marks `enqueue_state='enqueued'`.
  3. Independent RQ worker claims the attempt with a rotating cryptographic `lease_token` (`running`), extends leases cleanly via progress updates, enforces per-job timeout (`JOB_DEFAULT_TIMEOUT_SECONDS < JOB_LEASE_TTL_SECONDS`) and retry schedules, and transitions atomically to immutable `succeeded`, `failed`, or `cancelled`.
  4. Startup / manual reconciliation (`--recover-only`) reclaims expired worker leases and orphaned `pending_enqueue` records cleanly.
  5. Upcoming AI generation handlers will register into `app/jobs/registry.py` without introducing AI SDKs or frontend UI during the foundation phase.

## 7. Future Mobile Integration (`React Native + Expo`)
- **Shared Backend Contracts:** Mobile will authenticate with the same Supabase Auth and consume the same FastAPI REST endpoints and PostgreSQL schema.
- **Mobile-Specific Additions:** Native camera capture for room uploads and ARKit/ARCore-compatible 3D model metadata on `product_variants` when AR visualization is introduced.

## 8. Unresolved Architectural Decisions
The following decisions require alignment before scaffolding backend services or production schema migrations:
1. **Repository Layout (Resolved for Core Directories):** `web/` (Next.js frontend), `supabase/` (migrations, seeds, verification tests), `api/` (Python FastAPI backend + `api/app/jobs/` independent worker modules), and loopback local `docker-compose.yml` (`redis`) are established in the repository.
2. **AI Image Provider & Geometry Control (Proposed Recommendation — Pending PoC & Approval):** Proposed primary hosted stack on Google Cloud Vertex AI (`gemini-2.5-flash` Vision in `asia-south1` + `gemini-3.1-flash-image` editing) with OpenAI (`gpt-4.1-mini` + `gpt-image-2.5-flare`/`sunburst`) as co-tested PoC fallback, deferring self-hosted GPUs/ControlNet unless Phase A PoC fails geometry gates. See [docs/AI_PROVIDER_EVALUATION.md](./AI_PROVIDER_EVALUATION.md) and [docs/AI_ARCHITECTURE.md](./AI_ARCHITECTURE.md).
3. **Background Queue Technology (Resolved):** Redis (`redis==8.2.1`) + RQ (`rq==3.1.0` with strict `JSONSerializer`, no pickle) backed by PostgreSQL `public.background_jobs` durable state and lease fencing ([docs/BACKGROUND_JOBS.md](./BACKGROUND_JOBS.md)).
4. **Job Status Delivery (Initial Direction Established):** Short-interval bounded polling against `GET /api/v1/jobs/{job_id}` (recommended `1.5s–2s` interval with backoff and visibility pause); Supabase Realtime or Server-Sent Events (SSE) remain deferred unless polling proves insufficient.
5. **Furniture Catalog Source & Matching:** Seeded curated catalog vs. affiliate/retailer APIs vs. hybrid; matching via `pgvector` visual embeddings vs. structured metadata.
6. **Upload Path (Resolved for Room Originals):** FastAPI-proxied multipart upload (`POST /api/v1/projects/{project_id}/rooms/{room_id}/image`) with synchronous Pillow decoding, EXIF stripping, JPEG normalization, private Storage upload (`room-originals`), and atomic `service_role` DB CAS commit ([docs/ROOM_IMAGE_API.md](./ROOM_IMAGE_API.md)).
7. **Hosting Targets:** Deployment platforms for Next.js, FastAPI, worker/Redis, and Supabase (cloud vs. local CLI for dev).
