-- Live PostgreSQL verification script for PART 12.13 (AI Cost Controls & Quotas Engine).
-- Execute ONLY against an authorized development/staging Supabase database:
--   psql "$SUPABASE_DB_URL" -v ON_ERROR_STOP=1 -f supabase/tests/ai_cost_controls_verification.sql

DO $$
DECLARE
  v_tbl TEXT;
  v_rls BOOLEAN;
  v_anon_privs INTEGER;
  v_auth_write_privs INTEGER;
  v_active_unverified INTEGER;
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
    SELECT relrowsecurity INTO v_rls FROM pg_class WHERE oid = v_tbl::regclass;
    IF NOT COALESCE(v_rls, false) THEN
      RAISE EXCEPTION 'RLS not enabled on %', v_tbl;
    END IF;

    SELECT COUNT(*) INTO v_anon_privs
    FROM information_schema.role_table_grants
    WHERE table_schema = split_part(v_tbl, '.', 1)
      AND table_name = split_part(v_tbl, '.', 2)
      AND grantee = 'anon';
    IF v_anon_privs > 0 THEN
      RAISE EXCEPTION 'anon must hold zero privileges on %', v_tbl;
    END IF;

    SELECT COUNT(*) INTO v_auth_write_privs
    FROM information_schema.role_table_grants
    WHERE table_schema = split_part(v_tbl, '.', 1)
      AND table_name = split_part(v_tbl, '.', 2)
      AND grantee = 'authenticated'
      AND privilege_type IN ('INSERT', 'UPDATE', 'DELETE', 'TRUNCATE');
    IF v_auth_write_privs > 0 THEN
      RAISE EXCEPTION 'authenticated must hold zero write privileges on %', v_tbl;
    END IF;
  END LOOP;

  SELECT COUNT(*) INTO v_active_unverified
  FROM public.ai_provider_pricing
  WHERE is_active = true AND verified_at IS NULL;
  IF v_active_unverified > 0 THEN
    RAISE EXCEPTION 'Active pricing row missing verified_at timestamp!';
  END IF;

  RAISE NOTICE 'PART 12.13 RLS, grants, append-only & pricing invariants verified.';
END;
$$;
