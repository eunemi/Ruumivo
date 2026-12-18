-- Transactional PostgreSQL & RLS verification script for PART 13.1 (Furniture Catalogue).
-- Execute ONLY against an authorized local/development Supabase PostgreSQL database:
--   psql "$SUPABASE_DB_URL" -v ON_ERROR_STOP=1 -f supabase/tests/furniture_catalogue_verification.sql
--
-- All synthetic fixture rows use `synth-test-*` identifiers and are cleanly rolled back at exit.

BEGIN;

-- ---------------------------------------------------------------------------
-- 1. Verify RLS enablement and zero write privileges for anon/authenticated
-- ---------------------------------------------------------------------------
DO $$
DECLARE
  v_tbl TEXT;
  v_rls BOOLEAN;
  v_write_privs INTEGER;
BEGIN
  FOREACH v_tbl IN ARRAY ARRAY[
    'public.furniture_categories',
    'public.furniture_brands',
    'public.furniture_retailers',
    'public.furniture_products',
    'public.furniture_product_variants',
    'public.furniture_product_images',
    'public.furniture_attribute_definitions',
    'public.furniture_category_attributes',
    'public.furniture_product_attribute_values',
    'public.furniture_variant_attribute_values',
    'public.furniture_product_styles',
    'public.furniture_product_room_types',
    'public.furniture_retailer_offers'
  ]
  LOOP
    SELECT relrowsecurity INTO v_rls FROM pg_class WHERE oid = v_tbl::regclass;
    IF NOT COALESCE(v_rls, false) THEN
      RAISE EXCEPTION 'RLS not enabled on %', v_tbl;
    END IF;

    SELECT COUNT(*) INTO v_write_privs
    FROM information_schema.role_table_grants
    WHERE table_schema = split_part(v_tbl, '.', 1)
      AND table_name = split_part(v_tbl, '.', 2)
      AND grantee IN ('anon', 'authenticated')
      AND privilege_type IN ('INSERT', 'UPDATE', 'DELETE', 'TRUNCATE');
    IF v_write_privs > 0 THEN
      RAISE EXCEPTION 'Public role holds unauthorized write privilege on %', v_tbl;
    END IF;
  END LOOP;
END;
$$;

-- ---------------------------------------------------------------------------
-- 2. Verify internal columns are NOT granted to anon or authenticated
-- ---------------------------------------------------------------------------
DO $$
DECLARE
  v_pair TEXT[];
  v_exposed INTEGER;
BEGIN
  FOREACH v_pair SLICE 1 IN ARRAY ARRAY[
    ARRAY['furniture_brands', 'verification_status'],
    ARRAY['furniture_brands', 'source_reference'],
    ARRAY['furniture_brands', 'last_verified_at'],
    ARRAY['furniture_retailers', 'approved_hosts'],
    ARRAY['furniture_products', 'spec_source_reference'],
    ARRAY['furniture_products', 'spec_verification_status'],
    ARRAY['furniture_products', 'last_verified_at'],
    ARRAY['furniture_products', 'internal_notes'],
    ARRAY['furniture_product_images', 'rights_status'],
    ARRAY['furniture_product_images', 'source_reference'],
    ARRAY['furniture_product_images', 'is_public_eligible'],
    ARRAY['furniture_attribute_definitions', 'validation_rules'],
    ARRAY['furniture_product_styles', 'source_type'],
    ARRAY['furniture_product_room_types', 'source_type'],
    ARRAY['furniture_retailer_offers', 'external_product_identifier'],
    ARRAY['furniture_retailer_offers', 'price_source_reference'],
    ARRAY['furniture_retailer_offers', 'availability_source_reference'],
    ARRAY['furniture_retailer_offers', 'last_verified_at']
  ]
  LOOP
    SELECT COUNT(*) INTO v_exposed
    FROM information_schema.role_column_grants
    WHERE table_schema = 'public'
      AND table_name = v_pair[1]
      AND column_name = v_pair[2]
      AND grantee IN ('anon', 'authenticated');
    IF v_exposed > 0 THEN
      RAISE EXCEPTION 'Internal column %.% must not be readable by anon/authenticated', v_pair[1], v_pair[2];
    END IF;
  END LOOP;
END;
$$;

