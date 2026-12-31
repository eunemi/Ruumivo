# Mobile Design System (`PART 15.2`)

## 1. Visual Identity & Semantic Tokens (`apps/mobile/src/theme/`)
- **Light Mode (Default):** Warm Ivory `#F8F6F0`, Soft Beige `#EFE9DF`, Surface `#FFFFFF`, Charcoal `#222521`, Deep Olive `#465442`, Muted Terracotta `#C58B70`, Hairline Border `#DDD8CE`, Strong Border `#858279`, Accessible Muted Text `#5D5F59` (raw brand muted `#74766F` preserved in `RAW_BRAND_PALETTE.rawMuted` for reference).
- **Dark Mode Structure (`darkTheme.ts`):** Calibrated preview-ready semantic token set matching every key in `lightTheme.ts`. Light mode remains strictly default; user-facing dark mode toggles remain disabled until all real screens are verified visually on devices.
- **Typography (`typography.ts`):** Planned families `Playfair Display` (display/headings) and `Manrope` (UI/body). Because no licensed font files or `expo-font` packages are bundled yet, `AppText` resolves cleanly to platform serif/sans system fallbacks (`Georgia`/`serif`, `System`/`sans-serif`) with `allowFontScaling={true}`.
- **Spacing & Geometry:** 4dp/4pt base grid (`0, 4, 8, 12, 16, 24, 32, 48`), radii (`0, 4, 6, 10, 14, 20, 999`), restrained shadows (`none`, `subtle`, `elevated`), icon sizes (`16, 20, 24, 32`), and touch targets (`44pt` iOS, `48dp` Android).
- **Motion (`motion.ts`):** `0, 120, 200, 320 ms` plus `resolveMotionDuration(ms, reduceMotion)` returning `0` whenever OS Reduced Motion is active.

## 2. Theme Architecture
`ThemeProvider` (`src/theme/ThemeProvider.tsx`) wraps the root layout (`app/_layout.tsx`), listens to `AccessibilityInfo` (`reduceMotionChanged`), supports `light | dark | system` preferences internally, and exposes `setPreviewMode` strictly when `__DEV__` is true. Zero hardcoded secrets, zero browser CSS, and zero unapproved styling libraries.
