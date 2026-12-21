# Price History & Savings Calculations (`PART 14.11`)

## Delivered Total & Unknown Charges
All monetary math uses Python `Decimal` rounded with `ROUND_HALF_UP` to `0.01` (`MONEY_QUANT`).

- `known_offer_subtotal = recorded_unit_price * requested_quantity`
- Shipping is known **only** when `delivery_included === True` (amount `0.00`) or an explicit `shipping_charge` is recorded.
- Mandatory additional charge is known **only** when `mandatory_additional_charge` is explicitly recorded (`None` is **never** treated as `0.00`).
- `comparable_delivered_total` is computed **only** when both shipping and mandatory charges are known:
  `known_offer_subtotal + shipping_amount + mandatory_additional_charge`.
- Otherwise, `comparable_delivered_total = None` and `delivered_total_unavailable_reason` is returned.

## Savings Calculation Basis
`RetailerSavingsCalculationService.compute_savings` never mixes delivered totals with product subtotals:
1. If `not is_comparable` or baseline is missing → `(None, None, "unavailable")`.
2. If **both** baseline and candidate have `comparable_delivered_total` → compare delivered totals (`savings_basis = "delivered_total"`).
3. Otherwise → compare product subtotals (`savings_basis = "product_subtotal"`).
4. Percentage savings are computed only when the denominator is strictly `> 0.00` (preventing division by zero).

## Price History Observations
`RetailerPriceComparisonService.get_offer_price_history` reads strictly from `public.furniture_offer_observations` (append-only, RLS enabled) filtered to the exact `offer_id` and `currency`:
- Returns `points` sorted ascending by `observed_at` (capped by `limit`, default `90`, max `365`).
- Missing dates are **never interpolated**.
- `has_sufficient_history = True` requires at least `2` priced observations; otherwise `unavailable_reason` explains that insufficient verified observations are recorded.
- Distinguishes `historical_lowest_recorded_price`, `historical_highest_recorded_price`, and `current_recorded_price`.
- Rendered in [price-history-chart.tsx](file:///home/rudra/Music/arya%20yadav%20project/web/src/components/retailer-comparison/price-history-chart.tsx) using pure inline SVG (`role="img"`) plus an accessible HTML data table—zero chart libraries.

## Offer Switching & Partial Purchases
`ShoppingOfferSelectionService` applies a two-step preview/confirm flow:
- Shopping-list switches apply strictly to `remaining_quantity = quantity - purchased_quantity`. Historical `shopping_list_purchase_records` remain immutable.
- Budget-item switches reject fully `purchased` items (`PURCHASED_ITEM_PROTECTED`), require exact same `variant_id` (`VARIANT_MISMATCH`) and `currency` (`CURRENCY_MISMATCH`), enforce OCC `expected_version` (`409`), and update totals atomically without duplicating expenses or modifying AI room designs.
