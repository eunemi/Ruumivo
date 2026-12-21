-- Transactional verification script for PART 14.8 (`is_locked` & RLS isolation).
-- Executes inside a rollback transaction — safe to run against a staging/local DB.
BEGIN;

DO $$
DECLARE
  v_col_exists BOOLEAN;
  v_idx_exists BOOLEAN;
  v_rls_enabled BOOLEAN;
  v_anon_privs BOOLEAN;
  v_auth_write BOOLEAN;
BEGIN
  SELECT EXISTS (
    SELECT 1 FROM information_schema.columns
    WHERE table_schema = 'public'
      AND table_name = 'room_budget_items'
      AND column_name = 'is_locked'
      AND is_nullable = 'NO'
      AND column_default = 'false'
  ) INTO v_col_exists;
  IF NOT v_col_exists THEN
    RAISE EXCEPTION 'FAIL: public.room_budget_items.is_locked BOOLEAN NOT NULL DEFAULT false missing';
  END IF;

  SELECT EXISTS (
    SELECT 1 FROM pg_indexes
    WHERE schemaname = 'public'
      AND tablename = 'room_budget_items'
      AND indexname = 'idx_rbi_plan_unlocked_planned'
  ) INTO v_idx_exists;
  IF NOT v_idx_exists THEN
    RAISE EXCEPTION 'FAIL: idx_rbi_plan_unlocked_planned index missing';
  END IF;

  SELECT relrowsecurity INTO v_rls_enabled
  FROM pg_class c
  JOIN pg_namespace n ON n.oid = c.relnamespace
  WHERE n.nspname = 'public' AND c.relname = 'room_budget_items';
  IF NOT COALESCE(v_rls_enabled, false) THEN
    RAISE EXCEPTION 'FAIL: RLS is not enabled on public.room_budget_items';
  END IF;

  SELECT (
    has_table_privilege('anon', 'public.room_budget_items', 'SELECT')
    OR has_table_privilege('anon', 'public.room_budget_items', 'INSERT')
    OR has_table_privilege('anon', 'public.room_budget_items', 'UPDATE')
    OR has_table_privilege('anon', 'public.room_budget_items', 'DELETE')
  ) INTO v_anon_privs;
  IF v_anon_privs THEN
    RAISE EXCEPTION 'FAIL: anon unexpectedly has privileges on public.room_budget_items';
  END IF;

  SELECT (
    has_table_privilege('authenticated', 'public.room_budget_items', 'INSERT')
    OR has_table_privilege('authenticated', 'public.room_budget_items', 'UPDATE')
    OR has_table_privilege('authenticated', 'public.room_budget_items', 'DELETE')
  ) INTO v_auth_write;
  IF v_auth_write THEN
    RAISE EXCEPTION 'FAIL: authenticated unexpectedly has direct write privileges on public.room_budget_items';
  END IF;
END;
$$;

ROLLBACK;
