-- Ruumivo AI Generation Cost Controls and Quotas Engine Migration (PART 12.13)
-- Scope:
--   1. Extend `public.ai_usage_records` (no competing authoritative usage ledger) with
--      variation/job links, pricing version reference, cost verification status & reconciliation time.
--   2. Create versioned `public.ai_provider_pricing` (zero active unverified tariffs).
--   3. Create `public.ai_quota_policies`, `public.user_ai_entitlements`, `public.ai_quota_usage`.
--   4. Create append-only credit entitlement ledger (`public.ai_credit_accounts`, `public.ai_credit_ledger`).
--   5. Create `public.ai_spending_reservations` (parent/child allocations, zero double-counting).
--   6. Create `public.ai_global_budget_windows`, `public.ai_spending_alerts`,
--      `public.ai_admin_audit_events`, and `public.ai_runtime_controls` (fail-closed defaults).
--   7. Provide atomic `service_role`-only SECURITY DEFINER RPCs with locked search_path = ''.
--   8. Enforce strict RLS (zero client writes anywhere; zero client access to global finances/pricing).

-- ---------------------------------------------------------------------------
-- 1. Versioned Provider Pricing Registry (zero unverified active prices)
-- ---------------------------------------------------------------------------
CREATE TABLE public.ai_provider_pricing (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  provider TEXT NOT NULL,
  model TEXT NOT NULL,
  operation_type TEXT NOT NULL,
  pricing_version TEXT NOT NULL,
  billing_currency TEXT NOT NULL DEFAULT 'USD',
  pricing_unit TEXT NOT NULL,
  pricing_rules JSONB NOT NULL,
  effective_from TIMESTAMPTZ NOT NULL,
  effective_until TIMESTAMPTZ NULL,
  source_reference TEXT NULL,
  verified_at TIMESTAMPTZ NULL,
  is_active BOOLEAN NOT NULL DEFAULT false,
  created_at TIMESTAMPTZ NOT NULL DEFAULT pg_catalog.now(),

  CONSTRAINT ai_pricing_op_type_valid CHECK (
    operation_type IN ('room_analysis', 'image_generation', 'image_editing', 'geometry_evaluation')
  ),
  CONSTRAINT ai_pricing_currency_valid CHECK (
    billing_currency ~ '^[A-Z]{3}$'
  ),
  CONSTRAINT ai_pricing_unit_valid CHECK (
    pricing_unit IN ('per_request', 'per_image', 'per_million_tokens', 'hybrid')
  ),
  CONSTRAINT ai_pricing_active_requires_verified CHECK (
    NOT is_active OR verified_at IS NOT NULL
  ),
  CONSTRAINT ai_pricing_window_valid CHECK (
    effective_until IS NULL OR effective_until > effective_from
  ),
  CONSTRAINT ai_pricing_rules_safe CHECK (
    pg_catalog.jsonb_typeof(pricing_rules) = 'object'
    AND NOT public.jsonb_has_disallowed_persistence_content(pricing_rules)
  ),
  CONSTRAINT uq_ai_provider_pricing_version UNIQUE (provider, model, operation_type, pricing_version)
);

CREATE UNIQUE INDEX uq_ai_provider_pricing_one_active
  ON public.ai_provider_pricing (provider, model, operation_type)
  WHERE is_active = true;

-- Reference pricing rows seeded as INACTIVE (verified_at = NULL) until PoC invoice metering.
INSERT INTO public.ai_provider_pricing (
  provider, model, operation_type, pricing_version, billing_currency, pricing_unit,
  pricing_rules, effective_from, source_reference, verified_at, is_active
)
VALUES
  (
    'vertex_ai', 'gemini-2.5-flash', 'room_analysis', 'ref-2026-12-17', 'USD', 'per_million_tokens',
    '{"input_per_million":"0.30","output_per_million":"2.50","status":"unverified_reference_only"}'::jsonb,
    '2026-12-17T00:00:00Z'::timestamptz, 'docs/AI_COST_ESTIMATION.md', NULL, false
  ),
  (
    'vertex_ai', 'gemini-3.1-flash-image', 'image_generation', 'ref-2026-12-17', 'USD', 'per_image',
    '{"base_per_image":"0.0450","conservative_per_image":"0.0672","status":"unverified_reference_only"}'::jsonb,
    '2026-12-17T00:00:00Z'::timestamptz, 'docs/AI_COST_ESTIMATION.md', NULL, false
  )
