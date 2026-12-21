# Intelligent Room Budget Planner (`PART 14.7`)

Status: **Implemented offline / fail-closed** pending live PostgreSQL migration execution (`20261222000100_room_budget_planner.sql`), catalogue/offer DB wiring, and E2E verification.

## Architecture & Database
Migration: [20261222000100_room_budget_planner.sql](file:///home/rudra/Music/arya%20yadav%20project/supabase/migrations/20261222000100_room_budget_planner.sql)
- `public.room_budget_plans`: `NUMERIC(14,2)` `total_budget`, `contingency_amount` (`<= total_budget`), `currency` (`INR`, `USD`, `EUR`, `GBP`, `AED`, `SGD`), `status` (`active`/`archived`), OCC `version`, composite FKs to `projects`/`rooms`, optional `design_revision_id`.
- `public.room_budget_allocations`: unique `(budget_plan_id, category_id)` with deferrable trigger `enforce_budget_allocation_cap()` verifying `SUM(allocated_amount) + contingency_amount <= total_budget`.
- `public.room_budget_items`: supports catalogue-linked (`product_id`, `variant_id`, `retailer_offer_id`, `recognized_object_id`, `source_design_revision_id`) and manual items (`quantity >= 1`, `price_source`, `expense_status`).
- Owner-scoped `SELECT`-only RLS for `authenticated`; zero `anon`/`PUBLIC` access.

## Backend Services (`api/app/services/budget_planner.py`)
- `BudgetValidationService`
- `BudgetCalculationService`
- `BudgetAllocationService`
- `BudgetSummaryService`
- `BudgetPriceRefreshService`
- `RoomBudgetService`

All endpoints live under `/api/v1/projects/{project_id}/rooms/{room_id}/budget-plans` and `/api/v1/budget-plans/{budget_id}*` (`Cache-Control: private, no-store`, JWT-authenticated, `503` fail-closed without live backend wiring, **zero paid AI requests**).

## Frontend Workspace
- Protected route: `/projects/[projectId]/rooms/[roomId]/budget` (linked from `CustomizationWorkspace` header).
- CSRF/UUID-guarded proxies under `web/src/app/api/budget/*` (`PROTECTED_API_ROUTES`).
- Components under `web/src/components/budget/`: `RoomBudgetPlanner`, `BudgetOverviewCard`, `BudgetUtilizationChart`, `BudgetWarningPanel`, `CategoryBudgetCard`, `BudgetSummaryPanel`, `BudgetAllocationEditor`, `BudgetItemTable`, `AddBudgetItemDialog`, `BudgetPriceRefreshDialog`.
