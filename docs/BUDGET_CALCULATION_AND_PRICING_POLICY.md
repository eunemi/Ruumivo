# Budget Calculation & Pricing Policy (`PART 14.7`)

## Strict Financial Arithmetic
- Authoritative math runs strictly server-side using PostgreSQL `NUMERIC(14,2)` and Python `Decimal` (`ROUND_HALF_UP`, `0.01` quantum).
- Binary `float` and `bool` inputs are explicitly rejected by `StrictMoney` / `OptionalStrictMoney`.
- Zero fabricated exchange rates, taxes, shipping, installation fees, or discounts.
- Mixed currencies are **rejected** (`400 CURRENCY_MISMATCH`); different currencies are never silently aggregated without an approved FX conversion mechanism.

## Exact Formulas
- `estimated_line_total = quantity × estimated_unit_price` (`NULL` when unpriced)
- `actual_line_total = quantity × actual_unit_price` (`NULL` when unpriced)
- Excluded items (`expense_status = 'excluded'`) are omitted from active totals.
- Purchased items (`expense_status = 'purchased'`) contribute **once** to `confirmed_purchase_subtotal` (never double-counted).
- `projected_total_expenditure = confirmed_purchase_subtotal + remaining_planned_expenditure`
- `remaining_budget = total_budget − projected_total_expenditure`
- `remaining_spendable_after_contingency = total_budget − contingency_amount − projected_total_expenditure`
- `over_budget_amount = max(0, projected_total_expenditure − total_budget)`
- `budget_utilization_percentage = (projected_total_expenditure / total_budget) × 100` (`NULL` when `total_budget = 0`)
- `potential_savings = Σ max(0, estimated_line_total − actual_line_total)` across purchased items with both values.

## Unknown & Stale Price Rules
- Unknown applicable prices are **never treated as zero**. When `unpriced_item_count > 0`, `is_projection_complete = false` and `status_indicator = "incomplete_pricing"` (never claims `"within_budget"`).
- Offer freshness reuses `PRICE_FRESHNESS_HOURS = 24` (`fresh` / `stale` / `unknown`).
- Two-step refresh (`POST .../price-refresh`): `apply=false` previews changes without mutating saved prices; `apply=true` requires `expected_version` and explicit `item_ids`, never overwriting `actual_unit_price`.

## Configurable Utilization Thresholds
- `< 75%`: `within_budget`
- `75%` to `< 90%`: `approaching_budget`
- `90%` to `100%`: `near_limit`
- `> 100%`: `over_budget`
- `total_budget = 0`: `zero_budget`
- Incomplete pricing overrides all thresholds to `incomplete_pricing`.
