-- Transactional verification script for PART 14.10 shopping lists & partial budget purchases.
BEGIN;

DO $$
DECLARE
  v_col BOOLEAN;
  v_rls INT;
  v_anon BOOLEAN;
  v_auth_write BOOLEAN;
BEGIN
  SELECT EXISTS (
    SELECT 1 FROM information_schema.columns
    WHERE table_schema = 'public' AND table_name = 'room_budget_items'
      AND column_name = 'purchased_quantity'
  ) INTO v_col;
  IF NOT v_col THEN
    RAISE EXCEPTION 'FAIL: room_budget_items.purchased_quantity missing';
  END IF;

  SELECT COUNT(*) INTO v_rls
  FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
  WHERE n.nspname = 'public'
    AND c.relname IN ('room_shopping_lists', 'room_shopping_list_items', 'shopping_list_purchase_records')
    AND c.relrowsecurity = true;
  IF v_rls <> 3 THEN
    RAISE EXCEPTION 'FAIL: RLS not enabled on all 3 shopping list tables (got %)', v_rls;
  END IF;

  SELECT (
    has_table_privilege('anon', 'public.room_shopping_lists', 'SELECT')
    OR has_table_privilege('anon', 'public.room_shopping_list_items', 'SELECT')
    OR has_table_privilege('anon', 'public.shopping_list_purchase_records', 'SELECT')
  ) INTO v_anon;
  IF v_anon THEN
    RAISE EXCEPTION 'FAIL: anon unexpectedly has SELECT on shopping list tables';
  END IF;

  SELECT (
    has_table_privilege('authenticated', 'public.room_shopping_lists', 'INSERT')
    OR has_table_privilege('authenticated', 'public.room_shopping_list_items', 'INSERT')
    OR has_table_privilege('authenticated', 'public.shopping_list_purchase_records', 'INSERT')
  ) INTO v_auth_write;
  IF v_auth_write THEN
    RAISE EXCEPTION 'FAIL: authenticated unexpectedly has direct INSERT on shopping list tables';
  END IF;
END;
$$;

ROLLBACK;
