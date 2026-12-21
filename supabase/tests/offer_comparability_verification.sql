-- Transactional verification script for PART 14.11 offer comparability columns & index.
BEGIN;

DO $$
DECLARE
  v_cols INT;
  v_idx BOOLEAN;
  v_obs_rls BOOLEAN;
BEGIN
  SELECT COUNT(*) INTO v_cols
  FROM information_schema.columns
  WHERE table_schema = 'public'
    AND table_name = 'furniture_retailer_offers'
    AND column_name IN (
      'package_quantity', 'product_condition', 'pricing_basis',
      'shipping_charge', 'mandatory_additional_charge'
    );
  IF v_cols <> 5 THEN
    RAISE EXCEPTION 'FAIL: expected 5 comparability columns, got %', v_cols;
  END IF;

  SELECT EXISTS (
    SELECT 1 FROM pg_indexes
    WHERE schemaname = 'public'
      AND tablename = 'furniture_retailer_offers'
      AND indexname = 'idx_fro_variant_currency_active'
  ) INTO v_idx;
  IF NOT v_idx THEN
    RAISE EXCEPTION 'FAIL: idx_fro_variant_currency_active missing';
  END IF;

  SELECT relrowsecurity INTO v_obs_rls
  FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
  WHERE n.nspname = 'public' AND c.relname = 'furniture_offer_observations';
  IF NOT COALESCE(v_obs_rls, false) THEN
    RAISE EXCEPTION 'FAIL: RLS missing on public.furniture_offer_observations';
  END IF;
END;
$$;

ROLLBACK;
