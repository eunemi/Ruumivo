# Furniture Wishlist & Favorites System (`PART 14.9`)

Status: **Implemented offline / fail-closed** pending live PostgreSQL migration execution (`20261222000300_furniture_wishlists.sql`), live catalogue/DB wiring, and E2E verification.

## Database Schema
Migration: [20261222000300_furniture_wishlists.sql](file:///home/rudra/Music/arya%20yadav%20project/supabase/migrations/20261222000300_furniture_wishlists.sql)
- `public.furniture_wishlists` — one default `Favorites` collection per user (`uq_fw_one_default_per_user`), unique case-insensitive name per user (`uq_fw_user_name_lower`), room ownership trigger (`enforce_wishlist_room_ownership()`), and deletion protection trigger (`prevent_default_wishlist_delete()`).
- `public.furniture_wishlist_items` — `NUMERIC(14,2)` price snapshot paired with currency (`fwi_price_currency_pair`), nullable-safe uniqueness index (`uq_fwi_wishlist_product_variant` using `COALESCE(variant_id, '00000000-...')`), composite FKs to variants/offers (`ON DELETE SET NULL`), `ON DELETE RESTRICT` on `product_id`, design-revision ownership trigger (`enforce_wishlist_item_design_ownership()`), `priority IN ('normal','high','low')`, and `notes <= 1000` chars.
- RLS: `SELECT`-only owner policies for `authenticated`; zero `anon`/`PUBLIC` access; direct client writes revoked.

## Services (`api/app/services/wishlists.py`)
- `WishlistPriceComparisonService`
- `WishlistCollectionService`
- `WishlistItemService`
- `WishlistBudgetIntegrationService`
- `WishlistService`

## Configurable Limits & API Endpoints
- Max collections per user: `30`, max items per collection: `500`, name `<= 100`, description `<= 500`, notes `<= 1000`, batch membership `<= 100`.
- 14 authenticated endpoints under `/api/v1/wishlists*` (`Cache-Control: private, no-store`, fail-closed `503 WISHLIST_BACKEND_UNAVAILABLE`, zero paid AI requests). Literal `POST /api/v1/wishlists/membership` is registered before `/{wishlist_id}` UUID routes.

## Frontend Integration
- Protected routes `/wishlist` and `/wishlist/[wishlistId]` (enabled in dashboard sidebar navigation).
- 9 CSRF/UUID-guarded Next.js proxies under `web/src/app/api/wishlists/*`.
- Reusable `<WishlistButton />` + batch `useWishlistMembership` hook integrated into `FurnitureProductCard`, `CatalogueGridClient`, `SearchResultsView`, `ProductDetailWorkspace`, `ReplacementProductPicker`, `AffordableFurnitureCard`, and `FurnitureRecommendationPanel` (via `FurnitureProductCard`).