ON CONFLICT (provider, model, operation_type, pricing_version) DO NOTHING;

-- ---------------------------------------------------------------------------
-- 2. Extend existing public.ai_usage_records (single authoritative ledger)
-- ---------------------------------------------------------------------------
ALTER TABLE public.ai_usage_records
  ADD COLUMN IF NOT EXISTS variation_id UUID NULL REFERENCES public.design_generation_variations(id) ON DELETE SET NULL,
  ADD COLUMN IF NOT EXISTS background_job_id UUID NULL REFERENCES public.background_jobs(id) ON DELETE SET NULL,
  ADD COLUMN IF NOT EXISTS pricing_version_id UUID NULL REFERENCES public.ai_provider_pricing(id) ON DELETE SET NULL,
  ADD COLUMN IF NOT EXISTS cost_verification_status TEXT NOT NULL DEFAULT 'estimated',
  ADD COLUMN IF NOT EXISTS reconciled_at TIMESTAMPTZ NULL;

ALTER TABLE public.ai_usage_records
  DROP CONSTRAINT IF EXISTS ai_usage_cost_verification_valid;

ALTER TABLE public.ai_usage_records
  ADD CONSTRAINT ai_usage_cost_verification_valid CHECK (
    cost_verification_status IN (
      'estimated',
      'provider_reported',
      'calculated',
      'confirmed_billed',
      'unknown'
    )
  );

-- ---------------------------------------------------------------------------
-- 3. Quota Policies, Entitlements & Window Usage (UTC windows)
-- ---------------------------------------------------------------------------
CREATE TABLE public.ai_quota_policies (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  policy_key TEXT NOT NULL,
  policy_version TEXT NOT NULL,
  max_requests_per_day INTEGER NOT NULL CHECK (max_requests_per_day >= 0),
  max_designs_per_day INTEGER NOT NULL CHECK (max_designs_per_day >= 0),
  max_requests_per_month INTEGER NOT NULL CHECK (max_requests_per_month >= 0),
  max_designs_per_month INTEGER NOT NULL CHECK (max_designs_per_month >= 0),
  max_variations_per_request INTEGER NOT NULL CHECK (max_variations_per_request BETWEEN 1 AND 4),
  max_concurrent_groups INTEGER NOT NULL CHECK (max_concurrent_groups >= 0),
  max_pending_groups INTEGER NOT NULL CHECK (max_pending_groups >= 0),
  max_billable_ops_per_request INTEGER NOT NULL CHECK (max_billable_ops_per_request >= 1),
  credits_per_design INTEGER NOT NULL DEFAULT 0 CHECK (credits_per_design >= 0),
  max_user_spend_usd NUMERIC(14, 6) NULL CHECK (max_user_spend_usd IS NULL OR max_user_spend_usd >= 0),
  is_default BOOLEAN NOT NULL DEFAULT false,
  is_active BOOLEAN NOT NULL DEFAULT true,
  effective_from TIMESTAMPTZ NOT NULL DEFAULT pg_catalog.now(),
  effective_until TIMESTAMPTZ NULL,
  created_at TIMESTAMPTZ NOT NULL DEFAULT pg_catalog.now(),
  CONSTRAINT uq_ai_quota_policies_key_ver UNIQUE (policy_key, policy_version)
);

-- Proposed development defaults (NOT commercial plan limits; missing spend cap stays fail-closed).
INSERT INTO public.ai_quota_policies (
  policy_key, policy_version, max_requests_per_day, max_designs_per_day,
  max_requests_per_month, max_designs_per_month, max_variations_per_request,
  max_concurrent_groups, max_pending_groups, max_billable_ops_per_request,
  credits_per_design, max_user_spend_usd, is_default, is_active
)
VALUES (
  'dev_default', 'v1', 3, 6, 30, 30, 4, 1, 2, 6, 0, NULL, true, true
)
ON CONFLICT (policy_key, policy_version) DO NOTHING;

