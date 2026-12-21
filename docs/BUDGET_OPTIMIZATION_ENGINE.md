# Room Budget Optimization Engine (`PART 14.8`)

Status: **Implemented offline / fail-closed** pending live PostgreSQL migration execution (`20261222000200_budget_item_locks.sql`), live catalogue/offer DB wiring, and E2E verification.

## Heuristic Design (`BudgetOptimizationService`)
- Deterministic greedy heuristic (`budget-opt-v1.0.0`) over **unlocked planned** items (`expense_status = 'planned'`, `is_locked = false`), capped at `50` items per request.
- Explicitly **non-globally-optimal**: never claims a mathematically proven global optimum.
- Prioritizes items inside over-allocated categories first, then highest line expenditure.
- Evaluates substitutions sequentially against a single mutable copy of the authoritative budget snapshot so combined `proposed_projected_expenditure`, `category_impacts`, and `proposed_remaining_budget` never double-count savings or propose conflicting replacements for the same item.

## Protection Guarantees
- Locked items (`room_budget_items.is_locked = true`) are skipped during optimization preview and blocked (`409 LOCKED_ITEM_PROTECTED`) on optimization apply.
- Purchased items (`expense_status = 'purchased'`) are skipped and protected (`400 PURCHASED_ITEM_PROTECTED`).
- Duplicate `item_id` entries in apply requests are rejected (`400 DUPLICATE_SUBSTITUTION_ITEM`).
- Unpriced active items emit explicit `missing_price_warnings` and keep `is_projection_complete = false`.
- Previews are strictly read-only (`read_only = true`); applying requires `confirm_apply: true`, OCC `expected_version`, and all-or-nothing server-side revalidation of publication, category, variant, media, retailer domain, currency, and price.

## Database Support
- Migration: [20261222000200_budget_item_locks.sql](file:///home/rudra/Music/arya%20yadav%20project/supabase/migrations/20261222000200_budget_item_locks.sql) adds `is_locked BOOLEAN NOT NULL DEFAULT false` and partial index `idx_rbi_plan_unlocked_planned`.
- Verification script: [budget_alternatives_optimization_verification.sql](file:///home/rudra/Music/arya%20yadav%20project/supabase/tests/budget_alternatives_optimization_verification.sql).
