# Ruumivo — Development Roadmap

Development follows an **incremental, feature-by-feature** strategy. Each phase builds on the previous phase and must pass its testing checkpoint before moving forward.

## MVP Priorities
1. Secure user accounts and private room photo handling.
2. Reliable AI room redesigns supporting both Indian and international styles.
3. Real furniture discovery with variant customization and live room budget tracking.
4. Responsive, accessible web experience (desktop + mobile web) before mobile app or AR work begins.

---

## Phase 0: Engineering Foundation *(Completed)*
- **Goal:** Establish project rules, product spec, architecture, design system, and roadmap before writing code.
- **Dependencies:** None.
- **Deliverables:** `AGENTS.md`, `README.md`, `docs/PRODUCT_SPEC.md`, `docs/ARCHITECTURE.md`, `docs/ROADMAP.md`, `docs/DESIGN_SYSTEM.md`.
- **Testing / Exit Checkpoint:**
  - All documentation files are consistent with one another.
  - Unresolved architectural decisions are explicitly documented for review.

## Phase 1: Web Scaffold, Design System & Authentication *(In Progress — Auth, Protected Route Architecture & Schema Code Ready; Live DB/Auth Execution Pending)*
- **Goal:** Initialize the Next.js web app, design tokens, initial PostgreSQL/RLS migrations, and Supabase Auth.
- **Dependencies:** Phase 0 + resolution of repo layout and hosting/dev-environment decisions.
- **Deliverables:**
  - **Completed / Prepared:** Next.js (App Router, strict TypeScript), Tailwind CSS v4, ESLint setup in `web/`; design tokens and *Playfair Display* / *Manrope* typography from `docs/DESIGN_SYSTEM.md`; reusable UI primitives (`Button`, `Container`, `Section`, `SectionHeading`, `Card`, `Badge`, `Input`, `BeforeAfterSlider`, `RuumivoWordmark`, `UserAvatar`); the 9-section landing page (`Navbar` through `Footer`); authentication UI screens (`/login`, `/signup`, `/forgot-password`, `/reset-password`) and SSR integration (`web/src/proxy.ts`, `web/src/lib/auth/actions.ts`, `GET /auth/confirm`, `getVerifiedAuthContext`, `LogoutButton`); route classification, protected workspace shell, `/dashboard` overview, and `/settings` profile/preferences/avatar/password management (`web/src/config/routes.ts`, `web/src/config/dashboard-navigation.ts`, `web/src/lib/supabase/guards.ts`, `web/src/lib/dashboard/*`, `web/src/lib/settings/*`, `web/src/lib/validation/{profile,avatar-image}.ts`, `web/src/app/api/settings/avatar/route.ts`, `web/src/components/{dashboard,settings}/*`, `(protected)/layout.tsx`, `(protected)/{dashboard,settings}/{page,loading}.tsx`, `(protected)/error.tsx`, auth-aware `Navbar`, `docs/AUTHENTICATION.md`); Supabase client foundation (`@supabase/supabase-js`, `@supabase/ssr`, `web/.env.example`, `web/src/types/database.ts`, and `web/src/lib/supabase/*`); and versioned PostgreSQL/RLS + private `avatars` Storage SQL migrations (`supabase/migrations/20261210000100_initial_schema.sql`, `20261210000200_rls_and_grants.sql`, `20261211000100_avatars_storage.sql`, `supabase/seed.sql`, `supabase/tests/{rls_verification,avatar_storage_verification}.sql`, `docs/DATABASE_SCHEMA.md`).
  - **Remaining (Pending):** Live Supabase project connection (`.env.local` credentials + `NEXT_PUBLIC_SITE_URL`), installing/linking Supabase CLI to apply `supabase/migrations/*.sql` and regenerate `web/src/types/database.ts`, Supabase Dashboard email template & SMTP configuration, live end-to-end Auth, RLS, Storage, `/dashboard`, and `/settings` database/storage verification execution, email change template activation, full Hindi localization beyond formatting preferences, self-service account deletion workers, full project CRUD & room workspace views (`/projects`, `/studio`, `/saved-designs`), optional Google OAuth, `room-uploads`/`redesign-outputs` buckets, `shadcn/ui` adoption if needed, and interactive application/legal pages (`/styles/*`, `/furniture/*`, `/privacy`, `/terms`).