CREATE TABLE public.user_ai_entitlements (
  user_id UUID PRIMARY KEY REFERENCES auth.users(id) ON DELETE CASCADE,
  policy_id UUID NOT NULL REFERENCES public.ai_quota_policies(id) ON DELETE RESTRICT,
  credits_enabled BOOLEAN NOT NULL DEFAULT false,
  max_user_spend_override_usd NUMERIC(14, 6) NULL CHECK (max_user_spend_override_usd IS NULL OR max_user_spend_override_usd >= 0),
  is_suspended BOOLEAN NOT NULL DEFAULT false,
  reason TEXT NULL,
  updated_by UUID NULL,
  updated_at TIMESTAMPTZ NOT NULL DEFAULT pg_catalog.now()
);

CREATE TABLE public.ai_quota_usage (
  user_id UUID NOT NULL REFERENCES auth.users(id) ON DELETE CASCADE,
  window_type TEXT NOT NULL CHECK (window_type IN ('day_utc', 'month_utc')),
  window_start DATE NOT NULL,
  requests_used INTEGER NOT NULL DEFAULT 0 CHECK (requests_used >= 0),
  designs_used INTEGER NOT NULL DEFAULT 0 CHECK (designs_used >= 0),
  reserved_requests INTEGER NOT NULL DEFAULT 0 CHECK (reserved_requests >= 0),
  reserved_designs INTEGER NOT NULL DEFAULT 0 CHECK (reserved_designs >= 0),
  updated_at TIMESTAMPTZ NOT NULL DEFAULT pg_catalog.now(),
  PRIMARY KEY (user_id, window_type, window_start)
);

-- ---------------------------------------------------------------------------
-- 4. Internal Credit Entitlement Accounts & Append-Only Ledger
-- ---------------------------------------------------------------------------
CREATE TABLE public.ai_credit_accounts (
  user_id UUID PRIMARY KEY REFERENCES auth.users(id) ON DELETE CASCADE,
  available_credits INTEGER NOT NULL DEFAULT 0 CHECK (available_credits >= 0),
  reserved_credits INTEGER NOT NULL DEFAULT 0 CHECK (reserved_credits >= 0),
  lifetime_granted INTEGER NOT NULL DEFAULT 0 CHECK (lifetime_granted >= 0),
  updated_at TIMESTAMPTZ NOT NULL DEFAULT pg_catalog.now()
);

CREATE TABLE public.ai_credit_ledger (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  event_key TEXT NOT NULL UNIQUE,
  user_id UUID NOT NULL REFERENCES auth.users(id) ON DELETE CASCADE,
  entry_type TEXT NOT NULL CHECK (
    entry_type IN ('grant', 'reserve', 'consume', 'release', 'expire', 'authorized_adjustment')
  ),
  amount INTEGER NOT NULL CHECK (amount > 0),
  balance_after_available INTEGER NOT NULL CHECK (balance_after_available >= 0),
  balance_after_reserved INTEGER NOT NULL CHECK (balance_after_reserved >= 0),
  generation_request_id UUID NULL REFERENCES public.design_generation_requests(id) ON DELETE SET NULL,
  operation_id UUID NULL,
  reason TEXT NOT NULL CHECK (pg_catalog.char_length(pg_catalog.btrim(reason)) BETWEEN 3 AND 240),
  actor_id UUID NULL,
  created_at TIMESTAMPTZ NOT NULL DEFAULT pg_catalog.now()
);

CREATE OR REPLACE FUNCTION public.prevent_append_only_ledger_mutation()
RETURNS TRIGGER
LANGUAGE plpgsql
SET search_path = ''
AS $$
BEGIN
  RAISE EXCEPTION 'Append-only financial/audit table % cannot be modified or deleted.', TG_TABLE_NAME;
END;
$$;

CREATE TRIGGER trg_ai_credit_ledger_append_only
  BEFORE UPDATE OR DELETE ON public.ai_credit_ledger
  FOR EACH ROW
  EXECUTE FUNCTION public.prevent_append_only_ledger_mutation();

