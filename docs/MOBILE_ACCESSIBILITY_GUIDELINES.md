# Mobile Accessibility Guidelines (`PART 15.2`)

## 1. Automated Contrast Verification
Tested mathematically via `contrastRatio()` in [design-system.test.mjs](file:///home/rudra/Music/arya%20yadav%20project/apps/mobile/tests/design-system.test.mjs) across both **light** and **dark** themes:
- All text/surface pairs (`foreground`, `mutedForeground`, `primaryForeground`, `accentForeground`, `disabledForeground`, `success`, `warning`, `error`, `info`) meet **`>= 4.5:1`** WCAG 2.2 AA contrast.
- Strong interactive control borders (`borderStrong` on `surface`) meet **`>= 3.0:1`**.
- Note: Raw brand muted `#74766F` is not used for small text on ivory/beige backgrounds; semantic `mutedForeground` uses `#5D5F59` (`light`) and `#C2C3BA` (`dark`).

## 2. Touch Targets, Roles & Scaling
- Minimum interactive targets: **`48dp` on Android**, **`44pt` on iOS** (`ThemeContextValue.minTouchTarget`).
- `allowFontScaling={true}` preserved on `AppText` and headings.
- Semantic roles & states: `header`, `button` (`disabled`, `busy`, `selected`), `checkbox` (`checked`), `radiogroup`/`radio`, `search`, `tab`, `progressbar` (`min/max/now`), `alert`, `accessibilityLiveRegion="polite"` on toasts, `accessibilityViewIsModal` on modals.
- Statuses pair text labels with color (never color alone).
- Reduced motion (`AccessibilityInfo.isReduceMotionEnabled` + `reduceMotionChanged`) disables skeleton pulse loops and bottom-sheet slide animations.

## 3. Pending Live Verification
Screen-reader walkthroughs (TalkBack on Android, VoiceOver on iOS), largest OS font-scaling layout inspections, keyboard avoidance checks on physical devices, and visual screenshots remain **pending emulator/device access**.
