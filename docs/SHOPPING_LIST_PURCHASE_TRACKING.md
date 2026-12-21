# Shopping List Purchase Tracking (`PART 14.10`)

## Authoritative Ledger Semantics
- `purchased_quantity` and `purchase_status` (`planned`, `partially_purchased`, `purchased`, `excluded`) are derived strictly server-side from `shopping_list_purchase_records`.
- Idempotent recording via `idempotency_key` blocks duplicate submissions cleanly.
- Recording quantities that exceed `item.quantity` fails with `409 PURCHASE_QTY_EXCEEDS_REQUESTED`.
- Shrinking `item.quantity` below `purchased_quantity` fails with `409 QUANTITY_BELOW_PURCHASED`.
- Items with recorded purchases cannot be hard-deleted (`409 ITEM_HAS_PURCHASE_HISTORY`); mark `excluded` to preserve historical spend.
- Explicit corrections use `PATCH /api/v1/shopping-lists/{list_id}/items/{item_id}/purchases/{purchase_id}`.

## Formulas (Python `Decimal`, `ROUND_HALF_UP`, `0.01`)
- `remaining_quantity = max(0, requested_quantity − purchased_quantity)`
- `estimated_remaining_expenditure = remaining_quantity × estimated_unit_price` (`NULL` when unpriced)
- `confirmed_purchase_expenditure = Σ (record.quantity × record.actual_unit_price + record.additional_cost)`
- `projected_total_expenditure = confirmed_purchase_expenditure + estimated_remaining_expenditure`
- `purchase_completion_percentage = (purchased_quantity / total_included_requested_quantity) × 100` (`NULL` when denominator is `0`; explicitly labeled **quantity-based**).
