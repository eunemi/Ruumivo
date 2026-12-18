# Ruumivo — AI Room Designer Frontend (`PART 12.9`)

> **Status:** **Implemented & Verified Offline (`CONDITIONAL PASS` — Live Supabase Auth/DB/Storage, Live FastAPI E2E & Paid AI Pending)**
> The protected Next.js App Router workspace (`/designer` and `/projects/[projectId]/rooms/[roomId]/designer`) and authenticated server-side FastAPI forwarding Route Handlers (`/api/designer/...`) are implemented with strict TypeScript, Tailwind CSS semantic tokens, WCAG 2.2 AA accessibility controls, and zero unapproved dependencies. Because `web/.env.local`, `api/.env`, applied Supabase migrations, and a running FastAPI/Redis instance are not configured in this workspace, live end-to-end verification and authenticated browser screenshots remain pending.

---

## 1. Route Structure & Protection

| Route | Type | Purpose |
|---|---|---|
| `/designer` | Protected Server Page (`force-dynamic`, `noindex`) | Authorized room picker listing RLS-scoped user projects & rooms (`DesignerRoomSelector`). Never fabricates rooms or duplicates project/room creation workflows. |
| `/projects/[projectId]/rooms/[roomId]/designer` | Protected Server Page (`force-dynamic`, `noindex`) | Primary AI Room Designer workspace verifying auth (`requireVerifiedProfile`), UUID syntax, project ownership, room membership, and archived read-only state before rendering. |
| `/api/designer/projects/[projectId]/rooms/[roomId]` | Protected Route Handler (`PATCH`) | CSRF-guarded forwarding to FastAPI `PATCH /api/v1/projects/{projectId}/rooms/{roomId}` (`room_type` only). |
| `/api/designer/projects/[projectId]/rooms/[roomId]/image` | Protected Route Handler (`GET`, `POST`, `DELETE`) | Room photograph signed preview URL retrieval, bounded multipart upload (`<= 15 MiB`), and removal. |
| `/api/designer/projects/[projectId]/rooms/[roomId]/generations` | Protected Route Handler (`GET`, `POST`) | Paginated generation history & idempotent async submission forwarding `Idempotency-Key`. |
| `/api/designer/projects/[projectId]/rooms/[roomId]/generations/[generationId]` | Protected Route Handler (`GET`) | Generation workflow status lookup forwarding `Retry-After` and `X-Request-ID`. |
| `/api/designer/projects/[projectId]/rooms/[roomId]/generations/[generationId]/cancel` | Protected Route Handler (`POST`) | Immediate queued cancel or cooperative running cancellation request. |
| `/api/designer/projects/[projectId]/rooms/[roomId]/designs` | Protected Route Handler (`GET`) | Paginated list of publishable (`available`) generated designs. |
| `/api/designer/projects/[projectId]/rooms/[roomId]/designs/[designId]` | Protected Route Handler (`GET`) | User-safe detail metadata for a single publishable design. |
| `/api/designer/projects/[projectId]/rooms/[roomId]/designs/[designId]/image` | Protected Route Handler (`GET`) | Short-lived signed image download URL for a publishable design. |