-- ---------------------------------------------------------------------------
-- 5. Atomic Monetary Spending Reservations
-- ---------------------------------------------------------------------------
CREATE TABLE public.ai_spending_reservations (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  user_id UUID NOT NULL REFERENCES auth.users(id) ON DELETE CASCADE,
  generation_request_id UUID NOT NULL REFERENCES public.design_generation_requests(id) ON DELETE CASCADE,
  operation_id UUID NULL,
  parent_reservation_id UUID NULL REFERENCES public.ai_spending_reservations(id) ON DELETE RESTRICT,
  pricing_version_id UUID NULL REFERENCES public.ai_provider_pricing(id) ON DELETE RESTRICT,
  policy_version_id UUID NULL REFERENCES public.ai_quota_policies(id) ON DELETE RESTRICT,
  currency TEXT NOT NULL DEFAULT 'USD' CHECK (currency ~ '^[A-Z]{3}$'),
  reserved_amount NUMERIC(14, 6) NOT NULL CHECK (reserved_amount >= 0),
  reconciled_amount NUMERIC(14, 6) NULL CHECK (reconciled_amount IS NULL OR reconciled_amount >= 0),
  overage_amount NUMERIC(14, 6) NOT NULL DEFAULT 0 CHECK (overage_amount >= 0),
  reservation_status TEXT NOT NULL DEFAULT 'reserved' CHECK (
    reservation_status IN ('reserved', 'partially_settled', 'settled', 'released', 'reconciliation_required')
  ),
  expires_at TIMESTAMPTZ NOT NULL,
  settled_at TIMESTAMPTZ NULL,
  created_at TIMESTAMPTZ NOT NULL DEFAULT pg_catalog.now(),
  updated_at TIMESTAMPTZ NOT NULL DEFAULT pg_catalog.now()
);

CREATE UNIQUE INDEX uq_ai_spend_res_operation
  ON public.ai_spending_reservations (operation_id)
  WHERE operation_id IS NOT NULL;

CREATE UNIQUE INDEX uq_ai_spend_res_parent_group
  ON public.ai_spending_reservations (generation_request_id)
  WHERE parent_reservation_id IS NULL AND operation_id IS NULL;

-- ---------------------------------------------------------------------------
-- 6. Global Budgets, Runtime Controls, Alerts & Admin Audit Log
-- ---------------------------------------------------------------------------
CREATE TABLE public.ai_global_budget_windows (
  window_scope TEXT NOT NULL,
  window_start DATE NOT NULL,
  currency TEXT NOT NULL DEFAULT 'USD' CHECK (currency ~ '^[A-Z]{3}$'),
  budget_limit NUMERIC(14, 6) NOT NULL CHECK (budget_limit >= 0),
  accounted_spend NUMERIC(14, 6) NOT NULL DEFAULT 0 CHECK (accounted_spend >= 0),
  outstanding_reservations NUMERIC(14, 6) NOT NULL DEFAULT 0 CHECK (outstanding_reservations >= 0),
  unresolved_spend NUMERIC(14, 6) NOT NULL DEFAULT 0 CHECK (unresolved_spend >= 0),
  emergency_disabled BOOLEAN NOT NULL DEFAULT true,
  updated_at TIMESTAMPTZ NOT NULL DEFAULT pg_catalog.now(),
  PRIMARY KEY (window_scope, window_start)
);

CREATE TABLE public.ai_runtime_controls (
  control_id TEXT PRIMARY KEY CHECK (control_id = 'global'),
  emergency_disable BOOLEAN NOT NULL DEFAULT true,
  vision_enabled BOOLEAN NOT NULL DEFAULT false,
  image_generation_enabled BOOLEAN NOT NULL DEFAULT false,
  reason TEXT NULL,
  updated_by UUID NULL,
  updated_at TIMESTAMPTZ NOT NULL DEFAULT pg_catalog.now()
);

INSERT INTO public.ai_runtime_controls (control_id, emergency_disable, vision_enabled, image_generation_enabled, reason)
VALUES ('global', true, false, false, 'Fail-closed initial default prior to PART 12.14 audit and approval.')
ON CONFLICT (control_id) DO NOTHING;

