# Ruumivo Mobile (`apps/mobile`)

Isolated Expo + React Native + TypeScript strict foundation for Android and iOS (`v0.1.0`, provisional ID `com.ruumivo.app`, scheme `ruumivo`).

## Requirements
- **Node.js:** `^22.13.0 || ^24.3.0 || >=26.0.0` (Expo SDK 58 requires Node 22+; in this repo's Linux environment, switch to `v22.23.3` via nvm before running commands).
- **Environment:** Copy `.env.example` to `.env.local` for local development (`EXPO_PUBLIC_*` public keys only; never add server secrets).

## Quick Commands
```bash
export PATH="$HOME/.nvm/versions/node/v22.23.3/bin:$PATH"
npm install
npm run typecheck      # tsc --noEmit
npm test               # unit tests for config, logger, API client, and guardrails
npm run config:check   # expo config --type public
npm run doctor         # expo-doctor
npm start              # Expo Metro dev server
```

## Documentation
- [MOBILE_APPLICATION_ARCHITECTURE.md](../../docs/MOBILE_APPLICATION_ARCHITECTURE.md)
- [MOBILE_DEVELOPMENT_SETUP.md](../../docs/MOBILE_DEVELOPMENT_SETUP.md)
- [MOBILE_API_INTEGRATION.md](../../docs/MOBILE_API_INTEGRATION.md)
- [MOBILE_ROADMAP.md](../../docs/MOBILE_ROADMAP.md)

*Note: Authentication, room uploads, AI redesign, catalogue screens, push notifications, and permanent store assets are intentionally unimplemented in `PART 15.1`.*