- Registered `/designer` and `/projects` in `PROTECTED_ROUTES` and `/api/designer` in `PROTECTED_API_ROUTES` inside [routes.ts](file:///home/rudra/Music/arya%20yadav%20project/web/src/config/routes.ts).
- Updated `isSupportedPostAuthPath()` to allow `/designer` and exact UUID paths matching `/projects/<uuid>/rooms/<uuid>/designer` while continuing to block arbitrary subpaths, open redirects, and traversal attempts.
- Updated `AppTopbar` and `DASHBOARD_NAV_GROUPS` (`AI Room Designer` -> `/designer`).

---

## 2. Workspace Layout & Component Architecture

- **Desktop (`lg:`):** 12-column editorial split — Left (`lg:col-span-5`) houses `RoomPhotoPanel` + `RoomTypeSelector`; Right (`lg:col-span-7`) houses configuration controls, `GenerationSummary`, `AIProcessingConsent`, and `GenerateDesignButton`; Full-width results section below renders `GenerationProgressPanel`, `GeneratedDesignPreview`, and `RecentGenerationHistory`.
- **Tablet & Mobile (`320px`–`1023px`):** Clean single-column stack inside existing `AppShell` (`AppSidebar` / `AppTopbar` / `MobileAppNavigation`) with responsive grid adaptations and zero horizontal overflow by construction (`min-w-0`, `overflow-wrap: anywhere`, `flex-wrap`).
- **Component Inventory (`web/src/components/designer/`):**
  - `DesignerWorkspace`, `DesignerHeader`, `DesignerRoomSelector`, `DesignerErrorState`
  - `RoomPhotoPanel`, `RoomTypeSelector`
  - `InteriorStyleSelector`, `StyleSelectionCard`, `ThemeSelector`, `ColorPaletteSelector`
  - `BudgetConfiguration`, `RedesignIntensitySelector`, `FurniturePreferences`, `DesignNotesField`
  - `GenerationSummary`, `AIProcessingConsent`, `GenerateDesignButton`
  - `GenerationProgressPanel`, `GenerationCancellationDialog`, `useGenerationPolling`
  - `GeneratedDesignPreview`, `RecentGenerationHistory`
- **Supporting Modules (`web/src/lib/designer/` & `web/src/lib/security/`):**
  - [same-origin.ts](file:///home/rudra/Music/arya%20yadav%20project/web/src/lib/security/same-origin.ts) — shared `isTrustedSameOriginRequest()` CSRF helper extracted from `/api/settings/avatar`.
  - [backend-proxy.ts](file:///home/rudra/Music/arya%20yadav%20project/web/src/lib/designer/backend-proxy.ts) — server-only `RUUMIVO_API_BASE_URL` validation, `getUser()` auth verification, UUID validation, private `no-store` headers, and error relay.
  - [data.ts](file:///home/rudra/Music/arya%20yadav%20project/web/src/lib/designer/data.ts) — RLS-scoped server loader with optional FastAPI hydration.
  - [constants.ts](file:///home/rudra/Music/arya%20yadav%20project/web/src/lib/designer/constants.ts), [validation.ts](file:///home/rudra/Music/arya%20yadav%20project/web/src/lib/designer/validation.ts), [status-presentation.ts](file:///home/rudra/Music/arya%20yadav%20project/web/src/lib/designer/status-presentation.ts), [api-client.ts](file:///home/rudra/Music/arya%20yadav%20project/web/src/lib/designer/api-client.ts), [session-recovery.ts](file:///home/rudra/Music/arya%20yadav%20project/web/src/lib/designer/session-recovery.ts).

---

## 3. Design System Integration

Uses existing semantic tokens from [globals.css](file:///home/rudra/Music/arya%20yadav%20project/web/src/app/globals.css) (`--background` Warm Ivory `#F8F6F0`, `--secondary` Soft Beige `#EFE9DF`, `--surface` `#FFFFFF`, `--foreground` Charcoal `#222521`, `--primary` Olive `#465442`, `--accent` Terracotta `#C58B70`, `--muted-foreground` `#5D5F59`, `--success*`, `--warning*`, `--error*`, `--border*`), *Playfair Display* / *Manrope* fonts, `tabular-nums`, and shared primitives (`Badge`, `Button`, `buttonVariants`, `Card`, `Input`, `FormError`, `FormStatus`).

---

## 4. Contract Alignment & Preference Support

| Control | Backend Field / Source | Behavior |
|---|---|---|
| Room Type | `PATCH .../rooms/{roomId}` (`room_type`) | 8 backend enums (`living_room`..`other`). `POST /generations` rejects `room_type` (`extra="forbid"`), so updates save explicitly via Room API first. |
| Interior Style | `public.interior_styles` (`is_active = true`) | Category filters (`All Styles`, `Indian`, `International`, `Aesthetic`). Approved local previews exist only for 6 verified slugs (`modern-indian`, `scandinavian`, `japandi`, `bohemian`, `contemporary`, `traditional-indian`). Inactive saved styles show read-only warnings and cannot be re-selected. |
| Theme / Mood Presets | *Not in `GenerationSubmitRequest`* | Honestly rendered as unavailable (`ThemeSelector`); zero dead/discarded active controls. |
| Color Palette | `color_palette` (`ColorPalettePreference`) | 8 curated presets mapped to `#RRGGBB` tokens + custom primary HEX input + Clear Palette. Includes paint-accuracy disclaimer. |
| Budget | `budget_min`, `budget_max`, `currency` | 6 backend currencies (`INR`, `USD`, `EUR`, `GBP`, `AED`, `SGD`), `NUMERIC(12,2)` checks, zero currency conversion, required budget disclaimer. |
| Redesign Intensity | `redesign_intensity` | Exact 3 enums (`light_refresh`, `balanced_makeover`, `complete_restyle`). Architectural preservation remains platform-enforced with no disable toggle. |
| Furniture Preferences | `items_to_preserve`, `items_to_replace` | User-entered chip lists (max 10 each, `<= 120` chars). Client-side contradiction & architectural removal checks mirror `api/app/ai/prompt_engine/conflicts.py`. No fabricated auto-detected furniture objects. |
| Design Notes | `design_notes` | Optional textarea (`<= 2000` chars), live counter, soft safety checks (URL/script/injection/structural removal). |
| Output Count | Fixed `1` | Displayed honestly in `GenerationSummary`; no variation count selector exposed. |
| Pricing / Credits / ETA | *Not provided by backend* | Omitted completely rather than fabricating values. |

---

## 5. Security, Privacy, Consent, Idempotency & Polling

- **Server-Side API Forwarding:** Browsers call only same-origin `/api/designer/...`; `RUUMIVO_API_BASE_URL` is server-only (no `NEXT_PUBLIC_*`). HTTPS is enforced in production (except explicit loopback). All mutations verify `Sec-Fetch-Site` + `Origin`/`Referer` via `isTrustedSameOriginRequest()`, verify user identity via `supabase.auth.getUser()`, attach `Authorization: Bearer <access_token>` strictly on the server, validate every UUID path param, and return `Cache-Control: private, no-store` & `Pragma: no-cache`.
- **Private Image Handling:** Both `RoomPhotoPanel` and `GeneratedDesignPreview` render native `<img>` tags with `referrerPolicy="no-referrer"` (never routed through `/_next/image` shared cache), validate `https:` / loopback-only schemes, revoke `URL.createObjectURL` handles on change/unmount, perform a single automatic refresh on expired signed URL load error, and clear signed image state immediately on `401`.
- **Consent:** `AIProcessingConsent` starts unchecked, displays all 4 required disclosures + policy version (`RUUMIVO_AI_CONSENT_POLICY_VERSION`, default `dpdp-v1`), is never stored in `localStorage`, and is validated authoritatively by FastAPI.
- **Idempotency:** `createIdempotencyKey()` mints `ruumivo-gen-<uuid>`. `computeCanonicalPayloadSignature()` ensures the **same** key is reused across deliberate retries of an uncertain network/5xx failure when preferences match, and rotates when preferences change or after confirmed acceptance/`409 IDEMPOTENCY_CONFLICT`. In-flight lock ref prevents double clicks; zero auto-resubmission of billable calls.
- **Polling & Recovery:** `useGenerationPolling` starts at `2000ms` with bounded backoff (`2s -> 4s -> 8s -> 15s`), respects `Retry-After` (`1s..60s`), prevents overlapping requests, slows to `>= 30s` when hidden (`visibilitychange` refreshes immediately on return), aborts on unmount, stops on terminal status (`succeeded`/`failed`/`cancelled`) or `401`/`403`, and announces stage transitions/terminal outcomes only (never every poll tick). Active non-sensitive `generation_id` is saved in `sessionStorage` and reconciled with `GET .../generations` after refresh.
- **Cancellation & Errors:** `GenerationCancellationDialog` (`role="alertdialog"`, `Escape` close, focus return) distinguishes queued vs running cancellation caveats and `cancellation_requested` vs confirmed `cancelled`, handling `409` races gracefully. `AI_OUTCOME_UNKNOWN` displays a reconciliation lock warning and blocks auto-retry offers.
- **Geometry Validation:** Maps `accepted`, `review_required`, `rejected`, and `not_evaluated` states cleanly without claiming numerical accuracy percentages or physical verification. Rejected/review-required/unavailable assets are never presented as successful outputs.

---

## 6. Verification Results (Offline)

| Command | Result |
|---|---|
| `cd web && npm run typecheck` | Exit `0` — `tsc --noEmit` passed with 0 errors |
| `cd web && npm run lint` | Exit `0` — `eslint .` passed with 0 errors, 0 warnings |
| `cd web && npm test` | Exit `0` — `16/16` passed (`0` fail, `0` skipped) across `security-regression.test.mjs` and `designer.test.mjs` |
| `cd web && npm run build` | Exit `0` — Next.js `16.5.0` Turbopack production build succeeded (all 10 new dynamic routes compiled cleanly) |
| `cd api && .venv/bin/python -m unittest tests/test_ai_generation_api.py tests/test_ai_workflow_orchestration.py -v` | Exit `0` — `8/8` backend generation & workflow tests passed |
| Local `next start` HTTP smoke check (`127.0.0.1:3199`) | `GET /` -> `200` + security headers; `GET /designer` -> `307 /login?...&next=%2Fdesigner` + `private, no-store`; `GET /projects/<uuid>/rooms/<uuid>/designer` -> `307 /login?...&next=...` + `private, no-store`; `POST /api/designer/.../generations` -> `503` JSON + `private, no-store` |

---

## 7. Known Limitations & Pending Integration Blockers

1. **Missing `docs/FRONTEND_API_INTEGRATION.md`:** Referenced in prompt inspection list; file does not exist in `docs/`.
2. **No Live Supabase / FastAPI Environment:** `web/.env.local`, `api/.env`, applied `supabase/migrations/`, and a running FastAPI + Redis instance are not provisioned in this workspace. Authenticated end-to-end tests and real desktop/mobile browser screenshots (`320px`–`1440px`) could not be executed yet.
3. **Project/Room Creation Routes Pending:** `/projects` directory and room creation screens do not exist yet; `/designer` safely lists only existing RLS-authorized rooms.
4. **Backend API Gaps:** FastAPI does not yet expose `theme`, `GET /api/v1/interior-styles`, room-type mismatch comparison on `GenerationStatusResponse`, `current_image_version_id` on `RoomResponse`, or runtime AI readiness/quota/cost telemetry endpoints.
5. **No React Testing Library / Playwright Suite:** `web/` currently uses `tsc` + Node `--test` without DOM rendering/browser E2E dependencies (none installed to honor `AGENTS.md`).
6. **Production AI Remains Disabled:** Live external AI generation was **not** executed or simulated.
