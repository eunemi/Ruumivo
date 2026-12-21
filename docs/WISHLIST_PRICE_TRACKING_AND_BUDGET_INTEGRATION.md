# Wishlist Price Tracking & Budget Integration (`PART 14.9`)

## Same-Basis Decimal Price Tracking
- Saved price snapshots (`saved_price`, `saved_currency`, `price_observed_at`) are resolved strictly **server-side** when saving an item — client-submitted prices are never trusted.
- Retailer-specific snapshots (`preferred_retailer_offer_id IS NOT NULL`) compare **exclusively** against that exact offer (`comparison_basis = "retailer_offer"`). They never substitute a cheaper unrelated retailer and label it a retailer price drop.
- Unpinned items compare against the lowest eligible offer for the exact same `variant_id` and `saved_currency` (`comparison_basis = "lowest_eligible_catalogue"`).
- Statuses: `decreased`, `increased`, `unchanged`, `confirmation_required` (stale/unknown freshness), and `comparison_unavailable`.
- Mixed currencies reject `price_asc` / `price_desc` sorting (`400 MIXED_CURRENCY_SORT_UNSUPPORTED`).

## Unavailable & Revoked Catalogue Items
- If a saved product/variant becomes unpublished, archived, inactive, or loses approved media, the user's private wishlist association is **preserved** so they can remove it, while restricted catalogue metadata and revoked media are stripped (`product_name = "Unavailable furniture item"`, `product_slug = null`, `image = null`).

## Room Budget Integration
- Reuses `RoomBudgetService` and `BudgetCalculationService` (`PART 14.7`) via two-step `budget-preview` → confirmed `add-to-budget` (`confirm_add: true`, OCC `expected_version`).
- Prevents accidental duplicate budget entries unless intentionally overridden (`allow_duplicate_catalogue_item`).
- Removing a wishlist item never deletes an existing budget plan item, and adding to a budget never initiates AI room image replacement.
