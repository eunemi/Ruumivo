# Ruumivo — AI Generation Cost Controls & Quotas Engine (`PART 12.13`)

> **Status:** **Core Architecture, Migration, Services, Gated Admin Shell & Offline Tests Complete (`CONDITIONAL PASS` — Live DB/Concurrency, Verified Pricing & Admin RBAC Pending)**
> External AI execution remains **disabled by default** (`AI_ENABLED=false`, `AI_VISION_ENABLED=false`, `AI_IMAGE_GENERATION_ENABLED=false`, `AI_GENERATION_EMERGENCY_DISABLE=true`, `AI_ADMIN_ENDPOINTS_ENABLED=false`). No payment processors, subscription checkouts, or monetary wallets were added.

---

## 1. Separated Financial & Entitlement Concepts

| Concept | Authoritative Store | Meaning |
|---|---|---|
| **Generation Quota** | `ai_quota_policies`, `user_ai_entitlements`, `ai_quota_usage` | Max requests / requested designs per UTC day & month, max variations, concurrent/pending caps |
| **Generation Credits** | `ai_credit_accounts`, `ai_credit_ledger` *(append-only)* | Internal non-transferable entitlement units (`grant`, `reserve`, `consume`, `release`, `expire`, `authorized_adjustment`). **Not stored money or currency.** |
| **Monetary Expenditure** | `ai_provider_pricing`, `ai_spending_reservations`, `ai_global_budget_windows`, `ai_usage_records` | Estimated, calculated, provider-reported, confirmed billed, or unknown vendor charges using strict `Decimal` / `NUMERIC(14,6)` |

Binary floating-point arithmetic is forbidden for monetary values (`quantize_money()` rejects `float` with `TypeError`).

---

## 2. Database Migration (`20261219000300_ai_cost_controls_and_quotas.sql`)

- Extends existing **`public.ai_usage_records`** (single authoritative usage ledger) with `variation_id`, `background_job_id`, `pricing_version_id`, `cost_verification_status` (`estimated`, `provider_reported`, `calculated`, `confirmed_billed`, `unknown`), and `reconciled_at`.
- Adds **`public.ai_provider_pricing`** with check constraint `ai_pricing_active_requires_verified` (`NOT is_active OR verified_at IS NOT NULL`). Reference rates from `docs/AI_COST_ESTIMATION.md` are seeded strictly **inactive** (`verified_at = NULL`, `is_active = false`) pending live PoC invoice verification.
- Adds **`public.ai_quota_policies`** (seeded with non-commercial `dev_default v1`: `3` req/day, `6` designs/day, `30` designs/month, max `4` variations, `1` concurrent, `2` pending, `max_user_spend_usd = NULL`), **`public.user_ai_entitlements`**, and **`public.ai_quota_usage`**.
- Adds **`public.ai_credit_accounts`** (non-negative `CHECK >= 0`) and append-only **`public.ai_credit_ledger`** (update/delete blocked by `prevent_append_only_ledger_mutation()` trigger, idempotent `event_key UNIQUE`).
- Adds **`public.ai_spending_reservations`** (parent/child allocation without double-counting), **`public.ai_global_budget_windows`**, **`public.ai_runtime_controls`** (singleton default `emergency_disable=true`), deduplicated **`public.ai_spending_alerts`** (`50%`, `80%`, `90%`, `100%`), and append-only **`public.ai_admin_audit_events`**.
- Provides `service_role`-only `SECURITY DEFINER SET search_path = ''` RPCs: `apply_ai_credit_ledger_event_atomic`, `record_ai_spending_alert_dedup`, and `reconcile_ai_reservation_atomic`.
- **RLS:** Zero `anon` privileges; zero client writes anywhere; zero client reads on `ai_provider_pricing`, `ai_global_budget_windows`, `ai_spending_reservations`, `ai_runtime_controls`, `ai_spending_alerts`, and `ai_admin_audit_events`.
- Verification SQL: [ai_cost_controls_verification.sql](../supabase/tests/ai_cost_controls_verification.sql).

---

## 3. Centralized Services (`api/app/services/ai_cost_controls.py`)

- `AIPricingService` — resolves verified active tariffs; blocks missing, unverified, or expired tariffs (`AIPricingUnavailableError`).
- `QuotaService` — computes UTC day/month reset windows and evaluates daily/monthly/pending/concurrent/credit eligibility.
- `CreditLedgerService` — thread-safe idempotent append-only ledger preventing negative available balances.
- `SpendingAuthorizationService` — centralized fail-closed gate for emergency shutdown, sub-gates (`ai_vision_enabled`, `ai_image_generation_enabled`), missing global budgets (`AIBudgetExceededError`), and server-side generation estimates.
- `SpendingReservationService` — parent/child reservation tracker summing leaf/unallocated entries only (`total_outstanding()`), preventing double-counting and separating currencies.
- `UsageReconciliationService` — idempotent settlement preserving overages (`overage_amount` never truncated) and keeping `outcome_uncertain` or missing-cost operations in `reconciliation_required`.
- `AIRateLimitService` — sliding-window HTTP `429` limiter with `Retry-After` (does not bypass PostgreSQL durable limits).
- `AICostMonitoringService` — deduplicated `50/80/90/100%` alerts and exact `Decimal` cost-per-available-design snapshots (`None` when denominator is `0`).

---

## 4. API Endpoints & Frontend Integration

| Route | Auth / Behavior |
|---|---|
| `GET /api/v1/ai/quotas/me` | Authenticated user-only quota & UTC reset summary (`private, no-store`; zero global budgets/tariffs) |
| `GET /api/v1/ai/credits/me` | Authenticated user-only credit balance (`private, no-store`) |
| `GET /api/v1/ai/usage/me` | Authenticated user-only operation counts (`private, no-store`) |
| `POST /api/v1/projects/{projectId}/rooms/{roomId}/generations/estimate` | Ownership-checked eligibility & non-binding estimate (`404` cross-user) |
| `GET /api/v1/admin/ai-usage` | **Fail-closed (`403 ADMIN_AUTHORIZATION_NOT_CONFIGURED`)** via `require_ai_admin` — no verified RBAC role system exists yet |
| `/api/designer/quotas` | Authenticated Next.js proxy forwarding to `/api/v1/ai/quotas/me` |
| `QuotaUsageCard` | Embedded in `DesignerWorkspace` showing actual quota values & UTC resets (no invented credits/prices/upgrades) |
| `/admin/ai-usage` (`AdminAiUsagePanel`) | Protected gated UI rendering locked placeholders with zero fabricated charts or service-role queries |

---

## 5. Known Limitations & Blockers

1. **Missing `PART 12.12` Prerequisite:** `docs/AI_DESIGN_LIBRARY_AND_SHARING.md` does not exist in this repository (not yet built).
2. **No Trusted Admin RBAC System:** Administrative mutations and monitoring dashboards stay strictly fail-closed until a verified server-side role system is approved and implemented.
3. **Unverified Provider Pricing:** Seeded tariff rows remain inactive (`verified_at = NULL`, `is_active = false`) until official invoice metering during authorized PoC.
4. **Live PostgreSQL & Redis Concurrency Testing Pending:** Migration `20261219000300` has not been applied to a live Supabase PostgreSQL database (`supabase` CLI and `.env` credentials are absent). Thread-pool concurrency tests passed in Python memory only; multi-process PostgreSQL transaction contention verification remains pending.
5. **External Notification Delivery:** Alerts persist internally; email/Slack/SMS delivery is not configured.
6. **Future Billing Boundary:** Stripe/Razorpay, subscriptions, checkout, tax invoices, and credit purchases are explicitly deferred.
