# Ruumivo — Supabase SSR Authentication, Protected Routes & Access Control Guide

> **Current Status:** **Code Implementation & Local Security Audit Complete (`CONDITIONAL PASS`) — Live Project Execution & End-to-End Integration Verification Pending.**
> Route classification, Next.js `16.5.0` SSR session-refresh proxy (`web/src/proxy.ts`), server-side identity & profile guards (`requireUser`, `requireVerifiedProfile`, `getCurrentUser`, `getCurrentProfile`), the protected workspace `AppShell`, `/dashboard` overview, `/settings` account/profile/preferences/security management (`web/src/components/settings/*`, `web/src/lib/settings/*`), private `avatars` API & binary validation (`web/src/app/api/settings/avatar/route.ts`), open-redirect hardening (`isSupportedPostAuthPath` exact matching), `Cache-Control: private, no-store` enforcement, security headers (`web/next.config.ts`), regression tests (`web/tests/security-regression.test.mjs`), and auth-aware `Navbar` are implemented and verified locally (see [docs/AUTH_SECURITY_AUDIT.md](./AUTH_SECURITY_AUDIT.md)). Live end-to-end tests against a configured Supabase project remain **pending** `web/.env.local` credentials, applied `supabase/migrations/`, and Supabase Dashboard templates.

---

## 1. Route Classification (`web/src/config/routes.ts`)

| Classification | Routes | Session & Cache Behavior |
| --- | --- | --- |
| **Public** | `/` *(implemented)*; `/styles`, `/furniture`, `/transformations` *(planned)* | Accessible without authentication. Uses static-friendly rendering when unconfigured; personalized header state disables public caching via `cookies()` + proxy `private, no-store`. |
| **Guest-Only** | `/login`, `/signup` | Accessible to unauthenticated visitors. Authenticated users are redirected cleanly to validated `?next=` or `/dashboard` (via both `proxy.ts` and page-level server checks) with refreshed cookies preserved. |
| **Auth Lifecycle** | `/forgot-password`, `/reset-password`, `/auth/confirm` | Never treated as guest-only; must stay reachable during verification and password recovery. `/reset-password` authorizes password updates **only** with verified `user` + JWT `amr: recovery`. |
| **Protected (Implemented)** | `/dashboard`, `/settings` | Enforces auth at three boundaries (`web/src/proxy.ts`, `(protected)/layout.tsx` `AppShell`, and per-page loaders `getDashboardOverviewData()` / `getSettingsPageData()`). Unauthenticated users redirect to `/login?next=<path>&auth_reason=auth_required`. |
| **Protected API (Implemented)** | `/api/settings/avatar` | Enforces Same-Origin CSRF checks (`Sec-Fetch-Site`, `Origin`/`Referer`), independent `supabase.auth.getUser()`, and `Cache-Control: private, no-store`. Unauthenticated calls return HTTP `401` JSON (not HTML redirects). |
| **Protected (Planned)** | `/studio`, `/projects`, `/designer`, `/saved-designs`, `/wishlist`, `/shopping-list` | Reserved in `PLANNED_PROTECTED_ROUTES` and labeled `Soon` / `Pending` in `web/src/config/dashboard-navigation.ts`; not implemented yet. |

---

## 2. Authentication & Access-Control Architecture

Authentication uses **@supabase/ssr** and **@supabase/supabase-js** with Next.js **16.5.0 App Router**, HTTP cookie synchronization, and independent server-side verification:

