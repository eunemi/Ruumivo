-- Transactional verification script for PART 14.9 (`furniture_wishlists` & RLS).
-- Runs cleanly inside BEGIN ... ROLLBACK.
BEGIN;

DO $$
DECLARE
  v_rls_fw BOOLEAN;
  v_rls_fwi BOOLEAN;
  v_uq_default BOOLEAN;
  v_uq_item BOOLEAN;
  v_anon_privs BOOLEAN;
  v_auth_write BOOLEAN;
BEGIN
  SELECT relrowsecurity INTO v_rls_fw
  FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
  WHERE n.nspname = 'public' AND c.relname = 'furniture_wishlists';

  SELECT relrowsecurity INTO v_rls_fwi
  FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
  WHERE n.nspname = 'public' AND c.relname = 'furniture_wishlist_items';

  IF NOT COALESCE(v_rls_fw, false) OR NOT COALESCE(v_rls_fwi, false) THEN
    RAISE EXCEPTION 'FAIL: RLS missing on wishlist tables';
  END IF;

  SELECT EXISTS (
    SELECT 1 FROM pg_indexes
    WHERE schemaname = 'public' AND tablename = 'furniture_wishlists' AND indexname = 'uq_fw_one_default_per_user'
  ) INTO v_uq_default;
  IF NOT v_uq_default THEN
    RAISE EXCEPTION 'FAIL: uq_fw_one_default_per_user missing';
  END IF;

  SELECT EXISTS (
    SELECT 1 FROM pg_indexes
    WHERE schemaname = 'public' AND tablename = 'furniture_wishlist_items' AND indexname = 'uq_fwi_wishlist_product_variant'
  ) INTO v_uq_item;
  IF NOT v_uq_item THEN
    RAISE EXCEPTION 'FAIL: uq_fwi_wishlist_product_variant missing';
  END IF;

  SELECT (
    has_table_privilege('anon', 'public.furniture_wishlists', 'SELECT')
    OR has_table_privilege('anon', 'public.furniture_wishlist_items', 'SELECT')
    OR has_table_privilege('anon', 'public.furniture_wishlists', 'INSERT')
    OR has_table_privilege('anon', 'public.furniture_wishlist_items', 'INSERT')
  ) INTO v_anon_privs;
  IF v_anon_privs THEN
    RAISE EXCEPTION 'FAIL: anon unexpectedly has wishlist privileges';
  END IF;

  SELECT (
    has_table_privilege('authenticated', 'public.furniture_wishlists', 'INSERT')
    OR has_table_privilege('authenticated', 'public.furniture_wishlists', 'UPDATE')
    OR has_table_privilege('authenticated', 'public.furniture_wishlists', 'DELETE')
    OR has_table_privilege('authenticated', 'public.furniture_wishlist_items', 'INSERT')
    OR has_table_privilege('authenticated', 'public.furniture_wishlist_items', 'UPDATE')
    OR has_table_privilege('authenticated', 'public.furniture_wishlist_items', 'DELETE')
  ) INTO v_auth_write;
  IF v_auth_write THEN
    RAISE EXCEPTION 'FAIL: authenticated unexpectedly has direct write privileges on wishlist tables';
  END IF;
END;
$$;

ROLLBACK;
