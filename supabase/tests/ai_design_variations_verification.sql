-- Live PostgreSQL verification script for PART 12.11 (Multiple AI Design Variations Engine).
-- Execute ONLY against an authorized development/staging Supabase database:
--   psql "$SUPABASE_DB_URL" -v ON_ERROR_STOP=1 -f supabase/tests/ai_design_variations_verification.sql

DO $$
DECLARE
  v_rls_enabled BOOLEAN;
  v_anon_privs INTEGER;
  v_auth_write_privs INTEGER;
BEGIN
  SELECT relrowsecurity
    INTO v_rls_enabled
  FROM pg_class
  WHERE oid = 'public.design_generation_variations'::regclass;

  IF NOT COALESCE(v_rls_enabled, false) THEN
    RAISE EXCEPTION 'RLS is not enabled on public.design_generation_variations';
  END IF;

  SELECT COUNT(*)
    INTO v_anon_privs
  FROM information_schema.role_table_grants
  WHERE table_schema = 'public'
    AND table_name = 'design_generation_variations'
    AND grantee = 'anon';

  IF v_anon_privs > 0 THEN
    RAISE EXCEPTION 'anon must hold zero privileges on public.design_generation_variations';
  END IF;

  SELECT COUNT(*)
    INTO v_auth_write_privs
  FROM information_schema.role_table_grants
  WHERE table_schema = 'public'
    AND table_name = 'design_generation_variations'
    AND grantee = 'authenticated'
    AND privilege_type IN ('INSERT', 'UPDATE', 'DELETE', 'TRUNCATE');

  IF v_auth_write_privs > 0 THEN
    RAISE EXCEPTION 'authenticated must hold SELECT-only privileges on public.design_generation_variations';
  END IF;

  IF NOT EXISTS (
    SELECT 1 FROM pg_constraint
    WHERE conname = 'uq_design_gen_variations_req_index'
      AND conrelid = 'public.design_generation_variations'::regclass
  ) THEN
    RAISE EXCEPTION 'Missing unique constraint uq_design_gen_variations_req_index';
  END IF;

  IF NOT EXISTS (
    SELECT 1 FROM pg_constraint
    WHERE conname = 'uq_design_gen_variations_design'
      AND conrelid = 'public.design_generation_variations'::regclass
  ) THEN
    RAISE EXCEPTION 'Missing unique constraint uq_design_gen_variations_design';
  END IF;

  IF NOT EXISTS (
    SELECT 1 FROM pg_indexes
    WHERE schemaname = 'public'
      AND tablename = 'ai_provider_operations'
      AND indexname = 'uq_ai_provider_ops_one_active_per_request_type_var'
  ) THEN
    RAISE EXCEPTION 'Missing index uq_ai_provider_ops_one_active_per_request_type_var';
  END IF;

  RAISE NOTICE 'PART 12.11 schema, RLS, grant, and uniqueness checks passed.';
END;
$$;
