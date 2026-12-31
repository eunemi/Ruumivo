# Ruumivo

**Ruumivo** is an AI-powered interior design and furniture shopping platform. Users will be able to upload photos of their rooms, generate AI-powered redesign concepts across Indian and international interior styles, discover and customize real shoppable furniture, and manage their room budget—with mobile and AR visualization planned for future phases.

## Current Project Status
> **Phase 1 In Progress (Frontend Design System, Landing Page, Supabase SSR Auth, Protected Dashboard & Account Settings, Initial Schema + Storage/Project/Room/Jobs SQL, & FastAPI Auth/Projects/Rooms/Images/Background Jobs Foundation):** The Next.js App Router frontend in `web/` includes the 9-section landing page, split-screen authentication screens (`/login`, `/signup`, `/forgot-password`, `/reset-password`), real Supabase SSR authentication wiring (`web/src/proxy.ts`, `web/src/lib/auth/actions.ts`, `web/src/app/auth/confirm/route.ts`, `web/src/lib/supabase/guards.ts`, auth-aware `Navbar`), the protected editorial workspace shell (`/dashboard` and `/settings` under `web/src/app/(protected)/`), avatar upload validation & Route Handler (`web/src/app/api/settings/avatar/route.ts`), and versioned PostgreSQL/RLS + private `avatars` & `room-originals` Storage + project/room/background-jobs integrity & CAS RPC migrations (`supabase/migrations/`, `supabase/seed.sql`, `docs/DATABASE_SCHEMA.md`). The Python FastAPI & RQ backend in `api/` (+ loopback `docker-compose.yml` Redis setup) provides typed `pydantic-settings` configuration, strict CORS, `X-Request-ID` structured logging, sanitized errors, asymmetric JWKS / optional legacy Auth-server JWT verification, per-request RLS-scoped Supabase `AsyncClient` + isolated Storage/Job admin access, `GET /api/v1/health`, `GET /api/v1/health/ready`, `GET /api/v1/auth/me`, authenticated Project Management (`/api/v1/projects*`), Room Management (`/api/v1/projects/{project_id}/rooms*`), Room Photograph Upload/Retrieval/Replacement/Deletion (`/api/v1/projects/{project_id}/rooms/{room_id}/image`), and Redis + RQ background job status/cancellation (`GET /api/v1/jobs/{job_id}`, `POST /api/v1/jobs/{job_id}/cancel`, independent worker `python -m app.jobs.worker`, and dev diagnostic CLI `python -m app.jobs.demo_cli`) verified against live local `redis-server` and mocked PostgREST (`119/119` backend checks passing; see [docs/API_AUTHENTICATION.md](./docs/API_AUTHENTICATION.md), [docs/PROJECT_API.md](./docs/PROJECT_API.md), [docs/ROOM_API.md](./docs/ROOM_API.md), [docs/ROOM_IMAGE_API.md](./docs/ROOM_IMAGE_API.md), and [docs/BACKGROUND_JOBS.md](./docs/BACKGROUND_JOBS.md)). Live Supabase project connection, migration execution, live Auth/DB/Storage/RLS runtime verification, frontend room upload & job polling UI (`/studio`, `/projects`), FastAPI AI generation handlers, furniture catalog APIs, and legal pages remain **pending**.

### Implemented Landing Page Structure (`web/src/app/page.tsx`)
1. `Navbar` (`web/src/components/layout/navbar.tsx`) — sticky header, section anchor links (`#home`, `#explore-styles`, `#how-it-works`, `#furniture`, `#transformations`), accessible mobile drawer (`Escape` + selection close), live `Log In` link (`/login`), and pending `Design My Room` CTA (`/studio`).
2. `HeroSection` (`#home`) — 45/55 editorial intro with interactive `BeforeAfterSlider` (pointer, touch, and `role="slider"` keyboard support).
3. `InteriorStylesSection` (`#explore-styles`) — 6 curated Indian and international `StyleCard` previews with `"Explore All Styles"` pending CTA.
4. `HowItWorksSection` (`#how-it-works`) — 3 illustrative non-interactive workflow previews (`RoomUploadPreview`, `StyleSelectionPreview`, `RoomTransformationPreview`) and `"Start Designing"` pending CTA.
5. `TransformationGallerySection` (`#transformations`) — 4 geometry-matched conceptual room pairs with client-side category filtering (`TransformationFilters`) and independent `BeforeAfterSlider` cards.
6. `ShopYourDesignSection` (`#furniture`) — interactive room scene with 3 percentage-positioned `FurnitureHotspot` popovers, highlighted `FurnitureProductCard` items, temporary client-only wishlist preview toggle, and dynamic INR `Featured Products Estimate` (`₹45,797`).
7. `PersonalizedFeaturesSection` (`#features`) — 4 planned capability `FeatureCard` blocks.
8. `FinalCTASection` (`#start-designing`) — split deep-olive editorial CTA and sunlit interior visual.
9. `Footer` (`web/src/components/layout/footer.tsx`) — brand summary, active Explore section anchors, and clearly labeled pending Company, Legal, and Social items.

