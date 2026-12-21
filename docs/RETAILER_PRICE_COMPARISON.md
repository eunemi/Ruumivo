# Smart Retailer Price Comparison Engine (`PART 14.11`)

## Overview
Enables Ruumivo users to compare eligible verified-domain furniture offers for an **exact product variant and currency**, inspect real stored price history, and switch the retailer offer on a shopping-list or budget-plan item through a two-step confirmation flow.

Ruumivo does **not** scrape retailers, integrate external shopping APIs, run paid AI requests, process checkout/payments, or make internet-wide lowest-price claims.

## Architecture & Service Boundaries
Backend services in [retailer_comparison.py](file:///home/rudra/Music/arya%20yadav%20project/api/app/services/retailer_comparison.py):
- `PriceFreshnessService` — reuses platform `24h` price / `12h` availability freshness policies (`classify_freshness`).
- `ComparableOfferValidator` — enforces exact variant ID, exact currency, active offer status, verified active retailer domain (`RetailerUrlValidator`), and compatible commercial terms (`package_quantity`, `product_condition`, `pricing_basis`).
- `RetailerSavingsCalculationService` — `Decimal`-only subtotal, delivered total, and savings math (unknown charges remain `None`, never `0`).
- `RetailerOfferRankingService` — deterministic sorting (`lowest_recorded_price`, `lowest_delivered_total`, `most_recently_observed`, `fresh_in_stock`, `retailer_name`) and `is_lowest_recorded_price` gating.
- `RetailerPriceComparisonService` — public read-only exact-variant comparison and offer price history from stored `public.furniture_offer_observations`.
- `ShoppingOfferSelectionService` — authenticated preview/confirm switching for shopping-list and budget items preserving variant identity, OCC `expected_version`, and historical partial purchases.

## API Endpoints
Implemented in [retailer_comparison.py](file:///home/rudra/Music/arya%20yadav%20project/api/app/api/v1/endpoints/retailer_comparison.py) (`Cache-Control: private, no-store`, `Pragma: no-cache`, fail-closed `503`):
- `GET /api/v1/catalogue/products/{slug}/variants/{variant_id}/price-comparison` (public read-only)
- `GET /api/v1/catalogue/offers/{offer_id}/price-history` (public read-only)
- `POST /api/v1/shopping-lists/{list_id}/items/{item_id}/offer-change/preview` (authenticated)
- `POST /api/v1/shopping-lists/{list_id}/items/{item_id}/offer-change/confirm` (authenticated)
- `POST /api/v1/budget-plans/{budget_id}/items/{item_id}/offer-change/preview` (authenticated)
- `POST /api/v1/budget-plans/{budget_id}/items/{item_id}/offer-change/confirm` (authenticated)

## Database Migration
[20261222000500_offer_comparability_fields.sql](file:///home/rudra/Music/arya%20yadav%20project/supabase/migrations/20261222000500_offer_comparability_fields.sql) extends `public.furniture_retailer_offers` additively with nullable columns (`package_quantity`, `product_condition`, `pricing_basis`, `shipping_charge`, `mandatory_additional_charge`), CHECK constraints, and partial index `idx_fro_variant_currency_active`. Execution is pending a live PostgreSQL/Supabase instance.

## Frontend Integration
- Types: [retailer-comparison.ts](file:///home/rudra/Music/arya%20yadav%20project/web/src/types/retailer-comparison.ts)
- Next.js proxies:
  - Public GET (`503` when `RUUMIVO_API_BASE_URL` unset, slug/UUID validation, `no-store`): `web/src/app/api/catalogue/products/[slug]/variants/[variantId]/price-comparison/route.ts`, `web/src/app/api/catalogue/offers/[offerId]/price-history/route.ts`.
  - Private POST (`validateUuidParams`, `mutating: true` CSRF check): `web/src/app/api/shopping-lists/[listId]/items/[itemId]/offer-change/{preview,confirm}/route.ts`, `web/src/app/api/budget/plans/[budgetId]/items/[itemId]/offer-change/{preview,confirm}/route.ts`.
- UI components (`web/src/components/retailer-comparison/`): `PriceFreshnessIndicator`, `LowestRecordedPriceIndicator`, `BudgetImpactPreview`, `PriceHistoryChart`, `RetailerOfferCard`, `RetailerComparisonTable`, `RetailerOfferSelectionDialog`, `RetailerPriceComparisonPanel`.
- Embedded in [product-detail-workspace.tsx](file:///home/rudra/Music/arya%20yadav%20project/web/src/components/catalogue/product-detail-workspace.tsx) for the active variant and currency.
