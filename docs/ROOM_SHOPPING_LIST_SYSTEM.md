# Room-Based Furniture Shopping List System (`PART 14.10`)

Status: **Implemented offline / fail-closed** pending live PostgreSQL migration execution (`20261222000400_room_shopping_lists.sql`), live DB/catalogue wiring, and E2E verification.

## Database & Architecture
Migration: [20261222000400_room_shopping_lists.sql](file:///home/rudra/Music/arya%20yadav%20project/supabase/migrations/20261222000400_room_shopping_lists.sql)
- Minimal compatible partial-purchase extension on `public.room_budget_items` (`purchased_quantity`, `confirmed_actual_total`, `'partially_purchased'` status).
- `public.room_shopping_lists` — owner-scoped room shopping lists with ownership/currency trigger (`enforce_shopping_list_ownership()`).
- `public.room_shopping_list_items` — catalogue-linked and manual items with nullable-safe tuple uniqueness (`uq_rsli_list_catalogue_tuple`), composite variant/offer FKs, and purchase status bounds.
- `public.shopping_list_purchase_records` — authoritative purchase ledger with idempotency index (`uq_slpr_item_idempotency`) and trigger `sync_shopping_list_item_from_purchases()` deriving `purchased_quantity` and `purchase_status`.
- All 3 tables use `SELECT`-only owner RLS; zero `anon`/`PUBLIC` access.

## Services (`api/app/services/shopping_lists.py`)
`ShoppingListCalculationService`, `ShoppingListPurchaseTrackingService`, `ShoppingListPriceRefreshService`, `ShoppingListBudgetIntegrationService`, `ShoppingListItemService`, `ShoppingListService`.

## API & Frontend
- 17 authenticated `/api/v1` endpoints (`Cache-Control: private, no-store`, `503` fail-closed, zero paid AI).
- Protected routes `/shopping-list`, `/shopping-list/[listId]`, `/projects/[projectId]/rooms/[roomId]/shopping-list` (enabled in sidebar nav).
- 13 CSRF/UUID-guarded proxy route files under `web/src/app/api/shopping-lists/*` and 11 accessible components under `web/src/components/shopping-list/*`.
- Outbound `View at Retailer` links are revalidated strictly through `RetailerUrlValidator`; never auto-opened; Ruumivo never places orders or processes payments.
