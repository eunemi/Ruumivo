# Budget, Recommendations & Shopping Integrity Audit (`PART 14.7`–`14.11`)

## 1. Financial Precision & Calculation Verification
- **Numeric Precision:** Static scan confirmed `0` `float` monetary fields/casts across `api/app/schemas/{budget,budget_alternatives,wishlists,shopping_lists,retailer_comparison}.py` and corresponding services (single `float("inf")` exists strictly for timestamp sorting in `retailer_comparison.py:317`). PostgreSQL schemas use `NUMERIC(14, 2)` and Python uses `Decimal` (`ROUND_HALF_UP` to `0.01`).
- **Unknown vs. Zero Semantics:**
  - Unknown budget item prices remain `None` (never coerced to `0.00`) and surface `has_unknown_prices`.
  - Unknown offer shipping/mandatory charges remain `NULL` (`None`); `comparable_delivered_total` is computed strictly when `(delivery_included === True OR shipping_charge IS NOT NULL) AND mandatory_additional_charge IS NOT NULL`.
  - Zero denominators suppress percentage savings (no division by zero).
- **Double-Counting Prevention:**
  - `room_shopping_lists` linked to `room_budget_plans` expose `linked_to_budget_plan=True` and synchronize confirmed actual spend through single-source-of-truth budget fields (`purchased_quantity`, `confirmed_actual_total`, `'partially_purchased'`).
  - Partial-purchase offer switching (`PART 14.11`) updates strictly `remaining_quantity = quantity - purchased_quantity` while leaving `shopping_list_purchase_records` immutable.
- **OCC & Idempotency:** Mutations require `expected_version` (returning `409` on conflict); purchase records enforce `idempotency_key` uniqueness (`uq_slpr_item_idempotency`).

## 2. Recommendations & Retailer Comparison Integrity
- **Budget Alternatives (`PART 14.8`):** Deterministic greedy optimization preview (`budget-opt-v1.0.0`) is read-only and never claims global optimality. Locked items (`is_locked=true`) and purchased items are protected; applying substitutions requires explicit confirmation.
- **Wishlist (`PART 14.9`):** Default Favorites deletion-protected, nullable-safe variant uniqueness (`COALESCE`), same-basis `Decimal` price tracking, explicit unavailable states for archived/revoked items.
- **Retailer Comparison (`PART 14.11`):** Enforces exact `variant_id`, exact `currency`, active verified domain (`RetailerUrlValidator`), compatible commercial terms (`package_quantity`, `product_condition`, `pricing_basis`), and gates `is_lowest_recorded_price` strictly to eligible, comparable, freshly observed (`<= 24h`) offers. Price history reads strictly from `public.furniture_offer_observations` with zero interpolation. Zero internet-wide lowest-price or live inventory claims.

## 3. Offline Test Evidence & Live Gaps
- Verified passing inside the `348/348` backend suite: `test_room_budget_planner.py`, `test_budget_alternatives.py`, `test_wishlists.py`, `test_shopping_lists.py`, `test_retailer_comparison.py`, `test_room_workspace_integration.py`.
- **Pending live verification:** Executing migrations `20261222000100`–`20261222000500` and `supabase/tests/*.sql` verification scripts against PostgreSQL to prove trigger enforcement (`enforce_budget_allocation_cap`, `sync_shopping_list_item_from_purchases`), RLS, and multi-connection concurrency.
