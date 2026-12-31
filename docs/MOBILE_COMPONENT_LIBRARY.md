# Mobile Component Library (`apps/mobile/src/components/ui/`)

All reusable components consume semantic tokens via `useTheme()` and export from `apps/mobile/src/components/ui/index.ts`. Zero unapproved third-party dependencies.

## Component Groups (49 Exports)
- **Foundation (`foundation.tsx`):** `AppText`, `AppHeading`, `AppView`, `AppContainer`, `AppScreen` (`SafeAreaView` + optional `KeyboardAvoidingView` + `ScrollView`), `AppDivider`, `AppIcon` (lightweight Unicode glyph primitive), `AppImage` (placeholder-safe), `AppSurface`.
- **Buttons (`buttons.tsx`):** `PrimaryButton`, `SecondaryButton`, `OutlineButton`, `TextButton`, `IconButton`, `FloatingActionButton` (`sm`/`md`/`lg`, `disabled`, `loading` blocking repeat taps, `48dp` Android / `44pt` iOS touch targets).
- **Forms (`forms.tsx`):** `FormFieldLabel`, `FormErrorMessage`, `TextInputField`, `PasswordInputField` (show/hide toggle), `SearchInput` (clear button), `TextAreaField`, `Checkbox`, `RadioGroup`, `SwitchField`, `SelectField` (pure RN `Modal` picker).
- **Cards & Presentation (`cards.tsx`):** `AppCard`, `ImageCard`, `ProductCard`, `InteriorStyleCard`, `RoomCard`, `DesignCard`, `PriceDisplay` (never shows unknown prices as `0`), `StatusBadge`, `FilterChip`.
- **Feedback (`feedback.tsx`):** `LoadingSpinner`, `SkeletonLoader` (respects `reduceMotion`), `EmptyState`, `ErrorState`, `OfflineState`, `InlineAlert`, `ProgressBar`, `ToastNotification`.
- **Overlays & Navigation (`overlays.tsx`):** `AppModal`, `ConfirmationDialog`, `AppBottomSheet` (pure RN `Modal` with Android hardware back `onRequestClose`), `AppHeader`, `BackButton`, `SectionHeader`, `TabBarItem`.

## Dev-Only Showcase
- Route: `apps/mobile/app/dev/components.tsx` (`/dev/components`)
- Guarded by `if (!__DEV__) return <Redirect href="/(tabs)" />;` and excluded from production tabs. Uses clearly labeled synthetic fixtures and makes **zero** backend or AI requests.
