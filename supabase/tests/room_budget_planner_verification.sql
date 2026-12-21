-- Verification script for PART 14.7 Room Budget Planner migration.
-- Execute inside a transaction on PostgreSQL 15+ after applying all migrations.

BEGIN;

DO $$
DECLARE
  v_cnt INTEGER;
BEGIN
  SELECT COUNT(*) INTO v_cnt
  FROM information_schema.tables
  WHERE table_schema = 'public'
    AND table_name IN ('room_budget_plans', 'room_budget_allocations', 'room_budget_items');

  IF v_cnt <> 3 THEN
    RAISE EXCEPTION 'Expected 3 room budget tables, found %', v_cnt;
  END IF;

  SELECT COUNT(*) INTO v_cnt
  FROM pg_class c
  JOIN pg_namespace n ON n.oid = c.relnamespace
  WHERE n.nspname = 'public'
    AND c.relname IN ('room_budget_plans', 'room_budget_allocations', 'room_budget_items')
    AND c.relrowsecurity = true;

  IF v_cnt <> 3 THEN
    RAISE EXCEPTION 'Expected RLS enabled on all 3 room budget tables, found %', v_cnt;
  END IF;
END;
$$;

ROLLBACK;
