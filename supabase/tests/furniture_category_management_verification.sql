-- Transactional PostgreSQL & RLS verification script for PART 13.4 (Category Management).
-- Execute ONLY against an authorized local/development Supabase PostgreSQL database:
--   psql "$SUPABASE_DB_URL" -v ON_ERROR_STOP=1 -f supabase/tests/furniture_category_management_verification.sql

BEGIN;

DO $$
DECLARE
  v_mgr UUID := '20000000-0000-4000-8000-000000000001';
  v_ro UUID  := '20000000-0000-4000-8000-000000000002';
  v_r1 UUID;
  v_r2 UUID;
  v_l2 UUID;
  v_l3 UUID;
  v_l2_other UUID;
  v_prod UUID;
  v_res JSONB;
  v_err BOOLEAN;
  v_ts TIMESTAMPTZ;
  v_child_active BOOLEAN;
BEGIN
  INSERT INTO auth.users (id, email, email_confirmed_at)
  VALUES
    (v_mgr, 'synth-cat-mgr@example.test', pg_catalog.now()),
    (v_ro,  'synth-cat-ro@example.test',  pg_catalog.now())
  ON CONFLICT (id) DO NOTHING;

  INSERT INTO public.admin_user_roles (user_id, role_id, reason)
  SELECT v_mgr, id, 'Synth cat test mgr' FROM public.admin_roles WHERE role_key = 'CATALOGUE_MANAGER';
  INSERT INTO public.admin_user_roles (user_id, role_id, reason)
  SELECT v_ro, id, 'Synth cat test ro' FROM public.admin_roles WHERE role_key = 'READ_ONLY_ANALYST';

  -- Read-only analyst cannot create categories.
  IF (public.admin_create_furniture_category(v_ro, 'Bad', 'synth-cat-ro-bad', NULL, NULL, 0, true) ->> 'outcome') <> 'forbidden' THEN
    RAISE EXCEPTION 'Expected READ_ONLY_ANALYST create denied';
  END IF;

  -- Create L1 -> L2 -> L3 succeeds; L4 rejected!
  v_res := public.admin_create_furniture_category(v_mgr, 'Synth Root 1', 'synth-cat-r1', 'root', NULL, 0, true);
  v_r1 := (v_res -> 'category' ->> 'id')::uuid;
  v_res := public.admin_create_furniture_category(v_mgr, 'Synth Root 2', 'synth-cat-r2', 'root 2', NULL, 10, true);
  v_r2 := (v_res -> 'category' ->> 'id')::uuid;
  v_res := public.admin_create_furniture_category(v_mgr, 'Synth Child', 'synth-cat-l2', NULL, v_r1, 0, true);
  v_l2 := (v_res -> 'category' ->> 'id')::uuid;
  v_res := public.admin_create_furniture_category(v_mgr, 'Synth Grandchild', 'synth-cat-l3', NULL, v_l2, 0, true);
  v_l3 := (v_res -> 'category' ->> 'id')::uuid;
  v_res := public.admin_create_furniture_category(v_mgr, 'Synth Other Child', 'synth-cat-l2b', NULL, v_r2, 0, true);
  v_l2_other := (v_res -> 'category' ->> 'id')::uuid;

  -- Depth 4 rejected.
  IF (public.admin_create_furniture_category(v_mgr, 'Synth Too Deep', 'synth-cat-l4', NULL, v_l3, 0, true) ->> 'outcome') <> 'validation_failed' THEN
    RAISE EXCEPTION 'Expected depth-4 creation rejected';
  END IF;

  -- Moving v_l2 (which has child v_l3) under v_l2_other (depth 2) creates depth 4 -> rejected!
  IF (public.admin_update_furniture_category(v_mgr, v_l2, NULL, false, NULL, false, NULL, false, NULL, true, v_l2_other, false, NULL, false, NULL) ->> 'outcome') <> 'validation_failed' THEN
    RAISE EXCEPTION 'Expected subtree move exceeding depth 3 rejected';
  END IF;

  -- Cycle move v_r1 under v_l3 -> rejected!
  IF (public.admin_update_furniture_category(v_mgr, v_r1, NULL, false, NULL, false, NULL, false, NULL, true, v_l3, false, NULL, false, NULL) ->> 'outcome') <> 'validation_failed' THEN
    RAISE EXCEPTION 'Expected cycle move rejected';
  END IF;

  -- Duplicate sibling / invalid reorder rejected; valid reorder succeeds.
  IF (public.admin_reorder_furniture_categories(v_mgr, NULL, ARRAY[v_r1, v_r1]) ->> 'outcome') <> 'invalid_reorder_set' THEN
    RAISE EXCEPTION 'Expected duplicate reorder rejected';
  END IF;
  IF (public.admin_reorder_furniture_categories(v_mgr, NULL, ARRAY[v_r2, v_r1]) ->> 'outcome') <> 'reordered' THEN
    RAISE EXCEPTION 'Expected valid root reorder succeeded';
  END IF;

  -- Effective descendant visibility: archiving v_r1 hides v_l3 and its product without changing v_l3.is_active.
  INSERT INTO public.furniture_products (category_id, name, slug, publication_status, published_at)
    VALUES (v_l3, 'Synth Cat Product', 'synth-cat-prod', 'published', pg_catalog.now())
    RETURNING id INTO v_prod;

  SELECT updated_at INTO v_ts FROM public.furniture_categories WHERE id = v_r1;
  -- Stale optimistic timestamp rejected as conflict.
  IF (public.admin_set_furniture_category_active(v_mgr, v_r1, false, v_ts - interval '1 second', 'stale') ->> 'outcome') <> 'conflict' THEN
    RAISE EXCEPTION 'Expected stale timestamp conflict';
  END IF;

  IF (public.admin_set_furniture_category_active(v_mgr, v_r1, false, v_ts, 'archive test') ->> 'outcome') <> 'updated' THEN
    RAISE EXCEPTION 'Expected archive succeeded';
  END IF;
  SELECT is_active INTO v_child_active FROM public.furniture_categories WHERE id = v_l3;
  IF NOT v_child_active THEN
    RAISE EXCEPTION 'Archiving parent must not overwrite child stored is_active';
  END IF;
  IF public.is_furniture_category_effectively_active(v_l3) THEN
    RAISE EXCEPTION 'Child under inactive parent must NOT be effectively active';
  END IF;

  -- Protected deletion: category with child/products fails with foreign_key_violation.
  v_err := false;
  BEGIN
    DELETE FROM public.furniture_categories WHERE id = v_r1;
  EXCEPTION WHEN foreign_key_violation THEN
    v_err := true;
  END;
  IF NOT v_err THEN RAISE EXCEPTION 'Expected ON DELETE RESTRICT on parent category'; END IF;

  RAISE NOTICE 'PART 13.4 category hierarchy, depth, subtree move, reorder & visibility verified.';
END;
$$;

ROLLBACK;
