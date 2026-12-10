# Ruumivo — Supabase SSR Authentication Integration Guide

> **Current Status:** **Code Implementation Complete — Live Project Execution & Email Flow Verification Pending.**
> All Next.js App Router authentication routes, SSR Server Actions, `GET /auth/confirm` verification handler, `web/src/proxy.ts` session-refresh proxy, safe redirect/origin validation, and Navbar sign-out UI are implemented and verified locally at compile/build time. End-to-end tests against a live Supabase project remain **pending** until `web/.env.local` credentials, database migrations (`supabase/migrations/`), and Supabase Dashboard email templates are configured by the project owner.

---

## 1. Architecture Overview

Authentication uses **@supabase/ssr** and **@supabase/supabase-js** with Next.js **16.5.0 App Router**, HTTP-only-compatible cookie synchronization, and server-side verification:

| Responsibility | Module | Role |
| --- | --- | --- |
| SSR Session Proxy | [web/src/proxy.ts](file:///home/rudra/Music/arya%20yadav%20project/web/src/proxy.ts), [web/src/lib/supabase/proxy.ts](file:///home/rudra/Music/arya%20yadav%20project/web/src/lib/supabase/proxy.ts) | Refreshes expiring sessions via `supabase.auth.getUser()`, syncs cookies across requests/responses, sets `Cache-Control: private, no-store` on auth routes and signed-in requests |
| Server Client Factory | [web/src/lib/supabase/server.ts](file:///home/rudra/Music/arya%20yadav%20project/web/src/lib/supabase/server.ts) | Per-request SSR client using Next.js `await cookies()` (`getAll` / `setAll`) |
| Browser Client Factory | [web/src/lib/supabase/client.ts](file:///home/rudra/Music/arya%20yadav%20project/web/src/lib/supabase/client.ts) | Public browser client factory using publishable key only |
| Verified Identity Context | [web/src/lib/supabase/auth-context.ts](file:///home/rudra/Music/arya%20yadav%20project/web/src/lib/supabase/auth-context.ts) | Calls `supabase.auth.getUser()`, inspects `supabase.auth.getClaims().claims.amr` for recovery sessions (`amr: recovery`), and reads `public.profiles` via RLS |
| Server Auth Mutations | [web/src/lib/auth/actions.ts](file:///home/rudra/Music/arya%20yadav%20project/web/src/lib/auth/actions.ts) | POST Server Actions (`signUpAction`, `signInAction`, `requestPasswordResetAction`, `updatePasswordAction`, `signOutAction`) |
| Email / PKCE Callback | [web/src/app/auth/confirm/route.ts](file:///home/rudra/Music/arya%20yadav%20project/web/src/app/auth/confirm/route.ts) | `GET /auth/confirm` handles `verifyOtp({ type, token_hash })` and PKCE `exchangeCodeForSession(code)` |
| URL & Origin Guard | [web/src/lib/supabase/redirects.ts](file:///home/rudra/Music/arya%20yadav%20project/web/src/lib/supabase/redirects.ts) | Validates `NEXT_PUBLIC_SITE_URL` (`getAuthOrigin`) and internal redirect paths (`sanitizeInternalRedirect`) |
| Safe Error Mapping | [web/src/lib/supabase/auth-errors.ts](file:///home/rudra/Music/arya%20yadav%20project/web/src/lib/supabase/auth-errors.ts) | Translates Supabase `AuthError` codes into non-enumerating user messages without exposing raw DB details |

---

## 2. Authentication Routes & Flows

1. **Sign Up (`/signup` -> `signUpAction` -> `/auth/confirm`)**
   - Server-validates trimmed `fullName` (`1..120` chars, full Unicode support), `email`, raw untrimmed `password` (`>= 8` chars baseline), and exact `confirmPassword` match.
   - Calls `supabase.auth.signUp({ email, password, options: { emailRedirectTo, data: { full_name } } })`.
   - Does **not** insert a duplicate row into `public.profiles`; relies cleanly on the PostgreSQL `on_auth_user_created` trigger (`handle_new_user()`).
   - Never assigns admin roles from client metadata.
   - When email confirmation is enabled (`data.session === null`), explicitly instructs the user to verify their email inbox without pretending they are logged in.

2. **Email Verification (`GET /auth/confirm`)**
   - Supports `token_hash` + `type` (`signup`, `email`, `recovery`, `email_change`) via `verifyOtp`, and PKCE `code` via `exchangeCodeForSession`.
   - Rejects disallowed OTP types and untrusted redirect URLs (`sanitizeInternalRedirect`).
   - Invalid/expired confirmation links redirect to `/login?auth_error=verification_failed`; failed recovery links redirect to `/reset-password?recovery_error=invalid_or_expired`.

3. **Sign In (`/login` -> `signInAction`)**
   - Server-validates email and non-empty raw password (`validateLoginPassword`).
   - Uses `supabase.auth.signInWithPassword({ email, password })`.
   - Returns unified `"Invalid email address or password."` on credential failures to prevent account enumeration, explicit guidance on `email_not_confirmed`, and rate-limit/network errors safely.
   - Redirects authenticated users to validated internal `next` target (default `/`; dashboard `/studio` remains pending).

4. **Password Recovery (`/forgot-password` -> `/auth/confirm` -> `/reset-password`)**
   - `requestPasswordResetAction` validates email, builds allowlisted `${origin}/auth/confirm?next=/reset-password`, surfaces network/rate-limit/config errors honestly, and returns generic `"If an account exists for this email address, you will receive password reset instructions."` otherwise.
   - `/reset-password` and `updatePasswordAction` authorize password updates **only** when BOTH `supabase.auth.getUser()` confirms an active user AND `supabase.auth.getClaims()` verifies `amr` includes `"recovery"`. Normal logged-in sessions or arbitrary query params cannot authorize a password change on `/reset-password`.
   - After `supabase.auth.updateUser({ password })` succeeds, displays explicit success confirmation and notes that existing sessions on other devices are not automatically revoked unless global sign-out / password-change revocation is enforced.

5. **Logout (`LogoutButton` -> `signOutAction`)**
   - Uses a mutation POST Server Action (never GET).
   - Calls `supabase.auth.signOut({ scope: "local" })` so the current browser session closes cleanly even on transient network drops (`scope: "global"` remains available if "Sign out everywhere" is added later), revalidates layout state, and redirects to `/`.

---

## 3. Environment Variables (`web/.env.local`)

Copy [web/.env.example](file:///home/rudra/Music/arya%20yadav%20project/web/.env.example) to `web/.env.local` (never commit `.env.local`):

- `NEXT_PUBLIC_SUPABASE_URL` — Project URL (`https://<project-ref>.supabase.co`)
- `NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY` — Supabase publishable key (`sb_publishable_*`, or legacy public `anon` key)
- `NEXT_PUBLIC_SITE_URL` — Application base origin (`http://localhost:3000` in dev; **required** verified HTTPS domain in production so password-reset redirects never rely on spoofable `Host` headers)

Never place `SUPABASE_SERVICE_ROLE_KEY` or secret keys inside `web/.env.local` or any `NEXT_PUBLIC_*` variable.

---

## 4. Required Supabase Dashboard Configuration (Manual Setup)

Before live authentication testing:

1. **Providers (`Authentication -> Providers -> Email`)**:
   - Enable Email provider.
   - Keep **Confirm email** enabled (do not disable email confirmation just to simplify development).
   - Align **Minimum password length** to at least **8** characters (and enable HIBP leaked password protection if available on your plan).
   - Leave Google OAuth disabled unless officially approved with product spec updates and client credentials.
2. **URL Configuration (`Authentication -> URL Configuration`)**:
   - **Site URL:** `http://localhost:3000` (development) / exact approved production HTTPS domain (production).
   - **Redirect URLs:** Explicitly allowlist:
     - `http://localhost:3000/auth/confirm`
     - `https://<approved-production-domain>/auth/confirm` *(avoid broad wildcard patterns in production)*.
3. **Email Templates (`Authentication -> Email Templates`)**:
   Default Supabase templates do not always match SSR `token_hash` verification across devices/browsers. Update both templates:
   - **Confirm signup (`Confirm your signup`):**
     ```text
     {{ .SiteURL }}/auth/confirm?token_hash={{ .TokenHash }}&type=email
     ```
   - **Reset password (`Reset Password`):**
     ```text
     {{ .SiteURL }}/auth/confirm?token_hash={{ .TokenHash }}&type=recovery
     ```
4. **Rate Limits & Email Delivery (`Authentication -> Rate Limits` & `Project Settings -> Auth -> SMTP Settings`)**:
   - Supabase built-in email delivery is strictly rate-limited and intended for initial development/testing only (often ~2–4 emails/hour to team/allowlisted addresses).
   - Configure a custom production SMTP provider (e.g., Resend / Postmark / SES) and review Supabase rate limits + CAPTCHA protection (Turnstile/hCaptcha) before public production launch.
5. **Apply Initial Database Schema**:
   - Apply `supabase/migrations/20261210000100_initial_schema.sql` and `supabase/migrations/20261210000200_rls_and_grants.sql` before testing signup so `public.handle_new_user()` provisions `public.profiles` automatically.

---

## 5. Known Limitations & Pending Items

- **Live verification pending:** Workspace currently has no `web/.env.local`, no installed Supabase CLI, and no applied PostgreSQL schema, so live signup/email/login/recovery/logout execution against Supabase Cloud or local Supabase Docker stack remains unverified.
- **Google OAuth:** Not approved or configured; no Google login button is rendered.
- **Legal pages:** `/privacy` and `/terms` remain pending pre-launch.
- **Protected app routes:** Dashboard (`/studio` / workspace protection) is deferred to the next feature phase.
