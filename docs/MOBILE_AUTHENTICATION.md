# Mobile Authentication (`PART 15.3`)

## Shared Identity & Routes
Reuses Ruumivo's existing Supabase Auth project, FastAPI JWT verification, and PostgreSQL RLS policies (zero separate mobile user database, zero OAuth/phone/biometrics/anonymous auth).

| Route | File | Purpose |
| --- | --- | --- |
| `/(auth)/welcome` | `app/(auth)/welcome.tsx` | Entry welcome screen |
| `/(auth)/login` | `app/(auth)/login.tsx` | Email/password login + visibility toggle |
| `/(auth)/signup` | `app/(auth)/signup.tsx` | Full name/email/password + honest legal-pending ack |
| `/(auth)/verify-email` | `app/(auth)/verify-email.tsx` | Email verification + resend |
| `/(auth)/forgot-password` | `app/(auth)/forgot-password.tsx` | Generic non-enumerating reset request |
| `/(auth)/reset-password` | `app/(auth)/reset-password.tsx` | Recovery password update |
| `/(auth)/session-expired` | `app/(auth)/session-expired.tsx` | Safe signed-out notice |
| `/auth/callback` | `app/auth/callback.tsx` | PKCE `ruumivo://auth/callback` handler |

## Architecture
- `src/lib/auth/validation.ts` — mirrors `web/src/lib/validation/auth.ts` (`MIN_PASSWORD_LENGTH = 8`, preserves password characters).
- `src/lib/auth/errors.ts` — anti-enumeration Supabase error mappers mirroring `web/`.
- `src/services/supabase-client.ts` — PKCE singleton (`detectSessionInUrl: false`, chunked `SecureSessionStorage`), returning `null` fail-closed when env vars are missing.
- `src/providers/mobile-auth-provider.tsx` — `MobileAuthProvider`, `useAuth`, `useSession`, `useProtectedRoute` covering all 8 states (`loading`, `onboarding`, `unauthenticated`, `email_verification_required`, `authenticated`, `recovery`, `session_expired`, `unavailable`).
- Zero paid AI requests triggered by onboarding or authentication.
