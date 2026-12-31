# Mobile Application Architecture (`PART 15.1`)

## 1. Strategic & Prerequisite Context
- **Repository Layout:** Isolated mobile application at `apps/mobile/` using `npm` (matching `web/`). Neither `web/` nor `api/` was restructured or modified.
- **Unresolved Web MVP / PART 14 Blockers:** Per [PART_14_PRODUCTION_READINESS.md](./PART_14_PRODUCTION_READINESS.md), `PART 14.12` (export/sharing) is not implemented and live PostgreSQL/Supabase/Redis/AI evaluation remain pending (`NOT READY FOR PRIVATE BETA`). Accordingly, this milestone is strictly restricted to an isolated mobile foundation with production AI and unverified backend mutations disabled.

## 2. Selected Technology Stack (Expo SDK 58)
| Package | Version | Purpose |
| --- | --- | --- |
| `expo` | `~58.1.5` | Managed Expo SDK 58 (requires Node `^22.13.0 \|\| ^24.3.0 \|\| >=26.0.0`) |
| `react` | `19.3.0` | React runtime pinned by SDK 58 (`overrides.react-dom = 19.3.0`) |
| `react-native` | `0.88.2` | React Native runtime (New Architecture always enabled in SDK 58) |
| `expo-router` | `~58.1.2` | File-based mobile navigation (`typedRoutes: true`) |
| `expo-constants` | `~58.0.16` | Runtime config access |
| `expo-linking` | `~58.0.18` | Provisional `ruumivo://` deep linking |
| `expo-status-bar` | `~58.0.6` | Status bar plugin & component |
| `react-native-safe-area-context` | `~5.11.1` | Safe area insets |
| `react-native-screens` | `~4.31.0` | Native navigation screens |
| `typescript` (dev) | `~6.0.3` | Strict TypeScript (`strict: true`, `noUncheckedIndexedAccess: true`) |
| `@types/react` (dev) | `~19.3.0` | React type definitions |

Zero Redux, Zustand, NativeWind, additional auth providers, push notification SDKs, or paid EAS builds were added.

## 3. Application Directory Structure
```text
apps/mobile/
  app/
    _layout.tsx            # Root SafeAreaProvider, ErrorBoundary, StatusBar, Stack
    index.tsx              # Redirects to /(tabs)
    (auth)/
      _layout.tsx          # Future auth stack boundary
      index.tsx            # Honest sign-in pending screen
    (tabs)/
      _layout.tsx          # Bottom tabs: Home, Projects, Design, Discover, Profile
      index.tsx            # Home shell + dev backend health check
      projects.tsx         # Projects placeholder (no simulated data)
      design.tsx           # AI designer placeholder (disabled pending approval)
      discover.tsx         # Catalogue placeholder (no fabricated products)
      profile.tsx          # Account placeholder linking to /(auth) preview
  src/
    components/            # ShellScreen, AppErrorBoundary, StatusBanner, LoadingView, ConfigErrorState
    config/env.ts          # MobileAppConfig validation (HTTPS prod, secret key rejection)
    features/connectivity/ # ConnectivityCard (dev-only /api/v1/health probe)
    hooks/                 # useMobileConfig runtime hook
    services/              # MobileApiClient, ApiError, NetworkError, RequestTimeoutError
    theme/tokens.ts        # Warm editorial Ruumivo RN tokens (mirrored from globals.css)
    types/api.ts           # Framework-independent API & environment types
    utils/                 # MobileLogger (redaction) & platform host guidance
  assets/README.md         # Pending approved icons/splash notice
  tests/mobile-foundation.test.mjs
  app.config.ts
  package.json
  tsconfig.json
  tsconfig.test.json
  .env.example
  .gitignore
  README.md
```

## 4. Security & Permission Boundaries
- Provisional identifiers in `app.config.ts`: name `Ruumivo`, slug `ruumivo`, version `0.1.0`, orientation `portrait`, Android package / iOS bundle ID `com.ruumivo.app`, scheme `ruumivo`.
- Startup permissions are explicitly empty (`android.permissions: []`, blocking camera, mic, location, and notifications) until corresponding features are implemented and justified.
- No Next.js server components, browser-only APIs, service-role keys, AI keys, DB passwords, Redis URLs, or JWT secrets are bundled or imported.
- Development builds (instead of Expo Go) will be required when introducing custom native modules, hardware-backed secure storage customization, AR (`ARKit`/`ARCore`), or production push notifications.
