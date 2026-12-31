# Mobile Session Security (`PART 15.3`)

## Hardware-Backed Chunked SecureStore
- Packages approved and installed: `expo-secure-store` (`~58.0.4`) and `@supabase/supabase-js` (`2.121.0`).
- **Zero `AsyncStorage`**, **zero `aes-js`**, **zero unencrypted fallback**: [chunked-secure-adapter.ts](file:///home/rudra/Music/arya%20yadav%20project/apps/mobile/src/services/chunked-secure-adapter.ts) splits sessions exceeding `1800` chars across numbered keys + manifest inside iOS Keychain / Android Keystore (`WHEN_UNLOCKED_THIS_DEVICE_ONLY`), cleans stale tail chunks on overwrite/delete, rejects payloads > 32 chunks, and fails closed on corrupt/missing chunks.

## Session Lifecycle & Refresh Safety
- `AuthSessionManager` ([auth-session-manager.ts](file:///home/rudra/Music/arya%20yadav%20project/apps/mobile/src/services/auth-session-manager.ts)):
  - Single-flight `refreshAccessToken()` deduplicates concurrent refreshes.
  - `trackUser()` clears in-memory auth state whenever the authenticated user changes or signs out (account-switching isolation).
  - `AppState` foreground/background listener starts/stops Supabase auto-refresh cleanly.
- `AuthenticatedApiClient` ([authenticated-api-client.ts](file:///home/rudra/Music/arya%20yadav%20project/apps/mobile/src/services/authenticated-api-client.ts)):
  - Attaches `Bearer` token strictly to the trusted `apiBaseUrl` origin.
  - Retries **only idempotent `GET` requests** once after a `401` single-flight refresh; **never replays `POST`/`PUT`/`PATCH`/`DELETE` mutations or paid AI operations**.

## Limitations
- Live Supabase token storage size, cold-start restart persistence, foreground/background transitions, and real email delivery remain **pending device & live Supabase project verification**.
