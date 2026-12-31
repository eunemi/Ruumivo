# Mobile Development Setup (`apps/mobile`)

## 1. Prerequisites
- **Node.js:** `^22.13.0 || ^24.3.0 || >=26.0.0` *(Note: Expo SDK 58 does **not** support Node 20. In this workspace, default shell `node` is `v20.19.5`; switch to `v22.23.3` via nvm before running mobile commands: `export PATH="$HOME/.nvm/versions/node/v22.23.3/bin:$PATH"`.)*
- **Package Manager:** `npm` (aligned with `web/`).
- **Platform Tooling (Optional for simulator/emulator testing):**
  - Android Studio / Android Emulator (`emulator` CLI) or physical Android device with USB debugging (`adb`).
  - macOS + Xcode Simulator (`xcodebuild`) or physical iOS device (unavailable on Linux hosts).

## 2. Environment Variables (`apps/mobile/.env.local`)
Copy `apps/mobile/.env.example` to `.env.local` (never commit `.env.local`):
- `EXPO_PUBLIC_APP_ENV` (`development` | `preview` | `production`)
- `EXPO_PUBLIC_API_BASE_URL` (FastAPI origin; HTTPS required in production; loopback blocked in production)
- `EXPO_PUBLIC_SUPABASE_URL` (public Supabase origin)
- `EXPO_PUBLIC_SUPABASE_PUBLISHABLE_KEY` (publishable/anon key only — `sb_secret_*` and `service_role` JWTs rejected by `createMobileAppConfig`)

## 3. Emulator & Physical-Device Connectivity
Never assume `localhost` inside a mobile device points to your computer:
- **Android emulator:** `http://10.0.2.2:8000`
- **iOS simulator:** `http://127.0.0.1:8000`
- **Physical Android / iOS device:** `http://<COMPUTER_LAN_IP>:8000` (same Wi-Fi) or an HTTPS tunnel
- **Production:** HTTPS origin only (no loopback, no credentials, no base path)

## 4. Local Commands
```bash
cd apps/mobile
export PATH="$HOME/.nvm/versions/node/v22.23.3/bin:$PATH"
npm install
npm run typecheck      # tsc --noEmit (strict mode)
npm test               # tsconfig.test.json + node --test tests/*.test.mjs
npm run config:check   # expo config --type public
npm run doctor         # expo-doctor
npm start              # Metro bundler (Expo dev server)
```

## 5. When Development Builds Are Required
Expo Go is acceptable only during early UI/navigation prototyping. A custom **Expo development build** (`npx expo prebuild` / local native build) will be required for:
- Production/custom deep-link verification (`com.ruumivo.app`, `ruumivo://`)
- Custom native camera/AR modules (future Phase 8)
- Production push notification entitlements
- Native binary security hardening or release verification
