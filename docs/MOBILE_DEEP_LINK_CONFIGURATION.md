# Mobile Deep Link Configuration (`PART 15.3`)

## Provisional Scheme & Callback
- Scheme: `ruumivo` (configured in `apps/mobile/app.config.ts`)
- Auth callback URI: `ruumivo://auth/callback`
- Allowed PKCE flow: `code` query parameter + optional `type=signup|recovery`

## Validation Rules ([redirects.ts](file:///home/rudra/Music/arya%20yadav%20project/apps/mobile/src/lib/auth/redirects.ts))
- `parseAuthCallbackUrl` rejects:
  - Non-`ruumivo` schemes (`https://`, `http://`, foreign app schemes)
  - Non-callback hosts/paths
  - Implicit fragment token URLs (`#access_token=...`)
  - Provider error links (`error`, `error_code`)
  - Missing, short (`< 8`), or oversized (`> 512`) codes
  - Malformed URLs
- `sanitizeMobileRedirect` allows **only** explicit internal app paths, blocking `https://`, `//`, `\`, control chars, and unknown paths.
- Raw auth codes/tokens are never logged or rendered.

## Production Requirements (Pending)
Custom URI schemes (`ruumivo://`) are provisional for development. Production builds must configure **verified Android App Links** (`assetlinks.json` + `intentFilters`) and **iOS Universal Links** (`apple-app-site-association` + `associatedDomains`), and explicitly allowlist redirect URLs in Supabase Auth settings. Production Supabase auth configuration was **not** modified in this milestone.