CREATE TABLE public.ai_spending_alerts (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  alert_key TEXT NOT NULL UNIQUE,
  alert_type TEXT NOT NULL,
  severity TEXT NOT NULL CHECK (severity IN ('info', 'warning', 'critical')),
  threshold_pct INTEGER NULL CHECK (threshold_pct IS NULL OR threshold_pct IN (50, 80, 90, 100)),
  window_scope TEXT NULL,
  summary TEXT NOT NULL,
  acknowledged_at TIMESTAMPTZ NULL,
  created_at TIMESTAMPTZ NOT NULL DEFAULT pg_catalog.now()
);

CREATE TABLE public.ai_admin_audit_events (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  actor_id UUID NULL,
  action TEXT NOT NULL,
  target_scope TEXT NOT NULL,
  previous_state JSONB NULL,
  new_state JSONB NULL,
  reason TEXT NOT NULL CHECK (pg_catalog.char_length(pg_catalog.btrim(reason)) BETWEEN 3 AND 400),
  created_at TIMESTAMPTZ NOT NULL DEFAULT pg_catalog.now()
);

CREATE TRIGGER trg_ai_admin_audit_append_only
  BEFORE UPDATE OR DELETE ON public.ai_admin_audit_events
  FOR EACH ROW
  EXECUTE FUNCTION public.prevent_append_only_ledger_mutation();

-- ---------------------------------------------------------------------------
-- 7. Strict Row Level Security & Least-Privilege Grants
-- ---------------------------------------------------------------------------
DO $$
DECLARE
  v_tbl TEXT;
BEGIN
  FOREACH v_tbl IN ARRAY ARRAY[
    'public.ai_provider_pricing',
    'public.ai_quota_policies',
    'public.user_ai_entitlements',
    'public.ai_quota_usage',
    'public.ai_credit_accounts',
    'public.ai_credit_ledger',
    'public.ai_spending_reservations',
    'public.ai_global_budget_windows',
    'public.ai_runtime_controls',
    'public.ai_spending_alerts',
    'public.ai_admin_audit_events'
  ]
  LOOP
    EXECUTE pg_catalog.format('ALTER TABLE %s ENABLE ROW LEVEL SECURITY;', v_tbl);
    EXECUTE pg_catalog.format('REVOKE ALL ON TABLE %s FROM PUBLIC, anon, authenticated;', v_tbl);
  END LOOP;
END;
$$;

-- Authenticated users may read ONLY their own entitlements, quota usage, credit account, and ledger.
GRANT SELECT ON TABLE public.user_ai_entitlements TO authenticated;
GRANT SELECT ON TABLE public.ai_quota_usage TO authenticated;
GRANT SELECT ON TABLE public.ai_credit_accounts TO authenticated;
GRANT SELECT ON TABLE public.ai_credit_ledger TO authenticated;

CREATE POLICY user_ai_entitlements_select_own
  ON public.user_ai_entitlements FOR SELECT TO authenticated
  USING ((SELECT auth.uid()) = user_id);

CREATE POLICY ai_quota_usage_select_own
  ON public.ai_quota_usage FOR SELECT TO authenticated
  USING ((SELECT auth.uid()) = user_id);

CREATE POLICY ai_credit_accounts_select_own
  ON public.ai_credit_accounts FOR SELECT TO authenticated
  USING ((SELECT auth.uid()) = user_id);

CREATE POLICY ai_credit_ledger_select_own
  ON public.ai_credit_ledger FOR SELECT TO authenticated
  USING ((SELECT auth.uid()) = user_id);