- **Testing Checkpoint:**
  - `tsc --noEmit`, ESLint, `npm test` security regression assertions, `next build`, HTTP security header manifest, unauthenticated `/dashboard` & `/settings` redirect enforcement, and graceful unconfigured/service-outage handling pass locally (documented in [docs/AUTH_SECURITY_AUDIT.md](./AUTH_SECURITY_AUDIT.md) as **CONDITIONAL PASS**).
  - Migration execution, live RLS & `avatars` Storage isolation verification (`rls_verification.sql`, `avatar_storage_verification.sql`), `supabase gen types typescript`, and live end-to-end Auth/Settings flow verification remain pending Supabase project credentials and applied schema.

## Phase 2: Projects & Secure Room Photo Pipeline
- **Goal:** Enable users to create room projects and securely upload room photos.
- **Dependencies:** Phase 1 (Auth + `profiles`).
- **Deliverables:**
  - `projects` and `room_photos` tables with RLS.
  - Private Supabase Storage bucket + short-TTL signed URL serving.
  - Upload validation (MIME type, size) and EXIF metadata stripping.
  - Responsive Project Dashboard and Room Detail views.
- **Testing Checkpoint:**
  - Unit tests for file validation and EXIF stripping.
  - Integration check confirming uploaded photos are private (unauthenticated URL access fails) and RLS prevents cross-user access.

