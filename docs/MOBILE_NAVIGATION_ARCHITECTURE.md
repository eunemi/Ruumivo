# Mobile Navigation Architecture (`PART 15.4`)

## 1. Route Tree (Zero Duplicate Routes)
```text
apps/mobile/app/
  _layout.tsx          # SafeAreaProvider -> ThemeProvider -> MobileAuthProvider -> ErrorBoundary -> Stack
  index.tsx            # Auth-aware initial redirect (prevents flashes)
  onboarding.tsx       # 4-slide first-run onboarding
  auth/callback.tsx    # PKCE ruumivo://auth/callback exchange
  (auth)/              # Unauthenticated stack (welcome, login, signup, verify-email, forgot-password, reset-password, session-expired)
  (tabs)/              # Auth-protected primary bottom tab navigator
    _layout.tsx        # useProtectedRoute("/(tabs)"), backBehavior="history", MobileBottomTabBar
    index.tsx          # Home (MobileHomeScreen)
    projects.tsx       # Projects shell (PART 15.5 deferred; accepts optional projectId/roomId)
    design.tsx         # Design Studio entry (accepts optional style; ZERO auto AI generation)
    discover.tsx       # Discover preview (accepts optional style/product)
    profile.tsx        # Account & Sign Out
  dev/components.tsx   # __DEV__-gated PART 15.2 UI showcase
```

## 2. Primary Bottom Tab Bar (`MobileBottomTabBar`)
Single source of truth: `apps/mobile/src/config/navigation.ts` (`MOBILE_PRIMARY_TABS`).
- **Tabs:** `Home`, `Projects`, `Design` (centered, `featured: true`), `Discover`, `Profile`.
- **Distinct `Design` Treatment:** Elevated `44x44` Deep Olive circular badge with high-contrast ivory glyph and active terracotta ring; minimum accessible touch target (`minTouchTarget + 8`). Selecting `Design` never triggers AI generation.
- **Safe Areas & Keyboard:** Reads `useSafeAreaInsets().bottom` and hides on `keyboardWillShow`/`keyboardDidShow` (iOS/Android).
- **Platform Transitions & Back Handling:** `animation: Platform.OS === "ios" ? "shift" : "fade"` and `backBehavior="history"` for predictable Android hardware back behavior and preserved tab state.
- **Auth Guardrails:** `useProtectedRoute("/(tabs)")` redirects `onboarding`, `unauthenticated`, `session_expired`, and `email_verification_required` while rendering `<LoadingView />` (zero content flash). `recovery` redirects explicitly to `/(auth)/reset-password`. When Supabase env vars are missing (`unavailable`), tabs render honest unconfigured notices rather than infinite redirects or fake sessions.
