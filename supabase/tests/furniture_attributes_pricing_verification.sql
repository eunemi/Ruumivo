-- Transactional Verification Script for PART 13.7 (Attributes, Pricing & Availability)
-- Executes inside one transaction and rolls back cleanly (`ROLLBACK;`).
-- Run on an authorized local/dev DB with:
--   psql "$SUPABASE_DB_URL" -v ON_ERROR_STOP=1 -f supabase/tests/furniture_attributes_pricing_verification.sql

BEGIN;

DO $$
DECLARE
  v_mgr UUID := gen_random_uuid();
  v_ed UUID := gen_random_uuid();
  v_root_cat UUID;
  v_child_cat UUID;
  v_attr UUID;
  v_ret UUID;
  v_prod UUID;
  v_var UUID;
  v_offer UUID;
  v_res JSONB;
  v_t_new TIMESTAMPTZ := now();
  v_t_old TIMESTAMPTZ := now() - interval '2 hours';
BEGIN
  INSERT INTO auth.users (id, email) VALUES (v_mgr, 'mgr-137@example.invalid'), (v_ed, 'ed-137@example.invalid');
  INSERT INTO public.admin_user_roles (user_id, role_id, reason)
  SELECT v_mgr, id, 'test' FROM public.admin_roles WHERE role_key = 'CATALOGUE_MANAGER';
  INSERT INTO public.admin_user_roles (user_id, role_id, reason)
  SELECT v_ed, id, 'test' FROM public.admin_roles WHERE role_key = 'PRODUCT_EDITOR';

  INSERT INTO public.furniture_categories (name, slug, is_active) VALUES ('Seating', 'seating-137', true) RETURNING id INTO v_root_cat;
  INSERT INTO public.furniture_categories (parent_id, name, slug, is_active) VALUES (v_root_cat, 'Sofas', 'sofas-137', true) RETURNING id INTO v_child_cat;

  -- Create enum attribute; PRODUCT_EDITOR denied creating shared definition.
  v_res := public.admin_create_attribute_definition(v_ed, 'upholstery_137', 'Upholstery', NULL, 'enum', NULL, 'product', ARRAY['fabric', 'leather'], '{}'::jsonb, true, 0);
  IF v_res ->> 'outcome' <> 'forbidden' THEN
    RAISE EXCEPTION 'PRODUCT_EDITOR must not create shared attribute definitions';
  END IF;

  v_res := public.admin_create_attribute_definition(v_mgr, 'upholstery_137', 'Upholstery', NULL, 'enum', NULL, 'product', ARRAY['fabric', 'leather'], '{}'::jsonb, true, 0);
  v_attr := (v_res -> 'attribute' ->> 'id')::uuid;

  -- Bind optional on parent, override required on child.
  PERFORM public.admin_replace_category_attributes(v_mgr, v_root_cat, jsonb_build_array(jsonb_build_object('attribute_id', v_attr, 'is_required', false, 'sort_order', 10)));
  PERFORM public.admin_replace_category_attributes(v_mgr, v_child_cat, jsonb_build_array(jsonb_build_object('attribute_id', v_attr, 'is_required', true, 'sort_order', 0)));

  IF NOT (SELECT is_required FROM public.get_effective_category_attributes(v_child_cat) WHERE attribute_id = v_attr) THEN
    RAISE EXCEPTION 'Child category must override parent is_required';
  END IF;

  INSERT INTO public.furniture_products (category_id, name, slug, short_description, description, publication_status)
  VALUES (v_child_cat, 'Test Sofa 137', 'test-sofa-137', 'Short.', 'Detailed.', 'draft') RETURNING id INTO v_prod;
  INSERT INTO public.furniture_product_variants (product_id, sku, variant_name, is_default, is_active)
  VALUES (v_prod, 'SKU-137', 'Default', true, true) RETURNING id INTO v_var;

  -- Assign enum value and confirm removing in-use option is blocked.
  PERFORM public.admin_replace_product_attributes(v_ed, v_prod, jsonb_build_array(jsonb_build_object('attribute_id', v_attr, 'value_enum', 'fabric')));
  v_res := public.admin_update_attribute_definition(v_mgr, v_attr, false, NULL, false, NULL, false, NULL, true, ARRAY['leather'], false, NULL, false, false, false, true, false, 0);
  IF v_res ->> 'outcome' <> 'option_in_use' THEN
    RAISE EXCEPTION 'Expected option_in_use when removing referenced enum option';
  END IF;

  -- Create retailer & offer; verify out-of-order observation guard.
  INSERT INTO public.furniture_retailers (name, slug, approved_hosts, is_active)
  VALUES ('Synthetic Retailer', 'synth-ret-137', ARRAY['shop.example.com'], true) RETURNING id INTO v_ret;

  v_res := public.admin_create_retailer_offer(
    v_mgr, v_prod, v_var, v_ret, 'EXT-137', 'https://shop.example.com/item/137',
    'INR', 24999.00, 29999.00, 'mrp_verified', 'in_stock', v_t_new, v_t_new, 'manual', 'manual'
  );
  v_offer := (v_res -> 'offer' ->> 'id')::uuid;

  v_res := public.admin_update_retailer_offer(
    v_mgr, v_offer, NULL, false, NULL, false, NULL,
    true, 19999.00, v_t_old, 'older-manual', false, NULL, NULL, false, NULL, NULL, NULL
  );
  IF v_res ->> 'outcome' <> 'stale_observation' THEN
    RAISE EXCEPTION 'Older observation must not overwrite newer offer price';
  END IF;

  RAISE NOTICE 'PART 13.7 SQL verification assertions passed.';
END;
$$;

ROLLBACK;