## Phase 3: FastAPI Backend & AI Room Redesign Engine
- **Goal:** Build the Python AI service and interactive room redesign studio.
- **Dependencies:** Phase 2 (room photos) + resolution of AI provider, background queue, and job-status decisions.
- **Deliverables:**
  - **Foundation Prepared (`api/` + `docker-compose.yml`):** Python 3.12 FastAPI core (`app/main.py`, `app/core/{config,logging,errors,security}.py`, `app/dependencies/{auth,database}.py`, `app/integrations/{supabase,storage,redis}.py`, `app/schemas/{auth,projects,rooms,room_images,jobs}.py`, `app/repositories/{projects,rooms,jobs}.py`, `app/services/{projects,rooms,image_processing,room_images,jobs}.py`, `app/jobs/{lifecycle,registry,dispatcher,worker,demo_cli}.py`, `app/api/v1/endpoints/{auth,health,projects,rooms,room_images,jobs}.py`, `app/middleware/request_id.py`), validated `pydantic-settings` config (`python-multipart`, `Pillow`, `rq`, `redis`), restricted CORS, production docs gating, asymmetric JWKS / optional legacy Auth-server JWT verification, request-scoped RLS Supabase `AsyncClient` + isolated server Storage/CAS/Job client, public `GET /api/v1/health`, dependency probe `GET /api/v1/health/ready`, protected `GET /api/v1/auth/me`, authenticated Project Management APIs (`/api/v1/projects*`), authenticated Room Management APIs (`/api/v1/projects/{project_id}/rooms*`), secure room image upload/preview/replacement/removal endpoints (`/api/v1/projects/{project_id}/rooms/{room_id}/image`), Redis + RQ async job status/cancellation & lease-fenced worker foundation (`/api/v1/jobs/{job_id}*`, loopback `redis:8-alpine` Compose service, `JSONSerializer`), atomic SQL lifecycle/storage/jobs migrations (`20261214000100_safe_project_deletion.sql`, `20261215000100_room_integrity_and_safe_ops.sql`, `20261215000200_room_originals_storage.sql`, `20261217000100_background_jobs.sql`), comprehensive offline + live local Redis/worker verification, [docs/API_AUTHENTICATION.md](./API_AUTHENTICATION.md), [docs/PROJECT_API.md](./PROJECT_API.md), [docs/ROOM_API.md](./ROOM_API.md), [docs/ROOM_IMAGE_API.md](./ROOM_IMAGE_API.md), and [docs/BACKGROUND_JOBS.md](./BACKGROUND_JOBS.md).
  - **AI Engine Architecture, Foundation, Room Understanding, Prompt Engine, Image Generation, Geometry Preservation, Design Persistence, Async APIs & Workflow Orchestration Prepared (PART 12.1–12.8 — `CONDITIONAL PASS`, Production AI & Live DB Disabled):** [docs/AI_ARCHITECTURE.md](./AI_ARCHITECTURE.md), [docs/AI_PROVIDER_EVALUATION.md](./AI_PROVIDER_EVALUATION.md), [docs/AI_COST_ESTIMATION.md](./AI_COST_ESTIMATION.md), [docs/AI_PROVIDER_INTEGRATION.md](./AI_PROVIDER_INTEGRATION.md), [docs/AI_ROOM_UNDERSTANDING.md](./AI_ROOM_UNDERSTANDING.md), [docs/AI_PROMPT_ENGINE.md](./AI_PROMPT_ENGINE.md), [docs/AI_IMAGE_GENERATION.md](./AI_IMAGE_GENERATION.md), [docs/AI_GEOMETRY_PRESERVATION.md](./AI_GEOMETRY_PRESERVATION.md), [docs/AI_DESIGN_PERSISTENCE.md](./AI_DESIGN_PERSISTENCE.md), [docs/AI_GENERATION_API.md](./AI_GENERATION_API.md), and [docs/AI_WORKFLOW_ORCHESTRATION.md](./AI_WORKFLOW_ORCHESTRATION.md), backed by `api/app/ai/` (`providers/`, `room_understanding/`, `prompt_engine/`, `generation/`, `geometry_preservation/`), PostgreSQL + Storage persistence (`supabase/migrations/20261218000100_ai_design_persistence_schema.sql`, `20261218000200_generated_designs_storage.sql`, `api/app/schemas/design_persistence.py`, `api/app/integrations/generated_design_storage.py`, `api/app/repositories/ai_persistence.py`, `api/app/services/design_persistence.py`), and offline tests across `api/tests/`. Live external AI SDK installation, DPDP consent ledger persistence, private storage binary downloader wiring, live real-image calibration (`PART 12.5`–`12.6`), live PostgreSQL/Storage migration execution (`PART 12.7`), and public redesign routes/workers remain **blocked pending provider approval & Supabase readiness**.
  - **AI Room Designer Frontend Prepared (PART 12.9 — `CONDITIONAL PASS`, Live DB/FastAPI/AI Pending):** [docs/AI_ROOM_DESIGNER_FRONTEND.md](./AI_ROOM_DESIGNER_FRONTEND.md), protected `/designer` & `/projects/[projectId]/rooms/[roomId]/designer` routes, 8 CSRF-guarded server-side `/api/designer/*` FastAPI forwarding Route Handlers (`RUUMIVO_API_BASE_URL` server-only), modular `web/src/components/designer/*` UI (photo upload w/ XHR progress, room type PATCH, active style filter/picker, palette, budget, intensity, preserve/replace conflict checks, DPDP consent, idempotent submit, bounded backoff polling, refresh recovery, cancellation modal, private signed design preview, paginated history), shared `web/src/lib/security/same-origin.ts`, and `web/tests/designer.test.mjs` (`16/16` web tests passing offline). Live Supabase/FastAPI E2E verification, browser screenshots, and production AI remain pending.
  - **Before and After Comparison Engine Prepared (PART 12.10 — `CONDITIONAL PASS`, Live DB/Storage & Retention Guard Pending):** [docs/AI_DESIGN_COMPARISON.md](./AI_DESIGN_COMPARISON.md), narrowly scoped FastAPI historical revision endpoints (`GET .../designs/{design_id}/comparison` and `GET .../designs/{design_id}/source-image` enforcing exact `room_image_version_id` matching without Storage RLS weakening or latest-photo substitution), matching Next.js `/api/designer/*` proxies, standalone protected `/projects/[projectId]/rooms/[roomId]/designs/[designId]` page, zero-dependency `DesignComparisonWorkspace` (CSS `clip-path` + Pointer Capture + native `<input type="range">` slider, side-by-side fallback on aspect/orientation mismatch, single-image views, progressive Fullscreen/dialog expanded view, bounded/deduplicated signed-URL refresh, safe geometry category summary), `api/tests/test_design_comparison_api.py` (`11/11` backend tests passing), and `web/tests/comparison.test.mjs` (`19/19` web tests passing).
  - **Multiple AI Design Variations Engine Prepared (PART 12.11 — `CONDITIONAL PASS`, Live DB/Storage, Provider Approval & Spending Auth Pending):** [docs/AI_DESIGN_VARIATIONS.md](./AI_DESIGN_VARIATIONS.md), migration `20261219000200_ai_design_variations.sql` (`design_generation_variations` table, `variation_mode`, `group_status`, widened `1..4` group output bounds, per-variation `ai_provider_operations` uniqueness guard, atomic `service_role` RPCs), deterministic `same_style` directives (`api/app/ai/prompt_engine/variations.py`), sequential variation orchestrator with shared analysis reuse, independent image/geometry validation, partial success & `reconciliation_required` handling, cancellation sync & recovery checkpoints, `VariationConfiguration` + `VariationGallery` integrated with `PART 12.10` comparison, `api/tests/test_design_variations.py`, and `web/tests/variations.test.mjs`.
  - **AI Generation Cost Controls & Quotas Engine Prepared (PART 12.13 — `CONDITIONAL PASS`, Live PostgreSQL Concurrency, Verified Pricing & Admin RBAC Pending):** [docs/AI_COST_CONTROLS_AND_QUOTAS.md](./AI_COST_CONTROLS_AND_QUOTAS.md), migration `20261219000300_ai_cost_controls_and_quotas.sql` (`ai_provider_pricing`, `ai_quota_policies`, `user_ai_entitlements`, `ai_quota_usage`, append-only `ai_credit_accounts`/`ai_credit_ledger`, `ai_spending_reservations`, `ai_global_budget_windows`, `ai_runtime_controls`, `ai_spending_alerts`, `ai_admin_audit_events`), centralized `Decimal`-safe services (`api/app/services/ai_cost_controls.py`), fail-closed `require_ai_admin`, `/api/v1/ai/{quotas,credits,usage}/me`, `/generations/estimate`, `/api/v1/admin/ai-usage`, `QuotaUsageCard`, gated `/admin/ai-usage`, and `api/tests/test_ai_cost_controls.py`. *(Note: `PART 12.12` Design Library & Sharing has not been implemented yet.)*
  - **Comprehensive AI Audit & Production Readiness Assessment Completed (PART 12.14 — `CONDITIONAL PASS`, `NOT READY — REMEDIATION OR VERIFICATION REQUIRED`):** [docs/AI_QUALITY_AUDIT.md](./AI_QUALITY_AUDIT.md), [docs/AI_PRIVACY_SECURITY_AUDIT.md](./AI_PRIVACY_SECURITY_AUDIT.md), [docs/AI_PRODUCTION_READINESS.md](./AI_PRODUCTION_READINESS.md), and [docs/AI_OPERATIONS_RUNBOOK.md](./AI_OPERATIONS_RUNBOOK.md). Fixed `ai_usage.py` silent exception swallowing (`F-AUD-03`), added baseline CSP header in `web/next.config.ts` (`F-AUD-04`), and added `Tab`/`Shift+Tab` focus trap in `ExpandedComparisonDialog` (`F-AUD-05`). Production AI remains disabled until `P0` blockers resolve.
  - **Remaining (Pending):** Preserving superseded `room-originals` objects referenced by historical designs in `RoomImageService.complete_upload()`, live Supabase Auth/PostgREST/Storage/RPC verification against configured project credentials, stakeholder approval of AI provider/DPDP/retention terms, approved AI SDK installation & live PoC geometry validation, full `/projects` creation/management UI, live authenticated E2E testing & browser screenshots, and multiple design variations (`PART 12.11`).
