# Ruumivo — AI Operations & Incident Runbook (`PART 12.14`)

> **Status:** Operational guidance authored offline — **live drills remain untested** until authorized dev/staging infrastructure is provisioned. Never run destructive restoration commands against production without explicit approval.

---

## 1. Emergency AI Shutdown & Controlled Enablement

### Immediate Shutdown (Fail-Closed)
1. Set environment flags on API and Worker services and restart:
   - `AI_GENERATION_EMERGENCY_DISABLE=true`
   - `AI_ENABLED=false`
   - `AI_VISION_ENABLED=false`
   - `AI_IMAGE_GENERATION_ENABLED=false`
2. Once live PostgreSQL is provisioned, also set `public.ai_runtime_controls.emergency_disable = true` with an audit reason.
3. **Expected Impact:** Blocks all new submissions, queued jobs starting new billable steps, and running workflows dispatching subsequent variation steps. Preserves existing designs, usage records, and reconciliation access.
4. **Limitation:** Cannot recall already-dispatched external HTTP calls already in flight at the AI vendor.

### Controlled Enablement Checklist
Only enable after all `P0` gates in [AI_PRODUCTION_READINESS.md](./AI_PRODUCTION_READINESS.md) pass:
verified provider pricing (`verified_at IS NOT NULL`), hard cloud vendor spending cap, active `ai_spending_ceilings` row, verified DPDP consent policy version, and approved live test budget.

---

## 2. Outage & Recovery Procedures

| Incident | Immediate Action | Recovery Check |
|---|---|---|
| **AI Provider Outage / 429** | Keep `max_retries=0` (no automatic billable retry storm); flip `AI_IMAGE_GENERATION_ENABLED=false` if sustained | Monitor provider status page; confirm zero stuck `submitted` rows before re-enabling |
| **Redis Outage** | PostgreSQL remains authoritative (`pending_enqueue` / `dispatch_failed`); durable spending reservations stay intact | Restore Redis, run `GenerationRecoveryService.recover_undispatched(dry_run=True)` then `dry_run=False` |
| **PostgreSQL Outage** | API/worker fail closed (`503` / halt); do **not** bypass spending authorization | Confirm DB health, inspect `ai_provider_operations` for interrupted `reserved`/`submitted` rows |
| **Uncertain Provider Outcome** | Keep `reserved_cost_usd` locked (`outcome_uncertain=true`, `reconciliation_required`) | Manually verify vendor request ID / billing export before settling or releasing |
| **Spending Limit Exhaustion** | Do **not** auto-increase budgets; notify product owner for explicit ceiling review | Audit `ai_spending_alerts` and `ai_global_budget_windows` before any authorized top-up |
| **Reconciliation Backlog** | Run read-only diagnostics (`dry_run=True`); settle verified entries via `reconcile_ai_reservation_atomic` | Confirm overages recorded honestly without truncation |
| **Private Image Exposure** | Rotate Supabase `SERVICE_ROLE_KEY`/`SUPABASE_SECRET_KEY`, invalidate affected bucket policies, verify `public=false` | Confirm no signed URLs leaked in logs or CDN caches; escalate per incident policy |
| **Share Link Compromise** | *(Applies once `PART 12.12` ships)* Revoke share token hash immediately; note active signed URLs remain valid until TTL (`300s`) | Verify `404`/`410` on revoked link |
| **Credential Rotation** | Rotate keys in secret manager, roll API + worker instances, keep old credentials revoked | Confirm `/api/v1/health` and auth verification succeed |

---

## 3. Escalation & Rollback
- Escalate any confirmed cross-user data access, private image exposure, or unauthorized billing spike immediately to the project owner and security lead, activate emergency shutdown first, preserve sanitized request/operation IDs (never raw photos/prompts/keys), and roll back application deployments without dropping append-only financial/audit tables.