-- ---------------------------------------------------------------------------
-- 8. Service-Role Atomic Authorization, Credit, Reconciliation & Alert RPCs
-- ---------------------------------------------------------------------------
CREATE OR REPLACE FUNCTION public.apply_ai_credit_ledger_event_atomic(
  p_event_key TEXT,
  p_user_id UUID,
  p_entry_type TEXT,
  p_amount INTEGER,
  p_reason TEXT,
  p_generation_request_id UUID DEFAULT NULL,
  p_operation_id UUID DEFAULT NULL,
  p_actor_id UUID DEFAULT NULL
)
RETURNS JSONB
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = ''
AS $$
DECLARE
  v_existing public.ai_credit_ledger%ROWTYPE;
  v_acct public.ai_credit_accounts%ROWTYPE;
  v_new_avail INTEGER;
  v_new_res INTEGER;
  v_new_life INTEGER;
  v_row public.ai_credit_ledger%ROWTYPE;
BEGIN
  IF p_amount IS NULL OR p_amount <= 0 THEN
    RETURN jsonb_build_object('outcome', 'invalid_amount');
  END IF;
  IF p_entry_type NOT IN ('grant', 'reserve', 'consume', 'release', 'expire', 'authorized_adjustment') THEN
    RETURN jsonb_build_object('outcome', 'invalid_entry_type');
  END IF;

  PERFORM pg_catalog.pg_advisory_xact_lock(
    pg_catalog.hashtext('ai_credit_acct'),
    pg_catalog.hashtext(p_user_id::text)
  );

  SELECT * INTO v_existing FROM public.ai_credit_ledger WHERE event_key = p_event_key LIMIT 1;
  IF FOUND THEN
    RETURN jsonb_build_object('outcome', 'idempotent_hit', 'entry', pg_catalog.to_jsonb(v_existing));
  END IF;

  INSERT INTO public.ai_credit_accounts (user_id) VALUES (p_user_id) ON CONFLICT (user_id) DO NOTHING;
  SELECT * INTO v_acct FROM public.ai_credit_accounts WHERE user_id = p_user_id FOR UPDATE;

  v_new_avail := v_acct.available_credits;
  v_new_res := v_acct.reserved_credits;
  v_new_life := v_acct.lifetime_granted;

  IF p_entry_type = 'grant' THEN
    v_new_avail := v_new_avail + p_amount;
    v_new_life := v_new_life + p_amount;
  ELSIF p_entry_type = 'reserve' THEN
    IF v_new_avail < p_amount THEN
      RETURN jsonb_build_object('outcome', 'insufficient_credits');
    END IF;
    v_new_avail := v_new_avail - p_amount;
    v_new_res := v_new_res + p_amount;
  ELSIF p_entry_type = 'consume' THEN
    IF v_new_res < p_amount THEN
      RETURN jsonb_build_object('outcome', 'insufficient_reserved');
    END IF;
    v_new_res := v_new_res - p_amount;
  ELSIF p_entry_type = 'release' THEN
    IF v_new_res < p_amount THEN
      RETURN jsonb_build_object('outcome', 'insufficient_reserved');
    END IF;
    v_new_res := v_new_res - p_amount;
    v_new_avail := v_new_avail + p_amount;
  ELSIF p_entry_type = 'expire' THEN
    IF v_new_avail < p_amount THEN
      RETURN jsonb_build_object('outcome', 'insufficient_credits');
    END IF;
    v_new_avail := v_new_avail - p_amount;
  ELSIF p_entry_type = 'authorized_adjustment' THEN
    v_new_avail := v_new_avail + p_amount;
  END IF;

  UPDATE public.ai_credit_accounts
  SET available_credits = v_new_avail,
      reserved_credits = v_new_res,
      lifetime_granted = v_new_life,
      updated_at = pg_catalog.now()
  WHERE user_id = p_user_id;

  INSERT INTO public.ai_credit_ledger (
    event_key, user_id, entry_type, amount,
    balance_after_available, balance_after_reserved,
    generation_request_id, operation_id, reason, actor_id
  )
  VALUES (
    p_event_key, p_user_id, p_entry_type, p_amount,
    v_new_avail, v_new_res,
    p_generation_request_id, p_operation_id, p_reason, p_actor_id
  )
  RETURNING * INTO v_row;

  RETURN jsonb_build_object('outcome', 'applied', 'entry', pg_catalog.to_jsonb(v_row));
END;
$$;

