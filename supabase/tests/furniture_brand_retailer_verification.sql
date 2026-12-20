-- Transactional Verification Script for PART 13.8 (Brand & Retailer Management)
-- Runs entirely inside a single transaction and rolls back cleanly (`ROLLBACK;`).
-- Run on an authorized local/dev DB with:
--   psql "$SUPABASE_DB_URL" -v ON_ERROR_STOP=1 -f supabase/tests/furniture_brand_retailer_verification.sql

BEGIN;

DO $$
DECLARE
  v_mgr UUID := gen_random_uuid();
  v_ed UUID := gen_random_uuid();
  v_brand UUID;
  v_ret UUID;
  v_dom UUID;
  v_res JSONB;
BEGIN
  INSERT INTO auth.users (id, email) VALUES (v_mgr, 'mgr-138@example.invalid'), (v_ed, 'ed-138@example.invalid');
  INSERT INTO public.admin_user_roles (user_id, role_id, reason)
  SELECT v_mgr, id, 'test' FROM public.admin_roles WHERE role_key = 'CATALOGUE_MANAGER';
  INSERT INTO public.admin_user_roles (user_id, role_id, reason)
  SELECT v_ed, id, 'test' FROM public.admin_roles WHERE role_key = 'PRODUCT_EDITOR';

  -- PRODUCT_EDITOR denied creating brands/retailers.
  v_res := public.admin_create_furniture_brand(v_ed, 'Denied Brand', 'denied-brand-138', NULL, NULL, 'IN', NULL);
  IF v_res ->> 'outcome' <> 'forbidden' THEN RAISE EXCEPTION 'Expected forbidden'; END IF;

  -- CATALOGUE_MANAGER creates unverified brand & retailer.
  v_res := public.admin_create_furniture_brand(v_mgr, 'Synthetic Studio', 'synth-studio-138', 'Desc', 'https://studio.example.com', 'IN', 'test');
  v_brand := (v_res -> 'brand' ->> 'id')::uuid;
  IF (v_res -> 'brand' ->> 'verification_status') <> 'unverified' THEN RAISE EXCEPTION 'Brand must default to unverified'; END IF;

  v_res := public.admin_create_furniture_retailer(v_mgr, 'Synthetic Shop', 'synth-shop-138', 'Desc', 'https://shop.example.com', 'IN', 'test');
  v_ret := (v_res -> 'retailer' ->> 'id')::uuid;

  -- Added domain must default to pending_review + is_active = false.
  v_res := public.admin_add_retailer_domain(v_mgr, v_ret, 'shop.example.com', false, 'ticket-1');
  v_dom := (v_res -> 'domain' ->> 'id')::uuid;
  IF (v_res -> 'domain' ->> 'is_active')::boolean THEN RAISE EXCEPTION 'Domain must not auto-activate'; END IF;

  -- Revoking domain succeeds cleanly.
  v_res := public.admin_revoke_retailer_domain(v_mgr, v_ret, v_dom);
  IF v_res ->> 'outcome' <> 'revoked' THEN RAISE EXCEPTION 'Expected revoked outcome'; END IF;

  RAISE NOTICE 'PART 13.8 SQL verification assertions passed.';
END;
$$;

ROLLBACK;
