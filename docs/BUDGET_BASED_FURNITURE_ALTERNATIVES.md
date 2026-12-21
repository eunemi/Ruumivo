# Budget-Based Furniture Alternatives (`PART 14.8`)

Status: **Implemented offline / fail-closed** pending live PostgreSQL migration execution (`20261222000200_budget_item_locks.sql`), live catalogue/offer DB wiring, and E2E verification.

## Pipeline
`Selected Furniture → Budget Context → Eligible Catalogue Candidates → Compatibility Filtering → Affordability Evaluation → Recommendation Ranking → Potential Savings → User Confirmation`

Zero paid AI requests are initiated. Replacing a budget item updates the budget plan only and **never** automatically edits an AI-generated room image.

## Service Architecture (`api/app/services/budget_alternatives.py`)
- `FurnitureCompatibilityService` — strict fail-closed eligibility gate (published product, effectively active category & ancestors, active variant excluding current variant, ready approved media via `APPROVAL_RIGHTS_STATUSES`, active offer, active retailer, verified domain via `RetailerUrlValidator`, known comparable price, matching currency, `in_stock`/`preorder` availability). Evaluates attributes strictly per `(product, variant)` and distinguishes `alternative_variant` vs `different_product`.
- `PotentialSavingsService` — exact `Decimal` (`ROUND_HALF_UP`, `0.01`) replacement formulas removing the replaced planned item's contribution before adding the alternative (never double-counting). Never computes savings percentages when the original price is unknown or zero.
- `BudgetRecommendationRankingService` — versioned deterministic weights (`budget-alt-v1.0.0`):
  - Style compatibility: `25%`
  - Material & finish compatibility: `20%`
  - Color compatibility: `15%`
  - Affordability & potential savings: `25%`
  - Dimension compatibility: `10%`
  - Availability & price freshness: `5%`
  Tracks `evidence_coverage` separately so missing attributes never inflate scores. Supports `best_overall`, `lowest_price`, `closest_style`, `similar_material`, `within_category_budget`, and `within_room_budget`. Strict filters are never silently relaxed.
- `BudgetAlternativeService` — orchestrates retrieval (capped at `100` candidates, default `10` / max `25` returned), preview revalidation, and atomic confirmed replacement (`confirm_replacement: true`, OCC `expected_version`).

## API Endpoints (`api/app/api/v1/endpoints/budget.py`)
All emit `Cache-Control: private, no-store`, require JWT auth, and fail closed with `503 BUDGET_ALTERNATIVES_UNAVAILABLE` without live wiring:
- `GET /api/v1/budget-plans/{budget_id}/items/{item_id}/alternatives`
- `POST /api/v1/budget-plans/{budget_id}/alternatives/preview`
- `POST /api/v1/budget-plans/{budget_id}/alternatives/apply`
- `POST /api/v1/budget-plans/{budget_id}/optimization/preview`
- `POST /api/v1/budget-plans/{budget_id}/optimization/apply`

## Security & Disclaimers
- Scores are attribute/price-weighted ranking indices — **not** AI confidence or visual similarity percentages.
- Physical room fit is **not** guaranteed.
- Prices, availability, savings, and domain checks are resolved server-side; client-submitted prices or savings are ignored.
- Live PostgreSQL deployments must execute candidate queries with indexed category/status filters and `LIMIT 100` so the full catalogue is never loaded into application memory.