CREATE OR REPLACE FUNCTION public.record_ai_spending_alert_dedup(
  p_alert_key TEXT,
  p_alert_type TEXT,
  p_severity TEXT,
  p_threshold_pct INTEGER,
  p_window_scope TEXT,
  p_summary TEXT
)
RETURNS JSONB
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = ''
AS $$
DECLARE
  v_row public.ai_spending_alerts%ROWTYPE;
BEGIN
  INSERT INTO public.ai_spending_alerts (
    alert_key, alert_type, severity, threshold_pct, window_scope, summary
  )
  VALUES (
    p_alert_key, p_alert_type, p_severity, p_threshold_pct, p_window_scope, p_summary
  )
  ON CONFLICT (alert_key) DO NOTHING
  RETURNING * INTO v_row;

  IF NOT FOUND THEN
    RETURN jsonb_build_object('outcome', 'duplicate_skipped');
  END IF;
  RETURN jsonb_build_object('outcome', 'created', 'alert', pg_catalog.to_jsonb(v_row));
END;
$$;

CREATE OR REPLACE FUNCTION public.reconcile_ai_reservation_atomic(
  p_reservation_id UUID,
  p_reconciled_amount NUMERIC,
  p_outcome_status TEXT
)
RETURNS JSONB
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = ''
AS $$
DECLARE
  v_res public.ai_spending_reservations%ROWTYPE;
  v_overage NUMERIC(14, 6) := 0;
BEGIN
  IF p_outcome_status NOT IN ('settled', 'partially_settled', 'released', 'reconciliation_required') THEN
    RETURN jsonb_build_object('outcome', 'invalid_status');
  END IF;

  SELECT * INTO v_res FROM public.ai_spending_reservations WHERE id = p_reservation_id FOR UPDATE;
  IF NOT FOUND THEN
    RETURN jsonb_build_object('outcome', 'not_found');
  END IF;

  -- Idempotent return if already settled/released with final status.
  IF v_res.reservation_status IN ('settled', 'released') THEN
    RETURN jsonb_build_object('outcome', 'already_finalized', 'reservation', pg_catalog.to_jsonb(v_res));
  END IF;

  IF p_outcome_status = 'reconciliation_required' THEN
    UPDATE public.ai_spending_reservations
    SET reservation_status = 'reconciliation_required',
        updated_at = pg_catalog.now()
    WHERE id = p_reservation_id
    RETURNING * INTO v_res;
    RETURN jsonb_build_object('outcome', 'marked_uncertain', 'reservation', pg_catalog.to_jsonb(v_res));
  END IF;

  IF p_reconciled_amount IS NOT NULL AND p_reconciled_amount > v_res.reserved_amount THEN
    v_overage := p_reconciled_amount - v_res.reserved_amount;
  END IF;

  UPDATE public.ai_spending_reservations
  SET reservation_status = p_outcome_status,
      reconciled_amount = COALESCE(p_reconciled_amount, reconciled_amount),
      overage_amount = v_overage,
      settled_at = CASE WHEN p_outcome_status IN ('settled', 'released') THEN pg_catalog.now() ELSE settled_at END,
      updated_at = pg_catalog.now()
  WHERE id = p_reservation_id
  RETURNING * INTO v_res;

  RETURN jsonb_build_object('outcome', 'reconciled', 'reservation', pg_catalog.to_jsonb(v_res));
END;
$$;

REVOKE ALL ON FUNCTION public.apply_ai_credit_ledger_event_atomic(TEXT, UUID, TEXT, INTEGER, TEXT, UUID, UUID, UUID) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.apply_ai_credit_ledger_event_atomic(TEXT, UUID, TEXT, INTEGER, TEXT, UUID, UUID, UUID) TO service_role;

REVOKE ALL ON FUNCTION public.record_ai_spending_alert_dedup(TEXT, TEXT, TEXT, INTEGER, TEXT, TEXT) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.record_ai_spending_alert_dedup(TEXT, TEXT, TEXT, INTEGER, TEXT, TEXT) TO service_role;

REVOKE ALL ON FUNCTION public.reconcile_ai_reservation_atomic(UUID, NUMERIC, TEXT) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.reconcile_ai_reservation_atomic(UUID, NUMERIC, TEXT) TO service_role;