-- ---------------------------------------------------------------------------
-- 3. Synthetic integrity, cycle, composite FK, attribute & offer tests (owner)
-- ---------------------------------------------------------------------------
DO $$
DECLARE
  v_cat_a UUID;
  v_cat_b UUID;
  v_cat_inactive UUID;
  v_brand UUID;
  v_retailer UUID;
  v_prod_pub UUID;
  v_prod_draft UUID;
  v_prod_arch UUID;
  v_prod_other UUID;
  v_var_pub_active UUID;
  v_var_pub_inactive UUID;
  v_var_other UUID;
  v_attr_enum UUID;
  v_attr_int UUID;
  v_err BOOLEAN;
BEGIN
  INSERT INTO public.furniture_categories (name, slug)
    VALUES ('Synth Root A', 'synth-test-cat-a') RETURNING id INTO v_cat_a;
  INSERT INTO public.furniture_categories (parent_id, name, slug)
    VALUES (v_cat_a, 'Synth Child B', 'synth-test-cat-b') RETURNING id INTO v_cat_b;
  INSERT INTO public.furniture_categories (name, slug, is_active)
    VALUES ('Synth Inactive Cat', 'synth-test-cat-inactive', false) RETURNING id INTO v_cat_inactive;

  -- Cycle prevention: A -> B -> A must fail.
  v_err := false;
  BEGIN
    UPDATE public.furniture_categories SET parent_id = v_cat_b WHERE id = v_cat_a;
  EXCEPTION WHEN check_violation THEN
    v_err := true;
  END;
  IF NOT v_err THEN RAISE EXCEPTION 'Expected category cycle violation!'; END IF;

  INSERT INTO public.furniture_brands (name, slug, verification_status, source_reference)
    VALUES ('Synth Brand', 'synth-test-brand', 'unverified', 'internal-doc') RETURNING id INTO v_brand;
  INSERT INTO public.furniture_retailers (name, slug, approved_hosts)
    VALUES ('Synth Retailer', 'synth-test-retailer', ARRAY['example.test']) RETURNING id INTO v_retailer;

  INSERT INTO public.furniture_products (
    category_id, brand_id, name, slug, publication_status, published_at, internal_notes
  ) VALUES (
    v_cat_a, v_brand, 'Synth Published Product', 'synth-test-pub-product',
    'published', pg_catalog.now(), 'do-not-expose'
  ) RETURNING id INTO v_prod_pub;

  INSERT INTO public.furniture_products (
    category_id, name, slug, publication_status
  ) VALUES (
    v_cat_a, 'Synth Draft Product', 'synth-test-draft-product', 'draft'
  ) RETURNING id INTO v_prod_draft;

  INSERT INTO public.furniture_products (
    category_id, name, slug, publication_status, archived_at
  ) VALUES (
    v_cat_a, 'Synth Archived Product', 'synth-test-arch-product', 'archived', pg_catalog.now()
  ) RETURNING id INTO v_prod_arch;

  INSERT INTO public.furniture_products (
    category_id, name, slug, publication_status, published_at
  ) VALUES (
    v_cat_inactive, 'Synth Hidden Cat Product', 'synth-test-hidden-cat-product', 'published', pg_catalog.now()
  ) RETURNING id INTO v_prod_other;

  -- Zero dimension must be rejected (unknown = NULL).
  v_err := false;
  BEGIN
    INSERT INTO public.furniture_product_variants (product_id, sku, variant_name, width_mm)
      VALUES (v_prod_pub, 'SYNTH-ZERO-DIM', 'Bad Width', 0);
  EXCEPTION WHEN check_violation THEN
    v_err := true;
  END;
  IF NOT v_err THEN RAISE EXCEPTION 'Expected width_mm = 0 rejection!'; END IF;

  INSERT INTO public.furniture_product_variants (product_id, sku, variant_name, is_default, is_active, width_mm)
    VALUES (v_prod_pub, 'SYNTH-VAR-1', 'Default Active', true, true, 1200) RETURNING id INTO v_var_pub_active;
  INSERT INTO public.furniture_product_variants (product_id, sku, variant_name, is_default, is_active)
    VALUES (v_prod_pub, 'SYNTH-VAR-2', 'Inactive Variant', false, false) RETURNING id INTO v_var_pub_inactive;
  INSERT INTO public.furniture_product_variants (product_id, sku, variant_name, is_default, is_active)
    VALUES (v_prod_other, 'SYNTH-VAR-OTHER', 'Other Product Variant', true, true) RETURNING id INTO v_var_other;

  -- Duplicate active default variant must fail.
  v_err := false;
  BEGIN
    INSERT INTO public.furniture_product_variants (product_id, sku, variant_name, is_default, is_active)
      VALUES (v_prod_pub, 'SYNTH-VAR-DUP-DEF', 'Dup Default', true, true);
  EXCEPTION WHEN unique_violation THEN
    v_err := true;
  END;
  IF NOT v_err THEN RAISE EXCEPTION 'Expected duplicate default variant rejection!'; END IF;

  -- Mismatched image (product_id, variant_id) composite FK must fail.
  v_err := false;
  BEGIN
    INSERT INTO public.furniture_product_images (
      product_id, variant_id, storage_path, alt_text, image_role, rights_status, is_public_eligible
    ) VALUES (
      v_prod_pub, v_var_other, 'catalogue/synth-bad.jpg', 'Bad FK image', 'gallery', 'owned', true
    );
  EXCEPTION WHEN foreign_key_violation THEN
    v_err := true;
  END;
  IF NOT v_err THEN RAISE EXCEPTION 'Expected mismatched product/variant image FK rejection!'; END IF;

  -- Public-eligible image with unverified rights must fail.
  v_err := false;
  BEGIN
    INSERT INTO public.furniture_product_images (
      product_id, storage_path, alt_text, image_role, rights_status, is_public_eligible
    ) VALUES (
      v_prod_pub, 'catalogue/synth-unverified.jpg', 'Unverified image', 'gallery', 'pending_verification', true
    );
  EXCEPTION WHEN check_violation THEN
    v_err := true;
  END;
  IF NOT v_err THEN RAISE EXCEPTION 'Expected unverified public image rejection!'; END IF;

  -- Valid public + hidden images
  INSERT INTO public.furniture_product_images (
    product_id, storage_path, alt_text, image_role, rights_status, is_public_eligible, source_reference
  ) VALUES
    (v_prod_pub, 'catalogue/synth-ok.jpg', 'Synthetic approved image', 'primary', 'owned', true, 'internal-ref'),
    (v_prod_pub, 'catalogue/synth-pending.jpg', 'Synthetic pending image', 'gallery', 'pending_verification', false, 'internal-ref');

  -- Attribute typed validation
  INSERT INTO public.furniture_attribute_definitions (code, name, data_type, scope, allowed_options)
    VALUES ('synth_suitability', 'Synth Suitability', 'enum', 'product', ARRAY['indoor', 'outdoor'])
    RETURNING id INTO v_attr_enum;
  INSERT INTO public.furniture_attribute_definitions (code, name, data_type, scope, validation_rules)
    VALUES ('synth_seats', 'Synth Seats', 'integer', 'both', '{"min": 1, "max": 8}'::jsonb)
    RETURNING id INTO v_attr_int;

  v_err := false;
  BEGIN
    INSERT INTO public.furniture_product_attribute_values (product_id, attribute_id, value_enum)
      VALUES (v_prod_pub, v_attr_enum, 'invalid_choice');
  EXCEPTION WHEN check_violation THEN
    v_err := true;
  END;
  IF NOT v_err THEN RAISE EXCEPTION 'Expected invalid enum rejection!'; END IF;

  v_err := false;
  BEGIN
    INSERT INTO public.furniture_variant_attribute_values (variant_id, attribute_id, value_enum)
      VALUES (v_var_pub_active, v_attr_enum, 'indoor');
  EXCEPTION WHEN check_violation THEN
    v_err := true;
  END;
  IF NOT v_err THEN RAISE EXCEPTION 'Expected product-scoped attribute on variant rejection!'; END IF;

  v_err := false;
  BEGIN
    INSERT INTO public.furniture_product_attribute_values (product_id, attribute_id, value_integer)
      VALUES (v_prod_pub, v_attr_int, 20);
  EXCEPTION WHEN check_violation THEN
    v_err := true;
  END;
  IF NOT v_err THEN RAISE EXCEPTION 'Expected integer max validation rejection!'; END IF;

  -- Offers: host allowlist, negative price, missing price_observed_at, duplicate listing ID
  v_err := false;
  BEGIN
    INSERT INTO public.furniture_retailer_offers (
      variant_id, retailer_id, external_product_identifier, product_url,
      currency, current_price, offer_status, price_observed_at
    ) VALUES (
      v_var_pub_active, v_retailer, 'SKU-BAD-HOST', 'https://unapproved.example.org/p/1',
      'INR', 100.00, 'active', pg_catalog.now()
    );
  EXCEPTION WHEN check_violation THEN
    v_err := true;
  END;
  IF NOT v_err THEN RAISE EXCEPTION 'Expected unapproved host offer rejection!'; END IF;

  v_err := false;
  BEGIN
    INSERT INTO public.furniture_retailer_offers (
      variant_id, retailer_id, external_product_identifier, product_url,
      currency, current_price, offer_status
    ) VALUES (
      v_var_pub_active, v_retailer, 'SKU-NO-TS', 'https://shop.example.test/p/1',
      'INR', 100.00, 'inactive'
    );
  EXCEPTION WHEN check_violation THEN
    v_err := true;
  END;
  IF NOT v_err THEN RAISE EXCEPTION 'Expected price without observed timestamp rejection!'; END IF;

  INSERT INTO public.furniture_retailer_offers (
    variant_id, retailer_id, external_product_identifier, product_url,
    currency, current_price, availability_status, offer_status, price_observed_at
  ) VALUES
    (v_var_pub_active, v_retailer, 'SYNTH-LIST-1', 'https://shop.example.test/p/1', 'INR', 12999.00, 'in_stock', 'active', pg_catalog.now()),
    (v_var_pub_active, v_retailer, 'SYNTH-LIST-2', 'https://shop.example.test/p/2', 'INR', 12999.00, 'out_of_stock', 'inactive', pg_catalog.now());

  v_err := false;
  BEGIN
    INSERT INTO public.furniture_retailer_offers (
      variant_id, retailer_id, external_product_identifier, product_url, currency, offer_status
    ) VALUES (
      v_var_pub_inactive, v_retailer, 'SYNTH-LIST-1', 'https://shop.example.test/p/1', 'INR', 'inactive'
    );
  EXCEPTION WHEN unique_violation THEN
    v_err := true;
  END;
  IF NOT v_err THEN RAISE EXCEPTION 'Expected duplicate retailer listing identity rejection!'; END IF;