### Authentication Routes, Protected Checkpoint & Launch Blockers
- **Authentication & lifecycle routes (`noindex`):** `/login`, `/signup`, `/forgot-password`, `/reset-password` under `web/src/app/(auth)/`, `GET /auth/confirm` (`web/src/app/auth/confirm/route.ts`) for `verifyOtp` / PKCE verification, and `web/src/proxy.ts` for Next.js 16 SSR cookie refresh.
- **Protected studio dashboard & account settings (`noindex`, dynamic):** `/dashboard` and `/settings` under `web/src/app/(protected)/` wrap verified users in the responsive `AppShell` (`AppSidebar`, sticky `AppTopbar` with `AccountMenu`, and accessible `MobileAppNavigation`). `/dashboard` renders the `DashboardContent` editorial workspace (`DashboardWelcomeSection`, `StartDesigningCard`, RLS-backed `DashboardMetrics` & `MyProjectsSection`, prepared `RecentAndSavedDesigns`, and `InspirationSection`) backed by `getDashboardOverviewData()` (`web/src/lib/dashboard/data.ts`), `dashboard/loading.tsx`, and `(protected)/error.tsx`. `/settings` provides profile editing (`full_name`), private JPEG/PNG/WebP avatar uploads up to 5 MB (`/api/settings/avatar` + `supabase/migrations/20261211000100_avatars_storage.sql`), currency (`INR`, `USD`, `EUR`, `GBP`) and locale (`en-IN`, `en-US`, `en-GB`, `hi-IN` formatting preference) controls, current-password-verified password rotation (`changePasswordAction`), and read-only email / privacy lifecycle disclosures. Pending workspace sub-routes (`/studio`, `/projects`, `/saved-designs`, `/wishlist`, `/shopping-list`, `/faq`) are cleanly labeled `Soon` / `Pending`.
- **Server Actions & Auth-Aware Navbar:** `signUpAction`, `signInAction`, `requestPasswordResetAction`, `updatePasswordAction`, and POST `signOutAction` in `web/src/lib/auth/actions.ts`, plus profile/preferences/password settings actions in `web/src/lib/settings/actions.ts`, reflected in `Navbar` (`Log In` for guests; signed avatar pill linking to `/settings`, `Dashboard`, and `Sign Out` when authenticated). See [docs/AUTHENTICATION.md](./docs/AUTHENTICATION.md).
- **Pending routes:** `/studio` (`Design My Room` / `Start Designing`), `/projects`, `/designer`, `/saved-designs`, `/wishlist`, `/shopping-list`, `/styles/*`, `/transformations/*`, `/furniture/*`, `/about`, `/contact`, `/faq`, `/privacy`, `/terms`.
- **Remaining launch blockers:** Live Supabase credentials (`web/.env.local` with `NEXT_PUBLIC_SITE_URL`), applying `supabase/migrations/`, configuring Supabase SSR email templates & production SMTP, optional Google OAuth decision, and `/privacy` + `/terms` legal policy pages.
- **Illustrative & temporary elements:** Product items, INR prices (`₹32,999`, `₹8,499`, `₹4,299`), and `RuumivoWordmark` are temporary demonstration assets; no verified retail inventory, user accounts, or legal policies exist yet.
- **Image assets:** Local `4:3` and `1:1` JPEGs under `web/public/images/` were generated via the project's image-generation workflow and served via Next.js `<Image>` optimization (awaiting final Google Stitch / brand photography and approved logo/favicon assets).
- **Production launch requirements:** Approved domain (`metadataBase`, canonical URLs, `sitemap.xml`, `robots.txt`, `ALLOW_INDEXING=true`), approved favicon/logo asset, Supabase Auth + RLS, FastAPI AI pipeline, and legal pages.

## Planned Core Capabilities (Web MVP)
- **Private Room Photo Pipeline:** Secure room photo uploads with validation, EXIF metadata stripping, private storage, and short-lived signed URLs.
- **AI Room Redesign Studio:** Room-structure-preserving redesign concepts across curated Indian and international themes with interactive before/after comparison.
- **Curated Inspiration Gallery:** Filterable room and style inspiration with save/bookmark support.
- **Real Furniture Discovery & Customization:** Catalog-matched furniture and decor items with variant selection (finish, fabric, color, size) and outbound merchant links.
- **Room Budget Tracker:** Itemized project board with live spend vs. target budget tracking and budget-friendly item swaps.

