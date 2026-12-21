# Retailer Offer Comparability Policy (`PART 14.11`)

## Eligibility Gate
Before entering comparison results, every offer must satisfy all of the following via `ComparableOfferValidator.check_offer_eligible`:
1. `offer_status == "active"`.
2. Exact `variant_id` match (never cross-variant comparisons).
3. Exact `currency` match (no FX conversion or cross-currency sorting).
4. Non-null, non-negative `current_price`.
5. Active retailer with an active, verified domain in `furniture_retailer_domains` and URL validated by `RetailerUrlValidator`.
6. Published product and effectively active category (no draft/archived catalogue leakage).

## Commercial Term Compatibility
Baseline vs. candidate commercial terms (`package_quantity`, `product_condition`, `pricing_basis`):
- Allowed `product_condition`: `new`, `open_box`, `refurbished`, `floor_model`, `used`.
- Allowed `pricing_basis`: `unit`, `set`, `pair`, `bundle`.
- When both baseline and candidate declare a non-null value and they differ (e.g., `1` vs. `4` package quantity, `new` vs. `open_box`, `unit` vs. `set`), the candidate is flagged `is_comparable_to_baseline = False`, receives human-readable `incomparability_reasons`, cannot receive `is_lowest_recorded_price`, and reports `potential_savings_vs_baseline = None` (`savings_basis = "unavailable"`).
- When any of `package_quantity`, `product_condition`, or `pricing_basis` is `NULL`, `has_unknown_commercial_terms = True` is surfaced explicitly with a warning; unknown values are never assumed equal to defaults.

## Badge Gating (`Lowest fresh recorded price`)
`is_lowest_recorded_price = True` is granted **only** when:
- The offer passed eligibility.
- `is_comparable_to_baseline == True`.
- `price_freshness == "fresh"` (observed within `24h`).
- `recorded_unit_price` equals the minimum across fresh, comparable eligible offers for that `(variant_id, currency)`.

Stale offers, incomparable offers, and unverified-domain offers can never hold this badge.

## Disclosure Requirements
UI disclosures explicitly state that comparisons cover **only eligible verified-domain offers recorded in Ruumivo for this exact variant and currency**—never an internet-wide lowest-price claim or live retailer checkout price.