| Responsibility | Module | Role |
| --- | --- | --- |
| Route Classification | [web/src/config/routes.ts](file:///home/rudra/Music/arya%20yadav%20project/web/src/config/routes.ts) | Single source of truth for route groups, protected prefixes, and allowlisted post-auth redirect destinations (`/` and `/dashboard`) |
| SSR Session Proxy | [web/src/proxy.ts](file:///home/rudra/Music/arya%20yadav%20project/web/src/proxy.ts), [web/src/lib/supabase/proxy.ts](file:///home/rudra/Music/arya%20yadav%20project/web/src/lib/supabase/proxy.ts) | Refreshes expiring tokens via `supabase.auth.getUser()`, skips static assets/fonts/images, handles guest & protected redirects with cookie preservation, sets `Cache-Control: private, no-store` |
| Server Client Factory | [web/src/lib/supabase/server.ts](file:///home/rudra/Music/arya%20yadav%20project/web/src/lib/supabase/server.ts) | Per-request SSR client using Next.js `await cookies()` (`getAll` / `setAll`) |
| Browser Client Factory | [web/src/lib/supabase/client.ts](file:///home/rudra/Music/arya%20yadav%20project/web/src/lib/supabase/client.ts) | Public browser client factory using publishable key only |
| Verified Identity Context | [web/src/lib/supabase/auth-context.ts](file:///home/rudra/Music/arya%20yadav%20project/web/src/lib/supabase/auth-context.ts) | Request-scoped React `cache()` resolver calling `getUser()`, inspecting `getClaims().claims.amr`, distinguishing `service_unavailable` outages, and reading RLS-scoped `profiles` |
| Reusable Server Guards | [web/src/lib/supabase/guards.ts](file:///home/rudra/Music/arya%20yadav%20project/web/src/lib/supabase/guards.ts) | Exports `getCurrentUser`, `getCurrentProfile`, `requireUser`, `requireVerifiedProfile`, and `AuthServiceUnavailableError` |
| Protected Shell, Dashboard & Settings | [web/src/app/(protected)/layout.tsx](file:///home/rudra/Music/arya%20yadav%20project/web/src/app/%28protected%29/layout.tsx), [dashboard/page.tsx](file:///home/rudra/Music/arya%20yadav%20project/web/src/app/%28protected%29/dashboard/page.tsx), [settings/page.tsx](file:///home/rudra/Music/arya%20yadav%20project/web/src/app/%28protected%29/settings/page.tsx), [settings actions](file:///home/rudra/Music/arya%20yadav%20project/web/src/lib/settings/actions.ts), [avatar route](file:///home/rudra/Music/arya%20yadav%20project/web/src/app/api/settings/avatar/route.ts) | Independent per-route guard checks, `force-dynamic` rendering, responsive `AppShell`, RLS-scoped profile/preference/project operations, binary-validated avatar upload/cleanup, and outage boundaries |
| Server Auth Mutations | [web/src/lib/auth/actions.ts](file:///home/rudra/Music/arya%20yadav%20project/web/src/lib/auth/actions.ts) | POST Server Actions (`signUpAction`, `signInAction`, `requestPasswordResetAction`, `updatePasswordAction`, `signOutAction`) |
| Email / PKCE Callback | [web/src/app/auth/confirm/route.ts](file:///home/rudra/Music/arya%20yadav%20project/web/src/app/auth/confirm/route.ts) | `GET /auth/confirm` handles `verifyOtp({ type, token_hash })` and PKCE `exchangeCodeForSession(code)` |
| URL & Origin Guard | [web/src/lib/supabase/redirects.ts](file:///home/rudra/Music/arya%20yadav%20project/web/src/lib/supabase/redirects.ts) | Validates `NEXT_PUBLIC_SITE_URL` (`getAuthOrigin`) and multi-pass decoded internal redirects (`sanitizeInternalRedirect`) |
| Safe Error Mapping | [web/src/lib/supabase/auth-errors.ts](file:///home/rudra/Music/arya%20yadav%20project/web/src/lib/supabase/auth-errors.ts) | Translates Supabase `AuthError` codes into non-enumerating user messages without exposing raw DB details |

---

## 3. Authentication vs Authorization & Defense-in-Depth

- **Authentication** verifies *who* the caller is on every protected request using Supabase Auth (`supabase.auth.getUser()` via HTTP-only-compatible SSR cookies, never trusting unverified browser payloads or raw `getSession()` user objects).
- **Authorization** verifies *what* the verified user owns or can mutate:
  - Proxy checks in `proxy.ts` provide fast edge redirect UX, **never** standalone security.
  - `(protected)/layout.tsx`, every protected `page.tsx`, every Server Action, and every Route Handler independently validate user identity (`requireUser()` / `getClaims()`).
  - Data queries run strictly under PostgreSQL Row Level Security (`supabase/migrations/20261210000200_rls_and_grants.sql`) keyed to `(SELECT auth.uid())`, never bypassing RLS with `service_role` for ordinary user access.
- **Service Outages vs Auth Failures:** Upstream fetch outages (`AuthRetryableFetchError`) raise `AuthServiceUnavailableError` rendered cleanly by `app/(protected)/error.tsx` so signed-in users are not misdirected as logged out during network glitches.

---

## 4. Session Lifecycle, Multi-Tab & Navigation Strategy

1. **Refresh & Multi-Tab Sync:** Supabase GoTrue coordinates single-flight refresh token rotation server-side across browser tabs using shared SSR cookies synced by `proxy.ts`.
2. **Logout Cleanup:** `LogoutButton` triggers a POST Server Action calling `supabase.auth.signOut({ scope: "local" })`, runs `revalidatePath("/", "layout")`, and redirects to `/`. All `(protected)` routes force dynamic rendering (`Cache-Control: private, no-store`), preventing cached private UI after sign-out.
3. **Auth-Aware Navbar (`Navbar`):** Receives verified server identity from [web/src/app/page.tsx](file:///home/rudra/Music/arya%20yadav%20project/web/src/app/page.tsx) (no extra client-side auth fetch or flicker on public `/` load): renders `"Log In"` for guests, and `"Dashboard"` (`/dashboard`) + signed avatar/name pill linking to `/settings` + `"Sign Out"` for signed-in visitors.
4. **`Design My Room` CTA Strategy:** Until `/studio` (AI Room Designer) is implemented in Phases 2/3, `DESIGN_MY_ROOM_CTA` remains explicitly marked `status: "pending"` (`plannedRoute: "/studio"`) across Navbar, Hero, and Final CTA so the platform never misrepresents unbuilt AI design capabilities.
5. **Authenticated Password Rotation & Read-Only Email Status (`/settings`):**
   - `changePasswordAction` verifies the user's current password against Supabase Auth (`signInWithPassword`) before calling `supabase.auth.updateUser({ password })`, never storing or logging raw passwords. Existing sessions on other devices remain active unless signed out separately.
   - Email addresses stay read-only (`email_change` disabled in UI) until custom SMTP and Supabase `email_change` confirmation templates are configured; pending `user.new_email` states are surfaced honestly without mutating `public.profiles`.
   - Self-service **Account Deletion** remains documented-only (`PrivacySettingsSection`) until full cloud storage and worker cleanup exist.

---

## 5. Future Contracts: FastAPI & Role-Based Access Control (RBAC)

- **Future FastAPI Integration:** Protected Next.js server routes or client calls will forward verified Supabase JWTs (`Authorization: Bearer <access_token>`) validated by FastAPI against Supabase JWKS/JWT verification before invoking AI pipelines or privileged storage cleanup.
- **Future RBAC Strategy (`user` vs `admin` — Planned, Not Implemented):**
  - Regular users remain the default role across all MVP tables.
  - Any future administrator privilege must reside in a server-controlled table (e.g., `user_roles` with zero `authenticated` write grants) or verified Custom Access Token hook claims — **never** in client-editable `public.profiles` fields or `auth.users.raw_user_meta_data`.

---

## 6. Environment Variables (`web/.env.local`) & Dashboard Configuration

Copy [web/.env.example](file:///home/rudra/Music/arya%20yadav%20project/web/.env.example) to `web/.env.local` (never commit `.env.local`):
- `NEXT_PUBLIC_SUPABASE_URL` — Project URL (`https://<project-ref>.supabase.co`)
- `NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY` — Publishable key (`sb_publishable_*` or legacy `anon` key)
- `NEXT_PUBLIC_SITE_URL` — `http://localhost:3000` in dev; **required** verified HTTPS origin in production

### Required Supabase Dashboard Settings
1. **Email Provider (`Authentication -> Providers -> Email`)**: Keep Email enabled, **Confirm email = ON**, minimum password length `>= 8`. Leave Google OAuth disabled until explicitly approved with client credentials.
2. **URL Configuration (`Authentication -> URL Configuration`)**: Set **Site URL** (`http://localhost:3000` in dev; exact production origin in prod) and explicitly allowlist `/auth/confirm` under **Redirect URLs** (avoid broad wildcards in prod).
3. **Email Templates (`Authentication -> Email Templates`)**:
   - **Confirm signup:** `{{ .SiteURL }}/auth/confirm?token_hash={{ .TokenHash }}&type=email`
   - **Reset password:** `{{ .SiteURL }}/auth/confirm?token_hash={{ .TokenHash }}&type=recovery`
4. **SMTP, Rate Limits & Migrations:** Configure production SMTP (Supabase default email delivery is strictly rate-limited for development), review rate limits / CAPTCHA, and apply `supabase/migrations/` before testing signup/dashboard profile sync.