- **Testing Checkpoint:**
  - FastAPI pytest suite (JWT auth rejection/acceptance, job creation, error handling).
  - End-to-end verification of queued -> processing -> completed redesign flow.

## Phase 4: Inspiration Gallery & Furniture Discovery
- **Goal:** Connect redesigns to curated inspiration and real, customizable furniture.
- **Dependencies:** Phase 3 (redesigns) + resolution of furniture catalog source and matching strategy.
- **Deliverables:**
  - **Furniture Catalogue Architecture & Database Schema Prepared (`PART 13.1` — `CONDITIONAL PASS`, Live PostgreSQL/RLS & Admin RBAC Pending):** [docs/FURNITURE_CATALOGUE_ARCHITECTURE.md](./FURNITURE_CATALOGUE_ARCHITECTURE.md), migration `20261219000400_furniture_catalogue_schema.sql` (13 normalized tables, advisory-lock category cycle guard, composite product/variant image FK, typed single-column attributes, `NUMERIC(14,2)` offers w/ URL host allowlist & freshness timestamps, native `tsvector` FTS, column-restricted `SELECT` grants & 6 `SECURITY INVOKER` public views), separate dev seed `supabase/seeds/furniture_taxonomy_seed.sql`, `supabase/tests/furniture_catalogue_verification.sql`, `api/app/schemas/catalogue.py`, and `api/tests/test_catalogue_schemas.py`.
  - **Admin Authentication & RBAC Prepared (`PART 13.2` — `CONDITIONAL PASS`, Live PostgreSQL/RLS & MFA Pending):** [docs/ADMIN_AUTHENTICATION_AND_RBAC.md](./ADMIN_AUTHENTICATION_AND_RBAC.md), migration `20261220000100_admin_rbac_and_audit.sql` (4 protected roles, 31 explicit permissions, `admin_user_roles`, append-only `admin_audit_logs`, one-time bootstrap & advisory-lock last-`SUPER_ADMIN` guard RPCs), FastAPI RBAC dependencies & `/api/v1/admin/*` endpoints (upgrading `require_ai_admin` to `ai.usage.read`), protected Next.js `/admin/login`, `/admin`, `/admin/access-denied`, `/admin/ai-usage`, and offline security tests (`api/tests/test_admin_rbac.py`, `web/tests/admin-rbac.test.mjs`).
  - Curated Inspiration Gallery with Indian/international style and room-type filters + save/bookmark.
  - `products` and `product_variants` schema + initial catalog ingestion.
  - Furniture matching for redesigns, variant customization UI (finish/color/size), and outbound merchant links.
