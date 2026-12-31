# Mobile Home Screen & Personalized Dashboard (`PART 15.4`)

## 1. Purpose & Scope
Implements Ruumivo's authenticated mobile home dashboard (`apps/mobile/src/components/home/`), backed by real existing FastAPI endpoints, with zero fabricated projects, designs, products, discounts, inventory, or completion percentages. Does **not** implement `PART 15.5` (full project/room CRUD) or initiate any paid AI requests.

## 2. Screen Sections
| Section | Component | Real Data / Behavior |
| --- | --- | --- |
| A — Personalized Header | `MobileAppHeader`, `PersonalizedGreeting` | Ruumivo branding, local device clock greeting + authenticated `user_metadata.full_name` first token (zero hardcoded `"Arya"`, zero location permissions), safe HTTPS avatar or Unicode initials button → `/(tabs)/profile`. **Zero notification bell** (no notification service exists yet). |
| B — Featured Design Action | `FeaturedDesignCard` | Editorial Deep Olive framing (pending approved mobile hero photography export), `"Reimagine Your Space"`, `"Design My Room"` → `/(tabs)/design`, `"Explore Interior Styles"` → `/(tabs)/discover`. Zero fabricated AI results. |
| C — Quick Actions | `QuickActionGrid` | Responsive 2-column (3-column `>= 600px`) grid: `New Room Design` & `My Projects` active; `Saved Designs`, `Wishlist`, `Budget Planner`, and `Shopping List` visibly disabled with `"Soon"` badges. |
| D — Continue Designing | `ContinueDesigningCard` | Recent rooms from top 3 projects (`room name`, `project name`, authorized signed thumbnail with 1-shot expiry refresh, honest workflow status — no `%` — updated date, `Continue` action). |
| E — Recent Projects | `RecentProjectCard` | Horizontal `FlatList` (`View All` → `/(tabs)/projects`). Displays server-authoritative `roomCount` or `"Room count unavailable"` when unqueried/failed (never fabricates `0`). |
| F — Explore Interior Styles | `InteriorStyleCarousel` | Active styles from `GET /api/v1/catalogue/styles` with category chips (`Indian Styles`, `International Styles`, `Contemporary Aesthetics`). Tapping passes `style` param to `/(tabs)/design` without triggering AI generation. |
| G — Saved Designs & Discovery | `SavedDesignPreview`, `FurnitureDiscoveryCarousel` | Saved designs (`is_saved === true`) from top 2 recent rooms with private signed preview refresh; eligible published products from `GET /api/v1/catalogue/products` using `thumbnail_url ?? card_url`, observed `PriceDisplay`, and freshness indicators. Wishlist mutation omitted until mobile wishlist exists. |

## 3. Reusable Component Inventory (`15` Components)
- `src/components/home/`: `MobileHomeScreen`, `MobileAppHeader`, `PersonalizedGreeting`, `FeaturedDesignCard`, `QuickActionGrid`, `ContinueDesigningCard`, `RecentProjectCard`, `InteriorStyleCarousel`, `SavedDesignPreview`, `FurnitureDiscoveryCarousel`, `HomeSectionHeader`, `HomeScreenSkeleton`, `HomeScreenEmptyState`, `HomeScreenErrorState`.
- `src/components/navigation/`: `MobileBottomTabBar`.
- Reuses `PART 15.2` primitives (`AppCard`, `AppImage`, `AppSurface`, `AppText`, `AppHeading`, `AppIcon`, `PrimaryButton`, `OutlineButton`, `TextButton`, `FilterChip`, `StatusBadge`, `PriceDisplay`, `SkeletonLoader`, `EmptyState`, `ErrorState`, `OfflineState`, `InlineAlert`).

## 4. Assets & Pending Visual Items
- Approved interior photography exports for `apps/mobile/assets/` (hero banner, style thumbnails, app icon, splash) remain pending stakeholder asset export; components use clean editorial brand surfaces and `AppImage` placeholders rather than duplicating web assets or fabricating user results.
- Licensed `Playfair Display` / `Manrope` fonts and a vector icon package remain deferred (`PART 15.2` fallback system fonts + Unicode `AppIcon`).
