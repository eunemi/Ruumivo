-- Transactional PostgreSQL & RLS verification script for PART 13.5 (Product Management).
-- Execute ONLY against an authorized local/development Supabase PostgreSQL database:
--   psql "$SUPABASE_DB_URL" -v ON_ERROR_STOP=1 -f supabase/tests/furniture_product_management_verification.sql

BEGIN;

DO $$
DECLARE
  v_mgr UUID := '30000000-0000-4000-8000-000000000001';
  v_ed UUID  := '30000000-0000-4000-8000-000000000002';
  v_ro UUID  := '30000000-0000-4000-8000-000000000003';
  v_cat UUID;
  v_prod UUID;
  v_var UUID;
  v_res JSONB;
  v_ts TIMESTAMPTZ;
BEGIN
  INSERT INTO auth.users (id, email, email_confirmed_at)
  VALUES
    (v_mgr, 'synth-prod-mgr@example.test', pg_catalog.now()),
    (v_ed,  'synth-prod-ed@example.test',  pg_catalog.now()),
    (v_ro,  'synth-prod-ro@example.test',  pg_catalog.now())
  ON CONFLICT (id) DO NOTHING;

  INSERT INTO public.admin_user_roles (user_id, role_id, reason)
  SELECT v_mgr, id, 'Synth prod mgr' FROM public.admin_roles WHERE role_key = 'CATALOGUE_MANAGER';
  INSERT INTO public.admin_user_roles (user_id, role_id, reason)
  SELECT v_ed, id, 'Synth prod ed' FROM public.admin_roles WHERE role_key = 'PRODUCT_EDITOR';
  INSERT INTO public.admin_user_roles (user_id, role_id, reason)
  SELECT v_ro, id, 'Synth prod ro' FROM public.admin_roles WHERE role_key = 'READ_ONLY_ANALYST';

  INSERT INTO public.furniture_categories (name, slug)
    VALUES ('Synth Prod Cat', 'synth-prod-cat') RETURNING id INTO v_cat;

  -- Read-only analyst cannot create product.
  IF (public.admin_create_furniture_product(v_ro, v_cat, NULL, 'Blocked', 'synth-prod-blocked', NULL, NULL, NULL) ->> 'outcome') <> 'forbidden' THEN
    RAISE EXCEPTION 'Expected READ_ONLY_ANALYST product create denied';
  END IF;

  -- Editor creates draft product + default variant; duplicate SKU rejected.
  v_res := public.admin_create_furniture_product(v_ed, v_cat, NULL, 'Synth Sofa', 'synth-sofa', 'Short desc', 'Long detailed desc', 'MOD-1');
  IF v_res ->> 'outcome' <> 'created' THEN RAISE EXCEPTION 'Draft create failed: %', v_res; END IF;
  v_prod := (v_res -> 'product' ->> 'id')::uuid;

  v_res := public.admin_create_furniture_variant(v_ed, v_prod, 'SYNTH-SKU-1', 'Default', true, NULL, 'Warm Beige', '#D8CFC4', 2100, 900, 820, 45000, true);
  IF v_res ->> 'outcome' <> 'created' THEN RAISE EXCEPTION 'Variant create failed: %', v_res; END IF;
  v_var := (v_res -> 'variant' ->> 'id')::uuid;

  IF (public.admin_create_furniture_variant(v_ed, v_prod, 'SYNTH-SKU-1', 'Dup', false, NULL, NULL, NULL, NULL, NULL, NULL, NULL, true) ->> 'outcome') <> 'duplicate_sku' THEN
    RAISE EXCEPTION 'Expected duplicate_sku rejection';
  END IF;

  -- Incomplete product (no primary rights-verified image) MUST fail publish check.
  IF (public.admin_transition_furniture_product_status(v_mgr, v_prod, 'published', NULL, 'publish check') ->> 'outcome') <> 'not_ready' THEN
    RAISE EXCEPTION 'Expected publish blocked when primary verified image missing';
  END IF;

  -- Editor cannot publish.
  IF (public.admin_transition_furniture_product_status(v_ed, v_prod, 'published', NULL, 'editor attempt') ->> 'outcome') <> 'forbidden' THEN
    RAISE EXCEPTION 'Expected PRODUCT_EDITOR publish denied';
  END IF;

  -- Add verified primary image, then publish succeeds.
  INSERT INTO public.furniture_product_images (product_id, storage_path, alt_text, image_role, rights_status, is_public_eligible)
    VALUES (v_prod, 'catalogue/synth-sofa.jpg', 'Synthetic sofa photo', 'primary', 'owned', true);

  v_res := public.admin_transition_furniture_product_status(v_mgr, v_prod, 'published', NULL, 'ready publish');
  IF v_res ->> 'outcome' <> 'transitioned' THEN RAISE EXCEPTION 'Expected publish succeeded, got %', v_res; END IF;

  -- Product editor MUST NOT modify published product or its variant.
  IF (public.admin_update_furniture_variant(v_ed, v_prod, v_var, NULL, false, NULL, true, 'Hacked', false, NULL, false, NULL, false, NULL, false, NULL, false, NULL, false, NULL, false, NULL, false, NULL, false, NULL) ->> 'outcome') <> 'forbidden' THEN
    RAISE EXCEPTION 'PRODUCT_EDITOR must not edit variant of published product';
  END IF;

  -- Manager cannot deactivate final active variant on published product.
  IF (public.admin_update_furniture_variant(v_mgr, v_prod, v_var, NULL, false, NULL, false, NULL, false, NULL, false, NULL, false, NULL, false, NULL, false, NULL, false, NULL, false, NULL, false, NULL, true, false) ->> 'outcome') <> 'published_integrity_violation' THEN
    RAISE EXCEPTION 'Expected published_integrity_violation when deactivating final active variant';
  END IF;

  -- Slug locked while published.
  IF (public.admin_update_furniture_product(v_mgr, v_prod, NULL, false, NULL, true, 'renamed-slug', false, NULL, false, NULL, false, NULL, false, NULL, false, NULL) ->> 'outcome') <> 'published_slug_locked' THEN
    RAISE EXCEPTION 'Expected published_slug_locked';
  END IF;

  -- Archive -> Restore goes strictly to draft (archived -> published blocked).
  SELECT updated_at INTO v_ts FROM public.furniture_products WHERE id = v_prod;
  IF (public.admin_transition_furniture_product_status(v_mgr, v_prod, 'archived', v_ts, 'archive') ->> 'outcome') <> 'transitioned' THEN
    RAISE EXCEPTION 'Expected archive succeeded';
  END IF;
  IF (public.admin_transition_furniture_product_status(v_mgr, v_prod, 'published', NULL, 'bad jump') ->> 'outcome') <> 'invalid_transition' THEN
    RAISE EXCEPTION 'Expected archived -> published rejected';
  END IF;
  IF (public.admin_transition_furniture_product_status(v_mgr, v_prod, 'draft', NULL, 'restore') ->> 'outcome') <> 'transitioned' THEN
    RAISE EXCEPTION 'Expected restore to draft succeeded';
  END IF;

  RAISE NOTICE 'PART 13.5 product CRUD, variants, readiness, integrity & RBAC checks verified.';
END;
$$;

ROLLBACK;
