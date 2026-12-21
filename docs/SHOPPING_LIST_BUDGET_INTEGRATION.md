# Shopping List Budget Integration (`PART 14.10`)

## Single Source of Truth
- Linked shopping list items store `budget_item_id` referencing the authoritative `public.room_budget_items` row — expenses are **never** double-counted across both systems.
- Partial purchases sync through `public.room_budget_items`'s additive extension (`expense_status = 'partially_purchased'`, `purchased_quantity`, `confirmed_actual_total`):
  - `purchased_quantity` contributes once to `confirmed_purchase_subtotal` (`confirmed_actual_total`).
  - `(quantity − purchased_quantity)` contributes to `remaining_planned_expenditure` (`remaining_qty × estimated_unit_price`).
- Two-step sync endpoints (`budget-sync/preview` → `budget-sync/confirm` with `confirm_sync: true`, `expected_list_version`, `expected_budget_version`) enforce OCC and never auto-create budget plans.
- Removing wishlist items never removes linked shopping list items, and changing design revisions never silently deletes or replaces shopping list items.