### Supported Interior Style Themes (Planned)
- **Indian Styles:** Indian Contemporary, Heritage / Chettinad Inspired, Artisanal Minimal (Jaipur / Craft-Forward), Tropical Modern (Kerala / Goan)
- **International Styles:** Japandi, Scandinavian, Mid-Century Modern, Minimalist Luxury, Industrial Loft

## Proposed Technology Stack *(Proposed Until Approved)*
- **Web Frontend (First Target):** Next.js (App Router), TypeScript (`strict: true`), Tailwind CSS, `shadcn/ui`
- **Database, Auth & Storage:** Supabase (PostgreSQL with RLS, Auth, Private Storage)
- **Backend / AI Services:** FastAPI (Python) when backend development begins
- **Future Mobile & AR:** React Native + Expo (deferred until after Web MVP)

## Development Roadmap Overview
- **Phase 0 (Completed):** Engineering foundation, product spec, architecture, design system, and roadmap
- **Phases 1–6 (Web MVP — Phase 1 In Progress):** Web scaffold, landing page & Supabase client foundation → Auth & RLS → Private room photo pipeline → FastAPI & AI redesign engine → Inspiration gallery & furniture discovery → Room budget boards → Hardening & launch prep
- **Future Phases:** Mobile app (React Native + Expo) and AR furniture visualization

## Repository Structure
```text
.
├── .gitignore              # Environment, Node.js, Next.js, and OS ignores
├── AGENTS.md               # Engineering standards, security rules, and AI-agent workflow
├── docker-compose.yml      # Loopback-only local Redis 8 service (127.0.0.1:6379, AOF + noeviction)
├── README.md               # Project overview, landing status, and setup
├── docs/
│   ├── PRODUCT_SPEC.md     # Product vision, user journey, theme system, and MVP scope
│   ├── ARCHITECTURE.md     # Proposed architecture, AI pipeline, privacy, and open decisions
│   ├── BACKGROUND_JOBS.md  # Redis + RQ worker architecture, lease fencing, idempotency & recovery guide
│   ├── DATABASE_SCHEMA.md  # Initial PostgreSQL schema, ERD, RLS matrix, and migration workflow
│   ├── ROADMAP.md          # Sequential phases, dependencies, and testing checkpoints
│   └── DESIGN_SYSTEM.md    # Visual identity, palette, typography, and WCAG 2.2 AA rules
├── supabase/               # Version-controlled PostgreSQL schema, RLS, seed, and verification SQL
│   ├── migrations/         # Ordered forward-only DDL & RLS/grant migrations
│   ├── tests/              # Transactional RLS & constraint verification SQL script
│   └── seed.sql            # Deterministic development seed data for interior_styles
├── api/                    # Python 3.12 FastAPI + RQ backend (`/api/v1/health*`, `/auth/me`, `/projects*`, `.../rooms*`, `.../image`, `/jobs*`)
│   ├── pyproject.toml      # Runtime deps (fastapi, pydantic, pydantic-settings, uvicorn, python-multipart, pillow, supabase, pyjwt, httpx, rq, redis)
│   ├── .env.example        # Documented app, CORS, Supabase Auth/JWT, storage & Redis job placeholders
│   ├── README.md           # Setup, env precedence, JWT/RLS/Project/Room/Image/Job API policies & test guide
│   ├── app/                # FastAPI factory, core, dependencies, integrations, jobs, repositories, services, schemas, /api/v1
│   └── tests/              # Isolated + live local Redis stdlib unittest suite (config, CORS, auth, RLS, projects, rooms, images, jobs & worker)
└── web/                    # Next.js App Router frontend (TypeScript strict, Tailwind CSS v4)
    ├── .env.example        # Public Supabase environment variable placeholders
    ├── public/images/      # Local hero, styles, transformations, furniture, and CTA imagery
    └── src/
        ├── app/            # Layout, global design tokens, and modular landing page
        ├── components/     # Reusable UI primitives, brand wordmark, layout, and landing sections
        ├── config/         # Shared navigation and pending route configuration
        ├── data/           # Typed static datasets (styles, workflow, transformations, furniture, features)
        ├── lib/            # Class merging, en-IN currency helpers, and supabase/{env,client,server}.ts
        └── types/          # Strict TypeScript domain models and Database contract (database.ts)
```