END;
$$;

-- ---------------------------------------------------------------------------
-- 4. Verify anon & authenticated visibility boundaries and blocked mutations
-- ---------------------------------------------------------------------------
SET LOCAL ROLE anon;

DO $$
DECLARE
  v_cnt INTEGER;
  v_err BOOLEAN;
BEGIN
  SELECT COUNT(*) INTO v_cnt FROM public.public_catalogue_products WHERE slug LIKE 'synth-test-%';
  IF v_cnt <> 1 THEN
    RAISE EXCEPTION 'anon must see exactly 1 published product in active category, saw %', v_cnt;
  END IF;

  SELECT COUNT(*) INTO v_cnt FROM public.public_catalogue_variants WHERE sku LIKE 'SYNTH-VAR-%';
  IF v_cnt <> 1 THEN
    RAISE EXCEPTION 'anon must see only 1 active variant of published product, saw %', v_cnt;
  END IF;

  SELECT COUNT(*) INTO v_cnt FROM public.public_catalogue_images WHERE storage_path LIKE 'catalogue/synth-%';
  IF v_cnt <> 1 THEN
    RAISE EXCEPTION 'anon must see only 1 rights-eligible image, saw %', v_cnt;
  END IF;

  SELECT COUNT(*) INTO v_cnt FROM public.public_catalogue_offers WHERE product_url LIKE 'https://shop.example.test/%';
  IF v_cnt <> 1 THEN
    RAISE EXCEPTION 'anon must see only 1 active offer, saw %', v_cnt;
  END IF;

  -- Direct column read of internal_notes must fail with insufficient_privilege.
  v_err := false;
  BEGIN
    PERFORM internal_notes FROM public.furniture_products LIMIT 1;
  EXCEPTION WHEN insufficient_privilege THEN
    v_err := true;
  END;
  IF NOT v_err THEN RAISE EXCEPTION 'anon must not read internal_notes!'; END IF;

  -- Direct INSERT must fail with insufficient_privilege.
  v_err := false;
  BEGIN
    INSERT INTO public.furniture_categories (name, slug) VALUES ('Bad', 'anon-bad-cat');
  EXCEPTION WHEN insufficient_privilege THEN
    v_err := true;
  END;
  IF NOT v_err THEN RAISE EXCEPTION 'anon must not insert categories!'; END IF;
END;
$$;

SET LOCAL ROLE authenticated;

DO $$
DECLARE
  v_err BOOLEAN;
BEGIN
  v_err := false;
  BEGIN
    INSERT INTO public.furniture_brands (name, slug) VALUES ('Bad', 'auth-bad-brand');
  EXCEPTION WHEN insufficient_privilege THEN
    v_err := true;
  END;
  IF NOT v_err THEN RAISE EXCEPTION 'authenticated ordinary users must not insert brands!'; END IF;
END;
$$;

RESET ROLE;
ROLLBACK;