- **Testing Checkpoint:**
  - Filter, bookmark, and variant-selection UI tests.
  - API/matching tests verifying valid product links and variant pricing.

## Phase 5: Budget Management & Project Boards
- **Goal:** Provide live room budget tracking and cost-aware item swapping.
- **Dependencies:** Phase 4 (products & variants).
- **Deliverables:**
  - `board_items` schema and project target-budget tracking.
  - Interactive Room Board with itemized cost breakdown, remaining budget bar, and budget-friendly swap suggestions.
- **Testing Checkpoint:**
  - Unit tests for budget calculation edge cases (currency/totals, variant price changes, over-budget states).
  - Responsive layout check on mobile and desktop viewports.

## Phase 6: Hardening, Accessibility & Web MVP Launch Prep
- **Goal:** Production readiness for the web platform.
- **Dependencies:** Phases 1–5.
- **Deliverables:**
  - WCAG 2.1 AA accessibility audit (keyboard navigation, screen reader labels, contrast).
  - Security audit (RLS policies, storage permissions, rate limiting on AI endpoints).
  - Performance optimization and production deployment.
- **Testing Checkpoint:**
  - Full typecheck, lint, unit/integration suite, and E2E smoke tests passing.

## Future Phases (Post-Web MVP)
- **Phase 7: Mobile App (React Native + Expo):** Shared Supabase/FastAPI backend with mobile-native room capture.
- **Phase 8: AR Visualization:** Real-scale 3D furniture placement in live camera view.
