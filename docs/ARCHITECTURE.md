# Ruumivo — System Architecture

> **Status:** Architecture blueprint for Ruumivo. The `web/` Next.js App Router frontend and Supabase SSR/browser client foundation (`@supabase/supabase-js`, `@supabase/ssr`, `web/src/lib/supabase/*`, `web/src/types/database.ts`, `web/.env.example`) are initialized. Live Supabase connectivity, authentication flows, database migrations/RLS, storage buckets, `api/` (FastAPI), and background workers are **not implemented yet**. Unresolved decisions are explicitly flagged in Section 8.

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
- **Auth Session Handling (Pending):** Cookie-based session-refresh middleware, login/signup flows, and route-protection guards are deferred to the upcoming Supabase Auth phase.

### 2.2 Database (`Supabase PostgreSQL + RLS`)
Core conceptual entities (exact SQL migrations to be authored in Phase 1+):
- `profiles`: User profile metadata and style preferences.
- `projects`: User design projects (title, room type, target budget).
- `room_photos`: Private storage object keys, sanitization status, room metadata.
- `redesign_jobs` & `redesigns`: Async job status (`queued`, `processing`, `completed`, `failed`), chosen theme/style, prompt parameters, and output storage keys.
- `products` & `product_variants`: Furniture catalog items, pricing, dimensions, finishes/colors, and outbound merchant URLs.
- `board_items`: Items added to a project board for budget calculation.
- `inspirations`: Curated Indian and international style references.
- **Authorization:** Strict Row Level Security (`auth.uid() = user_id`) on all user-owned tables.
- **Schema & Type Generation Workflow (Planned):** Author versioned PostgreSQL migrations and RLS policies under `supabase/migrations/` (to be initialized in the schema milestone), then regenerate `web/src/types/database.ts` using `supabase gen types typescript` instead of hand-maintaining production database types.

### 2.3 Backend Services (`FastAPI` / Python)
- Decoupled from Next.js so compute-intensive image processing, AI orchestration, and catalog matching run independently.
- Exposes typed REST endpoints validated with Pydantic and authenticated via Supabase-issued JWTs.

## 3. API Communication
- **Web <-> Supabase:** Direct authenticated queries via Supabase SSR/client SDK for standard CRUD (projects, boards, saved inspirations), protected by RLS.
- **Web <-> FastAPI:** Authenticated JSON/REST calls (via Next.js server/BFF routes or direct HTTPS with `Authorization: Bearer <supabase_jwt>`) for compute operations (image sanitization, triggering AI redesigns, furniture matching).
- **Job Status Updates:** Web client receives async job progress via polling or Supabase Realtime subscriptions on `redesign_jobs` (final mechanism to be confirmed in unresolved decisions).

## 4. AI Processing Pipeline
1. **Input Sanitization:** Validate image format (`JPEG`, `PNG`, `WebP`) and size; strip EXIF/GPS metadata; normalize resolution.
2. **Prompt & Geometry Conditioning:** Combine room type, selected theme (Indian or international from `docs/PRODUCT_SPEC.md`), and structural conditioning (preserving walls, windows, and perspective).
3. **Redesign Generation:** Invoke AI image generation/editing provider to produce redesign concepts.
4. **Post-Processing & Storage:** Store generated images in a private Supabase Storage bucket and record metadata in `redesigns`.
5. **Furniture Detection & Matching:** Extract furniture categories/regions from the redesign and match against `products` / `product_variants` (respecting optional budget constraints).

## 5. Storage & Privacy
- **Private & Purpose-Scoped Buckets (Planned):** `room-uploads` and `redesign-outputs` buckets are strictly private (non-public). Future `profile-avatars` and `furniture-assets` buckets will be separated from private user room imagery with explicit access policies.
- **EXIF Stripping:** All GPS coordinates, device identifiers, and camera metadata are stripped before persistent storage or external AI API transmission.
- **Short-Lived Signed URLs:** Images are served via short-TTL signed URLs generated only after verifying project ownership.
- **Deletion Hygiene:** Deleting a room or project deletes both database rows and underlying storage objects.
- **Secrets Isolation:** `SUPABASE_SERVICE_ROLE_KEY` (or secret API keys) and external AI provider keys live strictly in server-side/backend environment variables and are never placed in `NEXT_PUBLIC_*` variables or imported into browser bundles.

## 6. Background Job Architecture
- AI redesign generation and catalog matching are long-running operations and must not block HTTP request threads.
- **Flow:**
  1. Client requests redesign -> FastAPI validates ownership & creates a `redesign_jobs` row (`queued`).
  2. FastAPI enqueues job payload to a background worker.
  3. Worker executes AI pipeline, updates `redesign_jobs` status (`processing` -> `completed` or `failed`), and writes output references.
  4. Retries with exponential backoff handle transient AI provider failures; dead-letter/error states surface actionable feedback to the user.

## 7. Future Mobile Integration (`React Native + Expo`)
- **Shared Backend Contracts:** Mobile will authenticate with the same Supabase Auth and consume the same FastAPI REST endpoints and PostgreSQL schema.
- **Mobile-Specific Additions:** Native camera capture for room uploads and ARKit/ARCore-compatible 3D model metadata on `product_variants` when AR visualization is introduced.

## 8. Unresolved Architectural Decisions
The following decisions require alignment before scaffolding backend services or production schema migrations:
1. **Repository Layout (Partially Resolved):** `web/` is established at the monorepo root for the Next.js frontend. `api/` and `supabase/` directories will be added at the root as backend and database milestones begin.
2. **AI Image Provider & Geometry Control:** Choice of hosted AI image API vs. self-hosted diffusion/controlnet pipeline.
3. **Background Queue Technology:** Celery + Redis vs. Dramatiq vs. cloud-native task queue (e.g., Cloud Tasks) vs. Postgres-backed worker.
4. **Job Status Delivery:** Short-interval polling vs. Supabase Realtime vs. Server-Sent Events (SSE).
5. **Furniture Catalog Source & Matching:** Seeded curated catalog vs. affiliate/retailer APIs vs. hybrid; matching via `pgvector` visual embeddings vs. structured metadata.
6. **Upload Path:** Client-to-Supabase signed upload (followed by async EXIF strip) vs. FastAPI-proxied upload (synchronous EXIF strip before storage).
7. **Hosting Targets:** Deployment platforms for Next.js, FastAPI, worker/Redis, and Supabase (cloud vs. local CLI for dev).
