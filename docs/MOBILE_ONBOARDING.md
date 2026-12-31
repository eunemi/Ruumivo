# Mobile Onboarding (`PART 15.3`)

## Flow Overview
Route: `apps/mobile/app/onboarding.tsx` (`/onboarding`)
1. **Welcome to Ruumivo** — Headline: *"Reimagine your space. Redefine your home."*
2. **Design Your Dream Room** — explains future room uploads, styles, and AI concepts (notes AI stays disabled pending approval).
3. **Discover Furniture You Love** — explains published catalogue discovery & retailer offer comparison (no fabricated products).
4. **Design Within Your Budget** — explains budgets, alternatives, wishlists, and shopping lists.

## Controls & Accessibility
- Accessible horizontal paging (`ScrollView` `pagingEnabled`) **plus** equivalent `Next`, `Back`, `Skip`, `Get Started`, `Sign In`, and accessible page-indicator dots (`tablist`/`tab`).
- Zero device permissions requested during onboarding.
- Non-sensitive completion flag (`ruumivo.onboarding.completed.v1`) persisted via `OnboardingStorage` in `expo-secure-store` so completing or skipping prevents repeat prompts on relaunch.