## Documentation
- [AGENTS.md](./AGENTS.md) — Engineering standards, security rules, and AI-agent workflow
- [docs/PRODUCT_SPEC.md](./docs/PRODUCT_SPEC.md) — Product vision, user journey, Indian & international theme system, and MVP scope
- [docs/ARCHITECTURE.md](./docs/ARCHITECTURE.md) — Proposed architecture, AI pipeline, storage/privacy, background jobs, and open decisions
- [docs/API_AUTHENTICATION.md](./docs/API_AUTHENTICATION.md) — FastAPI Supabase JWT verification, JWKS caching, RLS database access, and error contract
- [docs/PROJECT_API.md](./docs/PROJECT_API.md) — Project Management REST endpoints, lifecycle transitions, search/pagination, and atomic safe deletion
- [docs/ROOM_API.md](./docs/ROOM_API.md) — Room Management REST endpoints, Decimal budgets, active style validation, archived protection, and atomic safe deletion
- [docs/ROOM_IMAGE_API.md](./docs/ROOM_IMAGE_API.md) — Private `room-originals` storage architecture, Pillow EXIF removal & normalization, signed URLs, CAS concurrency & frontend contract
- [docs/BACKGROUND_JOBS.md](./docs/BACKGROUND_JOBS.md) — Redis + RQ worker stack, `public.background_jobs` durable state & RLS, lease fencing, idempotency, recovery & polling contract
- [docs/BACKEND_QUALITY_GATE_AUDIT.md](./docs/BACKEND_QUALITY_GATE_AUDIT.md) — Pre-AI quality gate audit covering config, JWT, RLS, storage, image security, worker reliability, benchmarks, and remediations
- [docs/AI_ARCHITECTURE.md](./docs/AI_ARCHITECTURE.md) — Proposed AI Room Redesign Engine architecture, decoupled provider interfaces, `RoomAnalysisV1`, prompt defense, geometry preservation, and DPDP Act 2023 governance
- [docs/AI_PROVIDER_EVALUATION.md](./docs/AI_PROVIDER_EVALUATION.md) — Official AI provider lifecycle & pricing matrix (`2026-12-17`), weighted rubrics, and controlled PoC plan
- [docs/AI_COST_ESTIMATION.md](./docs/AI_COST_ESTIMATION.md) — AI & storage unit economics (`100`–`100k` rooms/mo in USD & INR) and spend-protection guardrails
- [docs/AI_PROVIDER_INTEGRATION.md](./docs/AI_PROVIDER_INTEGRATION.md) — Provider-independent AI foundation (`api/app/ai/`), centralized `AI_*` settings, SSRF/EXIF media boundaries, errors, retries, usage contracts, and test verification
- [docs/AI_ROOM_UNDERSTANDING.md](./docs/AI_ROOM_UNDERSTANDING.md) — Vision AI room understanding schemas (`v1.0.0`), authorization/consent/hash checks, Pillow color sampling, preservation rules, synthetic fixtures, and limitations
- [docs/AI_PROMPT_ENGINE.md](./docs/AI_PROMPT_ENGINE.md) — Deterministic Interior Design Prompt Engine (`interior-v1.0.0`), 24 seeded style profiles, 7-tier conflict resolution, provider formatting, injection defense, and tests
- [docs/AI_IMAGE_GENERATION.md](./docs/AI_IMAGE_GENERATION.md) — Internal AI image-to-image generation pipeline (`api/app/ai/generation/`), preflight & spending gates, non-cropping reference prep, EXIF/SSRF/quality validation, temp cleanup, and PoC readiness gates
- [docs/AI_GEOMETRY_PRESERVATION.md](./docs/AI_GEOMETRY_PRESERVATION.md) — Room Geometry Preservation & Structural Consistency Engine (`api/app/ai/geometry_preservation/`), 1-to-1 structural matching, occlusion vs removal, deviation/acceptance policy, mask/multimodal contracts, and 2D limits
- [docs/AI_DESIGN_PERSISTENCE.md](./docs/AI_DESIGN_PERSISTENCE.md) — Generated Design Database & Private Storage Foundation (`20261218000100`–`20261218000200` SQL migrations, `room_image_versions`, `room_analyses`, `design_generation_requests`, `generated_designs`, `geometry_evaluations`, `ai_usage_records`, `generated-designs` private Storage, signed retrieval, two-phase deletion & reconciliation)
- [docs/AI_GENERATION_API.md](./docs/AI_GENERATION_API.md) — Authenticated asynchronous generation submission, status, history, cancellation, and design retrieval/signed URL APIs (`PART 12.8`)
- [docs/AI_WORKFLOW_ORCHESTRATION.md](./docs/AI_WORKFLOW_ORCHESTRATION.md) — Background AI workflow orchestration, Redis/RQ outbox recovery, durable spending ceilings, provider operation tracking, and security controls (`PART 12.8`)
- [docs/AI_ROOM_DESIGNER_FRONTEND.md](./docs/AI_ROOM_DESIGNER_FRONTEND.md) — Protected AI Room Designer frontend (`/designer`, `/projects/[projectId]/rooms/[roomId]/designer`), `/api/designer/*` forwarding proxy, consent, idempotency, polling, recovery, and offline verification (`PART 12.9`)
- [docs/AI_DESIGN_COMPARISON.md](./docs/AI_DESIGN_COMPARISON.md) — Before and After Comparison Engine (`PART 12.10`): immutable source revision matching, `/comparison` & `/source-image` endpoints, interactive slider, alignment checks, side-by-side/single/expanded viewing, and bounded signed-URL recovery
- [docs/AI_DESIGN_VARIATIONS.md](./docs/AI_DESIGN_VARIATIONS.md) — Multiple AI Design Variations Engine (`PART 12.11`): `single`, `same_style`, and `different_styles` modes (up to 4 server-capped sequential variations), shared room analysis reuse, per-variation billing guards, partial success lifecycle, and responsive variation gallery
- [docs/AI_COST_CONTROLS_AND_QUOTAS.md](./docs/AI_COST_CONTROLS_AND_QUOTAS.md) — AI Generation Cost Controls & Quotas Engine (`PART 12.13`): `Decimal`-safe pricing registry, UTC quotas, append-only credit ledger, spending reservations, reconciliation, rate limiting, emergency shutdown, user usage APIs, and fail-closed admin monitoring shell
- [docs/AI_QUALITY_AUDIT.md](./docs/AI_QUALITY_AUDIT.md), [docs/AI_PRIVACY_SECURITY_AUDIT.md](./docs/AI_PRIVACY_SECURITY_AUDIT.md), [docs/AI_PRODUCTION_READINESS.md](./docs/AI_PRODUCTION_READINESS.md), and [docs/AI_OPERATIONS_RUNBOOK.md](./docs/AI_OPERATIONS_RUNBOOK.md) — Comprehensive AI Quality, Privacy, Security, Production Readiness Audit & Operations Runbook (`PART 12.14`)
- [docs/FURNITURE_CATALOGUE_ARCHITECTURE.md](./docs/FURNITURE_CATALOGUE_ARCHITECTURE.md) — Furniture Catalogue Architecture & Database Schema (`PART 13.1`): 13 normalized tables, category hierarchy cycle guard, variants (`mm`/`grams`), typed attributes, rights-gated images, retailer offers & freshness, native PostgreSQL FTS, column-restricted RLS views, and Pydantic contracts
- [docs/ADMIN_AUTHENTICATION_AND_RBAC.md](./docs/ADMIN_AUTHENTICATION_AND_RBAC.md) — Admin Authentication & RBAC (`PART 13.2`): 4 protected roles, 31 granular permissions, append-only `admin_audit_logs`, one-time bootstrap, last-`SUPER_ADMIN` guard, FastAPI `aal2` step-up dependencies, `/api/v1/admin/*`, AI monitoring integration, and protected Next.js `/admin` route foundation
- [docs/FURNITURE_CATEGORY_MANAGEMENT.md](./docs/FURNITURE_CATEGORY_MANAGEMENT.md) — Furniture Category & Subcategory Management (`PART 13.4`): depth `<= 3` subtree guard, effective ancestor RLS visibility, atomic audited RPCs, `/api/v1/admin/categories*`, protected `/admin/categories` UI, and separate 2-level taxonomy proposal seed
- [docs/FURNITURE_PRODUCT_MANAGEMENT.md](./docs/FURNITURE_PRODUCT_MANAGEMENT.md) — Furniture Product CRUD & Management (`PART 13.5`): canonical product & variant CRUD, classifications, `pub-policy-v1.0.0` readiness, published integrity locks, disabled permanent delete, `/api/v1/admin/products*`, and protected `/admin/products*` UI
- [docs/FURNITURE_MEDIA_MANAGEMENT.md](./docs/FURNITURE_MEDIA_MANAGEMENT.md) — Product Images & Media Management (`PART 13.6`): private `catalogue-media` bucket, Pillow WebP derivatives, rights gating (`approve_rights` disabled), `/api/v1/admin/media`, restricted public delivery, product gallery & category image dialogs
- [docs/FURNITURE_ATTRIBUTES_PRICING_AND_AVAILABILITY.md](./docs/FURNITURE_ATTRIBUTES_PRICING_AND_AVAILABILITY.md) — Product Attributes, Pricing & Availability (`PART 13.7`): dynamic typed attributes with inheritance, `Decimal` discounts, `24h`/`12h` freshness, append-only offer observations, `/admin/attributes` & `/admin/offers`
- [docs/FURNITURE_BRAND_AND_RETAILER_MANAGEMENT.md](./docs/FURNITURE_BRAND_AND_RETAILER_MANAGEMENT.md) — Brand & Retailer Management (`PART 13.8`): `furniture_retailer_domains`, `RetailerUrlValidator`, `5 MB` logo pipeline, disabled delete/approval gates, `/admin/brands*` & `/admin/retailers*`
- [docs/PUBLIC_FURNITURE_CATALOGUE.md](./docs/PUBLIC_FURNITURE_CATALOGUE.md) — Public Furniture Catalogue (`PART 13.9`): read-only `/api/v1/catalogue/*` endpoints, anonymous `/furniture*` App Router pages, product preview modal, budget/room/style/brand discovery, signed-URL delivery, and SEO (`robots.ts` / `sitemap.ts`)
- [docs/FURNITURE_PRODUCT_DETAILS_AND_SEARCH.md](./docs/FURNITURE_PRODUCT_DETAILS_AND_SEARCH.md) — Product Details, Search & Advanced Filters (`PART 13.10`): maintained `tsvector` search docs migration, variant-aware & offer-aware search/facets, PDP `/furniture/product/[slug]`, `/furniture/search`, accessible combobox/gallery/drawer, and safe JSON-LD
- [docs/FURNITURE_BULK_IMPORT_AND_VALIDATION.md](./docs/FURNITURE_BULK_IMPORT_AND_VALIDATION.md) — Bulk Product Import & Validation (`PART 13.11`): private `catalogue-imports` bucket, staging tables, hardened stdlib CSV/XLSX parser & templates, dry-run snapshots, dependency-aware draft-only executor, `/api/v1/admin/imports*`, and `/admin/import*` UI
- [docs/AI_FURNITURE_RECOGNITION.md](./docs/AI_FURNITURE_RECOGNITION.md) — AI Furniture Recognition (`PART 13.12`): fail-closed vision contracts, normalization, owner-RLS persistence, `recognize_design_furniture` worker task, and provider/evaluation status
- [docs/FURNITURE_CATALOGUE_MATCHING.md](./docs/FURNITURE_CATALOGUE_MATCHING.md) — Furniture Catalogue Matching (`PART 13.12`): deterministic attribute-based matching/ranking, separate evidence coverage, disabled `VisualSimilarityService`/`pgvector` boundary, `/api/v1/designs/{design_id}/*`, and `<DiscoverFurnitureSection />`
- [docs/AI_FURNITURE_RECOMMENDATIONS_AND_HOTSPOTS.md](./docs/AI_FURNITURE_RECOMMENDATIONS_AND_HOTSPOTS.md) — Product Recommendations & Interactive Hotspots (`PART 13.13`): `Shop Your Design`, `object-contain` hotspot projection, multi-view ranking, server-side `Decimal` furnishing summary, and accessibility/privacy safeguards
- [docs/CATALOGUE_QUALITY_AUDIT.md](./docs/CATALOGUE_QUALITY_AUDIT.md) / [docs/CATALOGUE_SECURITY_AUDIT.md](./docs/CATALOGUE_SECURITY_AUDIT.md) / [docs/CATALOGUE_INTEGRATION_TEST_REPORT.md](./docs/CATALOGUE_INTEGRATION_TEST_REPORT.md) / [docs/CATALOGUE_PRODUCTION_READINESS.md](./docs/CATALOGUE_PRODUCTION_READINESS.md) — Catalogue Audit (`PART 13.14`): 13-module status, defect register (`CAT-AUD-001`–`006`), security/RBAC/URL/dependency audit, synthetic benchmarks, and `CONDITIONAL PASS` readiness assessment
- [docs/ROOM_CUSTOMIZATION_ARCHITECTURE.md](./docs/ROOM_CUSTOMIZATION_ARCHITECTURE.md) / [docs/DESIGN_REVISION_ARCHITECTURE.md](./docs/DESIGN_REVISION_ARCHITECTURE.md) / [docs/ROOM_CUSTOMIZATION_API.md](./docs/ROOM_CUSTOMIZATION_API.md) — Room Customization Foundation (`PART 14.1`): `customization_sessions`, immutable branching `design_revisions`, typed edit contracts, all-disabled capability registry, session/revision APIs, and protected `/customize` route
- [docs/INTERACTIVE_FURNITURE_SELECTION.md](./docs/INTERACTIVE_FURNITURE_SELECTION.md) — Interactive Furniture Selection (`PART 14.2`): bounding-box overlays, manual rectangular selection, keyboard nudge/resize, catalogue replacement picker, `FurnitureSelectionContext`, and validation endpoint
- [docs/AI_FURNITURE_REPLACEMENT.md](./docs/AI_FURNITURE_REPLACEMENT.md) / [docs/FURNITURE_REPLACEMENT_QUALITY_EVALUATION.md](./docs/FURNITURE_REPLACEMENT_QUALITY_EVALUATION.md) — AI Furniture Replacement Engine (`PART 14.3`): rectangular Pillow masks, injection-safe prompt builder, separate AI-processing rights check, zero-auto-retry orchestrator, `/edits*` APIs, and fail-closed UI workflow
- [docs/AI_FURNITURE_ADDITION.md](./docs/AI_FURNITURE_ADDITION.md) / [docs/AI_FURNITURE_REMOVAL.md](./docs/AI_FURNITURE_REMOVAL.md) / [docs/FURNITURE_EDIT_QUALITY_EVALUATION.md](./docs/FURNITURE_EDIT_QUALITY_EVALUATION.md) — AI Furniture Addition & Removal (`PART 14.4`): placement guide warnings, protected-element removal blocking, background reconstruction disclosure, provider intent recording, `"edit_room_furniture"` worker task, and tabbed workspace UI
- [docs/AI_FURNITURE_APPEARANCE_CUSTOMIZATION.md](./docs/AI_FURNITURE_APPEARANCE_CUSTOMIZATION.md) / [docs/FURNITURE_MATERIAL_COMPATIBILITY.md](./docs/FURNITURE_MATERIAL_COMPATIBILITY.md) — AI Furniture Color, Material, Texture & Finish Customization (`PART 14.5`): discriminated appearance requests, `change_texture` migration, compatibility rules, `"customize_furniture_appearance"` worker task, illustrative swatches, and fail-closed UI panels
- [docs/DESIGN_REVISION_HISTORY.md](./docs/DESIGN_REVISION_HISTORY.md) / [docs/UNDO_REDO_AND_REVISION_BRANCHING.md](./docs/UNDO_REDO_AND_REVISION_BRANCHING.md) — Design Revision History, Undo/Redo, Branching & Restoration (`PART 14.6`): transactional OCC navigation RPC, bounded DAG tree, active-path redo, restoration dialog, and `PART 12.10` comparison reuse
- [docs/ROOM_BUDGET_PLANNER.md](./docs/ROOM_BUDGET_PLANNER.md) / [docs/BUDGET_CALCULATION_AND_PRICING_POLICY.md](./docs/BUDGET_CALCULATION_AND_PRICING_POLICY.md) — Intelligent Room Budget Planner (`PART 14.7`): `NUMERIC(14,2)` / `Decimal` budget math, category allocations, contingency reserve, two-step price refresh, 13 endpoints, and protected `/budget` workspace
- [docs/BUDGET_BASED_FURNITURE_ALTERNATIVES.md](./docs/BUDGET_BASED_FURNITURE_ALTERNATIVES.md) / [docs/BUDGET_OPTIMIZATION_ENGINE.md](./docs/BUDGET_OPTIMIZATION_ENGINE.md) — Budget-Based Furniture Alternatives & Optimization (`PART 14.8`): deterministic ranking policy (`budget-alt-v1.0.0`), variant-scoped compatibility, replacement savings math, greedy read-only room optimization (`budget-opt-v1.0.0`), `is_locked` migration, 5 endpoints, 5 CSRF proxies, and 7 accessible UI components
- [docs/FURNITURE_WISHLIST_SYSTEM.md](./docs/FURNITURE_WISHLIST_SYSTEM.md) / [docs/WISHLIST_PRICE_TRACKING_AND_BUDGET_INTEGRATION.md](./docs/WISHLIST_PRICE_TRACKING_AND_BUDGET_INTEGRATION.md) — Furniture Wishlist & Favorites (`PART 14.9`): default Favorites + custom collections, nullable-safe variant uniqueness, same-basis Decimal price tracking, safe unavailable states, budget integration, 14 endpoints, protected `/wishlist*` routes, 9 CSRF proxies, and reusable `<WishlistButton />` integration
- [docs/ROOM_SHOPPING_LIST_SYSTEM.md](./docs/ROOM_SHOPPING_LIST_SYSTEM.md) / [docs/SHOPPING_LIST_PURCHASE_TRACKING.md](./docs/SHOPPING_LIST_PURCHASE_TRACKING.md) / [docs/SHOPPING_LIST_BUDGET_INTEGRATION.md](./docs/SHOPPING_LIST_BUDGET_INTEGRATION.md) — Room-Based Shopping List (`PART 14.10`): partial-purchase budget extension, authoritative purchase ledger, quantity-based completion, verified outbound links, single-source-of-truth budget sync, 17 endpoints, `/shopping-list*` routes, 13 CSRF proxy route files, and 11 UI components
- [docs/RETAILER_PRICE_COMPARISON.md](./docs/RETAILER_PRICE_COMPARISON.md) / [docs/RETAILER_OFFER_COMPARABILITY_POLICY.md](./docs/RETAILER_OFFER_COMPARABILITY_POLICY.md) / [docs/PRICE_HISTORY_AND_SAVINGS_CALCULATIONS.md](./docs/PRICE_HISTORY_AND_SAVINGS_CALCULATIONS.md) — Smart Retailer Price Comparison Engine (`PART 14.11`): nullable comparability/charge migration, 6 Decimal services, real `furniture_offer_observations` history, two-step offer switching preserving partial purchases, 6 endpoints, 6 Next.js proxies, 8 UI components, and PDP integration
- [docs/DESIGN_TO_SHOP_INTEGRATION.md](./docs/DESIGN_TO_SHOP_INTEGRATION.md) — Complete Design-to-Shop Integration: read-only `GET /api/v1/projects/{project_id}/rooms/{room_id}/workspace-summary`, unified protected `/projects/[projectId]/rooms/[roomId]` workspace (`10` modular components), revision-drift safety, partial-failure isolation, honest `PART 14.12` not-implemented notice, and offline Scenarios A–F tests
- [docs/AUTHENTICATION.md](./docs/AUTHENTICATION.md) — Supabase SSR auth flows, proxy cookie refresh, recovery verification, and dashboard settings
- [docs/AUTH_SECURITY_AUDIT.md](./docs/AUTH_SECURITY_AUDIT.md) — Security audit findings, hardening fixes, acceptance checklist, and launch blockers
- [docs/DATABASE_SCHEMA.md](./docs/DATABASE_SCHEMA.md) — Initial PostgreSQL schema, ERD, foreign key behavior, RLS policy matrix, and migration instructions
- [docs/ROADMAP.md](./docs/ROADMAP.md) — Sequential phases, dependencies, MVP priorities, and testing checkpoints
- [docs/DESIGN_SYSTEM.md](./docs/DESIGN_SYSTEM.md) — Visual identity, color palette, typography, components, and accessibility rules

## Setup Instructions (Frontend & Supabase Foundation)
```bash
cd web
npm install
cp .env.example .env.local   # Optional for the static landing page; required once connecting Supabase
npm run dev                  # Starts local development server at http://localhost:3000
npm run typecheck            # TypeScript strict check (tsc --noEmit)
npm run lint                 # ESLint check
npm test                     # Security regression suite (routes, redirects, validation, avatar inspection)
npm run build                # Production build
```

### Supabase Client Architecture (`web/`)
- **Dependencies:** `@supabase/supabase-js` and `@supabase/ssr`.
- **Browser client (`web/src/lib/supabase/client.ts`):** `createSupabaseBrowserClient()` wraps `createBrowserClient<Database>` for Client Components using only public/publishable keys and RLS-scoped access.
- **Server client (`web/src/lib/supabase/server.ts`):** Async `createSupabaseServerClient()` wraps `createServerClient<Database>` with Next.js `cookies()` for Server Components, Server Actions, and Route Handlers.
- **Environment validation (`web/src/lib/supabase/env.ts` & `redirects.ts`):** Validates `NEXT_PUBLIC_SUPABASE_URL`, `NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY`, and `NEXT_PUBLIC_SITE_URL` safely so the public landing page operates even before `.env.local` exists, while production auth redirects require a verified `NEXT_PUBLIC_SITE_URL`. Never commit `.env.local` or place secret/service-role keys in `NEXT_PUBLIC_*` variables.
- **Pending:** Live Supabase project connection (`web/.env.local`), applying `supabase/migrations/` and `supabase/seed.sql`, regenerating `web/src/types/database.ts`, live end-to-end Auth smoke tests, protected workspace routes, storage buckets, FastAPI (`api/`), and background workers. See [docs/AUTHENTICATION.md](./docs/AUTHENTICATION.md) and [docs/DATABASE_SCHEMA.md](./docs/DATABASE_SCHEMA.md).
