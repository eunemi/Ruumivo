-- Ruumivo Product CRUD & Management RPC Migration (PART 13.5)
-- Forward-only, non-destructive migration designed for PostgreSQL 15+ / Supabase.
--
-- Scope:
--   1. Partial index on `manufacturer_model_number` for administrative lookup.
--   2. Server-side `service_role`-only transactional RPCs enforcing RBAC,
--      PRODUCT_EDITOR draft-only isolation, optimistic concurrency,
--      publication readiness revalidation, safe variant deletion, and atomic
--      `public.admin_audit_logs` recording:
--        - `admin_create_furniture_product`
--        - `admin_update_furniture_product`
--        - `admin_create_furniture_variant`
--        - `admin_update_furniture_variant`
--        - `admin_delete_furniture_variant`
--        - `admin_replace_product_classifications`
--        - `admin_check_product_readiness` (pure read helper)
--        - `admin_transition_furniture_product_status`
--
-- Boundaries:
--   - Does NOT create competing product tables or alter existing RLS grants.
--   - Does NOT enable permanent product deletion (awaiting approved policy & media cleanup).
--   - Does NOT seed fictional products, brands, prices, or images.

CREATE INDEX IF NOT EXISTS idx_furniture_products_model_number
  ON public.furniture_products (pg_catalog.lower(manufacturer_model_number))
  WHERE manufacturer_model_number IS NOT NULL;

-- ---------------------------------------------------------------------------
-- 1. Publication Readiness Check (revalidated atomically at publish time)
-- ---------------------------------------------------------------------------
CREATE OR REPLACE FUNCTION public.admin_check_product_readiness(
  p_product_id UUID
)
RETURNS JSONB
LANGUAGE plpgsql
STABLE
SECURITY DEFINER
SET search_path = ''
AS $$
DECLARE
  v_prod public.furniture_products%ROWTYPE;
  v_brand_active BOOLEAN;
  v_active_variants INTEGER := 0;
  v_missing_req_attrs INTEGER := 0;
  v_primary_verified_images INTEGER := 0;
  v_active_offers INTEGER := 0;
  v_issues JSONB := '[]'::jsonb;
  v_warnings JSONB := '[]'::jsonb;
BEGIN
  SELECT * INTO v_prod FROM public.furniture_products WHERE id = p_product_id;
  IF NOT FOUND THEN
    RETURN jsonb_build_object(
      'found', false,
      'is_ready', false,
      'validation_policy_version', 'pub-policy-v1.0.0',
      'blocking_issues', jsonb_build_array(jsonb_build_object('code', 'product_not_found', 'message', 'Product does not exist.')),
      'warnings', '[]'::jsonb
    );
  END IF;

  IF pg_catalog.char_length(pg_catalog.btrim(COALESCE(v_prod.name, ''))) < 2 THEN
    v_issues := v_issues || jsonb_build_array(jsonb_build_object('code', 'invalid_name', 'message', 'Product name is required.'));
  END IF;

  IF NOT public.is_furniture_category_effectively_active(v_prod.category_id) THEN
    v_issues := v_issues || jsonb_build_array(jsonb_build_object('code', 'category_inactive', 'message', 'Assigned category (or an ancestor) is inactive.'));
  END IF;

  IF v_prod.brand_id IS NOT NULL THEN
    SELECT is_active INTO v_brand_active FROM public.furniture_brands WHERE id = v_prod.brand_id;
    IF NOT COALESCE(v_brand_active, false) THEN
      v_issues := v_issues || jsonb_build_array(jsonb_build_object('code', 'brand_inactive', 'message', 'Assigned brand is inactive.'));
    END IF;
  END IF;

  IF pg_catalog.char_length(pg_catalog.btrim(COALESCE(v_prod.short_description, ''))) = 0 THEN
    v_issues := v_issues || jsonb_build_array(jsonb_build_object('code', 'missing_short_description', 'message', 'Short description is required before publishing.'));
  END IF;

  IF pg_catalog.char_length(pg_catalog.btrim(COALESCE(v_prod.description, ''))) = 0 THEN
    v_issues := v_issues || jsonb_build_array(jsonb_build_object('code', 'missing_description', 'message', 'Detailed description is required before publishing.'));
  END IF;

  SELECT COUNT(*) INTO v_active_variants
  FROM public.furniture_product_variants
  WHERE product_id = p_product_id AND is_active = true;

  IF v_active_variants < 1 THEN
    v_issues := v_issues || jsonb_build_array(jsonb_build_object('code', 'missing_active_variant', 'message', 'At least one active variant is required.'));
  END IF;

  -- Check required category attributes satisfied either on product or any active variant.
  SELECT COUNT(*) INTO v_missing_req_attrs
  FROM public.furniture_category_attributes AS ca
  INNER JOIN public.furniture_attribute_definitions AS d ON d.id = ca.attribute_id
  WHERE ca.category_id = v_prod.category_id
    AND ca.is_required = true
    AND d.is_active = true
    AND NOT EXISTS (
      SELECT 1 FROM public.furniture_product_attribute_values AS pav
      WHERE pav.product_id = p_product_id AND pav.attribute_id = ca.attribute_id
    )
    AND NOT EXISTS (
      SELECT 1
      FROM public.furniture_variant_attribute_values AS vav
      INNER JOIN public.furniture_product_variants AS v ON v.id = vav.variant_id
      WHERE v.product_id = p_product_id AND v.is_active = true AND vav.attribute_id = ca.attribute_id
    );

  IF v_missing_req_attrs > 0 THEN
    v_issues := v_issues || jsonb_build_array(jsonb_build_object(
      'code', 'missing_required_attributes',
      'message', pg_catalog.format('%s required category attribute(s) missing.', v_missing_req_attrs)
    ));
  END IF;

  SELECT COUNT(*) INTO v_primary_verified_images
  FROM public.furniture_product_images
  WHERE product_id = p_product_id
    AND image_role = 'primary'
    AND is_public_eligible = true
    AND rights_status IN ('licensed', 'manufacturer_authorized', 'owned');

  IF v_primary_verified_images < 1 THEN
    v_issues := v_issues || jsonb_build_array(jsonb_build_object(
      'code', 'missing_primary_verified_image',
      'message', 'A rights-verified primary image (PART 13.6) is required before publishing.'
    ));
  END IF;

  SELECT COUNT(*) INTO v_active_offers
  FROM public.furniture_retailer_offers AS o
  INNER JOIN public.furniture_product_variants AS v ON v.id = o.variant_id
  WHERE v.product_id = p_product_id
    AND v.is_active = true
    AND o.offer_status = 'active';

  IF v_active_offers = 0 THEN
    v_warnings := v_warnings || jsonb_build_array(jsonb_build_object(
      'code', 'no_active_offers',
      'message', 'No active retailer offers exist; product must not be presented as purchasable.'
    ));
  END IF;

  RETURN jsonb_build_object(
    'found', true,
    'is_ready', pg_catalog.jsonb_array_length(v_issues) = 0,
    'validation_policy_version', 'pub-policy-v1.0.0',
    'blocking_issues', v_issues,
    'warnings', v_warnings
  );
END;
$$;

-- ---------------------------------------------------------------------------
-- 2. Create Draft Product & Update Product (OCC + slug lock on published)
-- ---------------------------------------------------------------------------
CREATE OR REPLACE FUNCTION public.admin_create_furniture_product(
  p_actor_user_id UUID,
  p_category_id UUID,
  p_brand_id UUID,
  p_name TEXT,
  p_slug TEXT,
  p_short_description TEXT,
  p_description TEXT,
  p_manufacturer_model_number TEXT,
  p_request_id TEXT DEFAULT NULL
)
RETURNS JSONB
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = ''
AS $$
DECLARE
  v_row public.furniture_products%ROWTYPE;
BEGIN
  IF NOT public.admin_has_permission(p_actor_user_id, 'catalogue.products.create') THEN
    RETURN jsonb_build_object('outcome', 'forbidden');
  END IF;

  INSERT INTO public.furniture_products (
    category_id, brand_id, name, slug, short_description,
    description, manufacturer_model_number, publication_status
  )
  VALUES (
    p_category_id,
    p_brand_id,
    pg_catalog.btrim(p_name),
    pg_catalog.btrim(p_slug),
    NULLIF(pg_catalog.btrim(COALESCE(p_short_description, '')), ''),
    NULLIF(pg_catalog.btrim(COALESCE(p_description, '')), ''),
    NULLIF(pg_catalog.btrim(COALESCE(p_manufacturer_model_number, '')), ''),
    'draft'
  )
  RETURNING * INTO v_row;

  PERFORM public.record_admin_audit_log(
    p_actor_user_id, 'catalogue.product.create', 'furniture_products', v_row.id::text,
    p_request_id, 'succeeded',
    jsonb_build_object('slug', v_row.slug, 'category_id', v_row.category_id, 'brand_id', v_row.brand_id),
    'Created furniture product draft.'
  );

  RETURN jsonb_build_object('outcome', 'created', 'product', pg_catalog.to_jsonb(v_row));
EXCEPTION
  WHEN unique_violation THEN
    RETURN jsonb_build_object('outcome', 'duplicate_slug');
  WHEN foreign_key_violation THEN
    RETURN jsonb_build_object('outcome', 'invalid_reference');
  WHEN check_violation THEN
    RETURN jsonb_build_object('outcome', 'validation_failed', 'detail', SQLERRM);
END;
$$;

CREATE OR REPLACE FUNCTION public.admin_update_furniture_product(
  p_actor_user_id UUID,
  p_product_id UUID,
  p_expected_updated_at TIMESTAMPTZ,
  p_patch_name BOOLEAN, p_name TEXT,
  p_patch_slug BOOLEAN, p_slug TEXT,
  p_patch_category_id BOOLEAN, p_category_id UUID,
  p_patch_brand_id BOOLEAN, p_brand_id UUID,
  p_patch_short_description BOOLEAN, p_short_description TEXT,
  p_patch_description BOOLEAN, p_description TEXT,
  p_patch_model_number BOOLEAN, p_model_number TEXT,
  p_request_id TEXT DEFAULT NULL
)
RETURNS JSONB
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = ''
AS $$
DECLARE
  v_old public.furniture_products%ROWTYPE;
  v_new public.furniture_products%ROWTYPE;
  v_req_perm TEXT;
  v_readiness JSONB;
  v_action TEXT := 'catalogue.product.update';
BEGIN
  SELECT * INTO v_old FROM public.furniture_products WHERE id = p_product_id FOR UPDATE;
  IF NOT FOUND THEN
    RETURN jsonb_build_object('outcome', 'not_found');
  END IF;

  v_req_perm := CASE
    WHEN v_old.publication_status = 'draft' THEN 'catalogue.products.update_draft'
    ELSE 'catalogue.products.update_published'
  END;

  IF NOT public.admin_has_permission(p_actor_user_id, v_req_perm) THEN
    RETURN jsonb_build_object('outcome', 'forbidden');
  END IF;

  IF p_expected_updated_at IS NOT NULL AND v_old.updated_at <> p_expected_updated_at THEN
    RETURN jsonb_build_object('outcome', 'conflict', 'current_updated_at', v_old.updated_at);
  END IF;

  -- Protect public URLs by disallowing slug edits while product is published.
  IF p_patch_slug AND v_old.publication_status = 'published' AND pg_catalog.btrim(p_slug) <> v_old.slug THEN
    RETURN jsonb_build_object('outcome', 'published_slug_locked');
  END IF;

  UPDATE public.furniture_products
  SET
    name = CASE WHEN p_patch_name THEN pg_catalog.btrim(p_name) ELSE name END,
    slug = CASE WHEN p_patch_slug THEN pg_catalog.btrim(p_slug) ELSE slug END,
    category_id = CASE WHEN p_patch_category_id THEN p_category_id ELSE category_id END,
    brand_id = CASE WHEN p_patch_brand_id THEN p_brand_id ELSE brand_id END,
    short_description = CASE
      WHEN p_patch_short_description THEN NULLIF(pg_catalog.btrim(COALESCE(p_short_description, '')), '')
      ELSE short_description
    END,
    description = CASE
      WHEN p_patch_description THEN NULLIF(pg_catalog.btrim(COALESCE(p_description, '')), '')
      ELSE description
    END,
    manufacturer_model_number = CASE
      WHEN p_patch_model_number THEN NULLIF(pg_catalog.btrim(COALESCE(p_model_number, '')), '')
      ELSE manufacturer_model_number
    END
  WHERE id = p_product_id
  RETURNING * INTO v_new;

  -- Prevent silently invalidating an already-published product.
  IF v_new.publication_status = 'published' THEN
    v_readiness := public.admin_check_product_readiness(p_product_id);
    IF NOT COALESCE((v_readiness ->> 'is_ready')::boolean, false) THEN
      RAISE EXCEPTION 'published_integrity_violation' USING ERRCODE = '23514';
    END IF;
  END IF;

  IF v_new.slug <> v_old.slug THEN
    v_action := 'catalogue.product.slug_change';
  ELSIF v_new.category_id <> v_old.category_id THEN
    v_action := 'catalogue.product.category_change';
  ELSIF v_new.brand_id IS DISTINCT FROM v_old.brand_id THEN
    v_action := 'catalogue.product.brand_change';
  END IF;

  PERFORM public.record_admin_audit_log(
    p_actor_user_id, v_action, 'furniture_products', v_new.id::text,
    p_request_id, 'succeeded',
    jsonb_build_object('old_slug', v_old.slug, 'new_slug', v_new.slug, 'status', v_new.publication_status),
    'Updated furniture product.'
  );

  RETURN jsonb_build_object('outcome', 'updated', 'product', pg_catalog.to_jsonb(v_new));
EXCEPTION
  WHEN unique_violation THEN
    RETURN jsonb_build_object('outcome', 'duplicate_slug');
  WHEN foreign_key_violation THEN
    RETURN jsonb_build_object('outcome', 'invalid_reference');
  WHEN check_violation THEN
    IF SQLERRM = 'published_integrity_violation' THEN
      RETURN jsonb_build_object('outcome', 'published_integrity_violation');
    END IF;
    RETURN jsonb_build_object('outcome', 'validation_failed', 'detail', SQLERRM);
END;
$$;

-- ---------------------------------------------------------------------------
-- 3. Variant Create, Update & Safe Delete (enforces draft-only for PRODUCT_EDITOR)
-- ---------------------------------------------------------------------------
CREATE OR REPLACE FUNCTION public.admin_create_furniture_variant(
  p_actor_user_id UUID,
  p_product_id UUID,
  p_sku TEXT,
  p_variant_name TEXT,
  p_is_default BOOLEAN,
  p_manufacturer_variant_identifier TEXT,
  p_color_name TEXT,
  p_color_hex TEXT,
  p_width_mm INTEGER,
  p_depth_mm INTEGER,
  p_height_mm INTEGER,
  p_weight_grams INTEGER,
  p_is_active BOOLEAN,
  p_request_id TEXT DEFAULT NULL
)
RETURNS JSONB
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = ''
AS $$
DECLARE
  v_row public.furniture_product_variants%ROWTYPE;
BEGIN
  IF NOT public.admin_can_edit_furniture_product(p_actor_user_id, p_product_id, 'catalogue.variants.manage') THEN
    RETURN jsonb_build_object('outcome', 'forbidden');
  END IF;

  IF COALESCE(p_is_default, false) AND COALESCE(p_is_active, true) THEN
    UPDATE public.furniture_product_variants
    SET is_default = false
    WHERE product_id = p_product_id AND is_default = true;
  END IF;

  INSERT INTO public.furniture_product_variants (
    product_id, sku, variant_name, is_default, manufacturer_variant_identifier,
    color_name, color_hex, width_mm, depth_mm, height_mm, weight_grams, is_active
  )
  VALUES (
    p_product_id, pg_catalog.btrim(p_sku), pg_catalog.btrim(p_variant_name),
    COALESCE(p_is_default, false),
    NULLIF(pg_catalog.btrim(COALESCE(p_manufacturer_variant_identifier, '')), ''),
    NULLIF(pg_catalog.btrim(COALESCE(p_color_name, '')), ''),
    p_color_hex, p_width_mm, p_depth_mm, p_height_mm, p_weight_grams,
    COALESCE(p_is_active, true)
  )
  RETURNING * INTO v_row;

  PERFORM public.record_admin_audit_log(
    p_actor_user_id, 'catalogue.variant.create', 'furniture_product_variants', v_row.id::text,
    p_request_id, 'succeeded',
    jsonb_build_object('product_id', p_product_id, 'sku', v_row.sku, 'is_default', v_row.is_default),
    'Created furniture product variant.'
  );

  RETURN jsonb_build_object('outcome', 'created', 'variant', pg_catalog.to_jsonb(v_row));
EXCEPTION
  WHEN unique_violation THEN
    RETURN jsonb_build_object('outcome', 'duplicate_sku');
  WHEN foreign_key_violation THEN
    RETURN jsonb_build_object('outcome', 'not_found');
  WHEN check_violation THEN
    RETURN jsonb_build_object('outcome', 'validation_failed', 'detail', SQLERRM);
END;
$$;

CREATE OR REPLACE FUNCTION public.admin_update_furniture_variant(
  p_actor_user_id UUID,
  p_product_id UUID,
  p_variant_id UUID,
  p_expected_updated_at TIMESTAMPTZ,
  p_patch_sku BOOLEAN, p_sku TEXT,
  p_patch_variant_name BOOLEAN, p_variant_name TEXT,
  p_patch_is_default BOOLEAN, p_is_default BOOLEAN,
  p_patch_mfg_id BOOLEAN, p_mfg_id TEXT,
  p_patch_color_name BOOLEAN, p_color_name TEXT,
  p_patch_color_hex BOOLEAN, p_color_hex TEXT,
  p_patch_width_mm BOOLEAN, p_width_mm INTEGER,
  p_patch_depth_mm BOOLEAN, p_depth_mm INTEGER,
  p_patch_height_mm BOOLEAN, p_height_mm INTEGER,
  p_patch_weight_grams BOOLEAN, p_weight_grams INTEGER,
  p_patch_is_active BOOLEAN, p_is_active BOOLEAN,
  p_request_id TEXT DEFAULT NULL
)
RETURNS JSONB
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = ''
AS $$
DECLARE
  v_prod_status TEXT;
  v_old public.furniture_product_variants%ROWTYPE;
  v_new public.furniture_product_variants%ROWTYPE;
  v_remaining_active INTEGER;
BEGIN
  IF NOT public.admin_can_edit_furniture_product(p_actor_user_id, p_product_id, 'catalogue.variants.manage') THEN
    RETURN jsonb_build_object('outcome', 'forbidden');
  END IF;

  SELECT publication_status INTO v_prod_status FROM public.furniture_products WHERE id = p_product_id FOR UPDATE;
  SELECT * INTO v_old FROM public.furniture_product_variants WHERE id = p_variant_id AND product_id = p_product_id FOR UPDATE;
  IF NOT FOUND THEN
    RETURN jsonb_build_object('outcome', 'not_found');
  END IF;

  IF p_expected_updated_at IS NOT NULL AND v_old.updated_at <> p_expected_updated_at THEN
    RETURN jsonb_build_object('outcome', 'conflict', 'current_updated_at', v_old.updated_at);
  END IF;

  -- Prevent deactivating the final active variant on a published product.
  IF p_patch_is_active AND p_is_active = false AND v_old.is_active = true AND v_prod_status = 'published' THEN
    SELECT COUNT(*) INTO v_remaining_active
    FROM public.furniture_product_variants
    WHERE product_id = p_product_id AND is_active = true AND id <> p_variant_id;
    IF v_remaining_active < 1 THEN
      RETURN jsonb_build_object('outcome', 'published_integrity_violation');
    END IF;
  END IF;

  IF p_patch_is_default AND p_is_default = true THEN
    UPDATE public.furniture_product_variants
    SET is_default = false
    WHERE product_id = p_product_id AND id <> p_variant_id AND is_default = true;
  END IF;

  UPDATE public.furniture_product_variants
  SET
    sku = CASE WHEN p_patch_sku THEN pg_catalog.btrim(p_sku) ELSE sku END,
    variant_name = CASE WHEN p_patch_variant_name THEN pg_catalog.btrim(p_variant_name) ELSE variant_name END,
    is_default = CASE WHEN p_patch_is_default THEN p_is_default ELSE is_default END,
    manufacturer_variant_identifier = CASE WHEN p_patch_mfg_id THEN NULLIF(pg_catalog.btrim(COALESCE(p_mfg_id, '')), '') ELSE manufacturer_variant_identifier END,
    color_name = CASE WHEN p_patch_color_name THEN NULLIF(pg_catalog.btrim(COALESCE(p_color_name, '')), '') ELSE color_name END,
    color_hex = CASE WHEN p_patch_color_hex THEN p_color_hex ELSE color_hex END,
    width_mm = CASE WHEN p_patch_width_mm THEN p_width_mm ELSE width_mm END,
    depth_mm = CASE WHEN p_patch_depth_mm THEN p_depth_mm ELSE depth_mm END,
    height_mm = CASE WHEN p_patch_height_mm THEN p_height_mm ELSE height_mm END,
    weight_grams = CASE WHEN p_patch_weight_grams THEN p_weight_grams ELSE weight_grams END,
    is_active = CASE WHEN p_patch_is_active THEN p_is_active ELSE is_active END
  WHERE id = p_variant_id AND product_id = p_product_id
  RETURNING * INTO v_new;

  PERFORM public.record_admin_audit_log(
    p_actor_user_id,
    CASE WHEN v_new.sku <> v_old.sku THEN 'catalogue.variant.sku_change' WHEN v_old.is_active AND NOT v_new.is_active THEN 'catalogue.variant.deactivate' ELSE 'catalogue.variant.update' END,
    'furniture_product_variants', v_new.id::text, p_request_id, 'succeeded',
    jsonb_build_object('product_id', p_product_id, 'old_sku', v_old.sku, 'new_sku', v_new.sku, 'is_active', v_new.is_active),
    'Updated furniture product variant.'
  );

  RETURN jsonb_build_object('outcome', 'updated', 'variant', pg_catalog.to_jsonb(v_new));
EXCEPTION
  WHEN unique_violation THEN
    RETURN jsonb_build_object('outcome', 'duplicate_sku');
  WHEN check_violation THEN
    RETURN jsonb_build_object('outcome', 'validation_failed', 'detail', SQLERRM);
END;
$$;

CREATE OR REPLACE FUNCTION public.admin_delete_furniture_variant(
  p_actor_user_id UUID,
  p_product_id UUID,
  p_variant_id UUID,
  p_request_id TEXT DEFAULT NULL
)
RETURNS JSONB
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = ''
AS $$
DECLARE
  v_prod_status TEXT;
  v_old public.furniture_product_variants%ROWTYPE;
  v_remaining_active INTEGER;
  v_img_count INTEGER;
  v_offer_count INTEGER;
BEGIN
  IF NOT public.admin_can_edit_furniture_product(p_actor_user_id, p_product_id, 'catalogue.variants.manage') THEN
    RETURN jsonb_build_object('outcome', 'forbidden');
  END IF;

  SELECT publication_status INTO v_prod_status FROM public.furniture_products WHERE id = p_product_id FOR UPDATE;
  SELECT * INTO v_old FROM public.furniture_product_variants WHERE id = p_variant_id AND product_id = p_product_id FOR UPDATE;
  IF NOT FOUND THEN
    RETURN jsonb_build_object('outcome', 'not_found');
  END IF;

  SELECT COUNT(*) INTO v_img_count FROM public.furniture_product_images WHERE variant_id = p_variant_id;
  SELECT COUNT(*) INTO v_offer_count FROM public.furniture_retailer_offers WHERE variant_id = p_variant_id;
  IF v_img_count > 0 OR v_offer_count > 0 THEN
    RETURN jsonb_build_object('outcome', 'has_dependencies');
  END IF;

  IF v_prod_status = 'published' AND v_old.is_active THEN
    SELECT COUNT(*) INTO v_remaining_active
    FROM public.furniture_product_variants
    WHERE product_id = p_product_id AND is_active = true AND id <> p_variant_id;
    IF v_remaining_active < 1 THEN
      RETURN jsonb_build_object('outcome', 'published_integrity_violation');
    END IF;
  END IF;

  DELETE FROM public.furniture_product_variants WHERE id = p_variant_id AND product_id = p_product_id;

  PERFORM public.record_admin_audit_log(
    p_actor_user_id, 'catalogue.variant.delete', 'furniture_product_variants', p_variant_id::text,
    p_request_id, 'succeeded',
    jsonb_build_object('product_id', p_product_id, 'sku', v_old.sku),
    'Deleted unreferenced furniture product variant.'
  );

  RETURN jsonb_build_object('outcome', 'deleted', 'variant_id', p_variant_id);
END;
$$;

-- ---------------------------------------------------------------------------
-- 4. Style & Room Classifications + Lifecycle Transitions
-- ---------------------------------------------------------------------------
CREATE OR REPLACE FUNCTION public.admin_replace_product_classifications(
  p_actor_user_id UUID,
  p_product_id UUID,
  p_style_ids UUID[],
  p_room_types TEXT[],
  p_request_id TEXT DEFAULT NULL
)
RETURNS JSONB
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = ''
AS $$
DECLARE
  v_status TEXT;
  v_req_perm TEXT;
  v_sid UUID;
  v_rt TEXT;
BEGIN
  SELECT publication_status INTO v_status FROM public.furniture_products WHERE id = p_product_id FOR UPDATE;
  IF NOT FOUND THEN
    RETURN jsonb_build_object('outcome', 'not_found');
  END IF;

  v_req_perm := CASE WHEN v_status = 'draft' THEN 'catalogue.products.update_draft' ELSE 'catalogue.products.update_published' END;
  IF NOT public.admin_has_permission(p_actor_user_id, v_req_perm) THEN
    RETURN jsonb_build_object('outcome', 'forbidden');
  END IF;

  DELETE FROM public.furniture_product_styles WHERE product_id = p_product_id;
  IF p_style_ids IS NOT NULL THEN
    FOREACH v_sid IN ARRAY p_style_ids LOOP
      INSERT INTO public.furniture_product_styles (product_id, style_id, source_type)
      VALUES (p_product_id, v_sid, 'manual_curated')
      ON CONFLICT DO NOTHING;
    END LOOP;
  END IF;

  DELETE FROM public.furniture_product_room_types WHERE product_id = p_product_id;
  IF p_room_types IS NOT NULL THEN
    FOREACH v_rt IN ARRAY p_room_types LOOP
      INSERT INTO public.furniture_product_room_types (product_id, room_type, source_type)
      VALUES (p_product_id, v_rt, 'manual_curated')
      ON CONFLICT DO NOTHING;
    END LOOP;
  END IF;

  PERFORM public.record_admin_audit_log(
    p_actor_user_id, 'catalogue.product.classifications_update', 'furniture_products', p_product_id::text,
    p_request_id, 'succeeded',
    jsonb_build_object(
      'style_count', COALESCE(pg_catalog.cardinality(p_style_ids), 0),
      'room_type_count', COALESCE(pg_catalog.cardinality(p_room_types), 0)
    ),
    'Updated product style and room-type classifications.'
  );

  RETURN jsonb_build_object('outcome', 'updated');
EXCEPTION
  WHEN foreign_key_violation THEN
    RETURN jsonb_build_object('outcome', 'invalid_reference');
  WHEN check_violation THEN
    RETURN jsonb_build_object('outcome', 'validation_failed', 'detail', SQLERRM);
END;
$$;

CREATE OR REPLACE FUNCTION public.admin_transition_furniture_product_status(
  p_actor_user_id UUID,
  p_product_id UUID,
  p_target_status TEXT,
  p_expected_updated_at TIMESTAMPTZ,
  p_reason TEXT,
  p_request_id TEXT DEFAULT NULL
)
RETURNS JSONB
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = ''
AS $$
DECLARE
  v_old public.furniture_products%ROWTYPE;
  v_new public.furniture_products%ROWTYPE;
  v_req_perm TEXT;
  v_action TEXT;
  v_readiness JSONB;
BEGIN
  IF p_target_status NOT IN ('draft', 'published', 'archived') THEN
    RETURN jsonb_build_object('outcome', 'invalid_transition');
  END IF;

  SELECT * INTO v_old FROM public.furniture_products WHERE id = p_product_id FOR UPDATE;
  IF NOT FOUND THEN
    RETURN jsonb_build_object('outcome', 'not_found');
  END IF;

  v_req_perm := CASE
    WHEN p_target_status = 'published' THEN 'catalogue.products.publish'
    WHEN p_target_status = 'draft' AND v_old.publication_status = 'published' THEN 'catalogue.products.publish'
    ELSE 'catalogue.products.archive'
  END;

  IF NOT public.admin_has_permission(p_actor_user_id, v_req_perm) THEN
    RETURN jsonb_build_object('outcome', 'forbidden');
  END IF;

  IF p_expected_updated_at IS NOT NULL AND v_old.updated_at <> p_expected_updated_at THEN
    RETURN jsonb_build_object('outcome', 'conflict', 'current_updated_at', v_old.updated_at);
  END IF;

  -- Idempotent no-op if already in target status.
  IF v_old.publication_status = p_target_status THEN
    RETURN jsonb_build_object('outcome', 'unchanged', 'product', pg_catalog.to_jsonb(v_old));
  END IF;

  -- Archived products must restore to draft first (never directly to published).
  IF v_old.publication_status = 'archived' AND p_target_status = 'published' THEN
    RETURN jsonb_build_object('outcome', 'invalid_transition');
  END IF;

  IF p_target_status = 'published' THEN
    v_readiness := public.admin_check_product_readiness(p_product_id);
    IF NOT COALESCE((v_readiness ->> 'is_ready')::boolean, false) THEN
      RETURN jsonb_build_object('outcome', 'not_ready', 'readiness', v_readiness);
    END IF;
    v_action := 'catalogue.product.publish';
    UPDATE public.furniture_products
    SET publication_status = 'published',
        published_at = pg_catalog.now(),
        archived_at = NULL
    WHERE id = p_product_id
    RETURNING * INTO v_new;
  ELSIF p_target_status = 'draft' THEN
    v_action := CASE WHEN v_old.publication_status = 'published' THEN 'catalogue.product.unpublish' ELSE 'catalogue.product.restore' END;
    UPDATE public.furniture_products
    SET publication_status = 'draft',
        archived_at = NULL
    WHERE id = p_product_id
    RETURNING * INTO v_new;
  ELSE
    v_action := 'catalogue.product.archive';
    UPDATE public.furniture_products
    SET publication_status = 'archived',
        archived_at = pg_catalog.now()
    WHERE id = p_product_id
    RETURNING * INTO v_new;
  END IF;

  PERFORM public.record_admin_audit_log(
    p_actor_user_id, v_action, 'furniture_products', v_new.id::text,
    p_request_id, 'succeeded',
    jsonb_build_object('old_status', v_old.publication_status, 'new_status', v_new.publication_status),
    COALESCE(NULLIF(pg_catalog.btrim(COALESCE(p_reason, '')), ''), 'Changed product publication lifecycle status.')
  );

  RETURN jsonb_build_object('outcome', 'transitioned', 'product', pg_catalog.to_jsonb(v_new));
END;
$$;

-- Restrict execution strictly to service_role.
REVOKE ALL ON FUNCTION public.admin_check_product_readiness(UUID) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.admin_check_product_readiness(UUID) TO service_role;

REVOKE ALL ON FUNCTION public.admin_create_furniture_product(UUID, UUID, UUID, TEXT, TEXT, TEXT, TEXT, TEXT, TEXT) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.admin_create_furniture_product(UUID, UUID, UUID, TEXT, TEXT, TEXT, TEXT, TEXT, TEXT) TO service_role;

REVOKE ALL ON FUNCTION public.admin_update_furniture_product(UUID, UUID, TIMESTAMPTZ, BOOLEAN, TEXT, BOOLEAN, TEXT, BOOLEAN, UUID, BOOLEAN, UUID, BOOLEAN, TEXT, BOOLEAN, TEXT, BOOLEAN, TEXT, TEXT) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.admin_update_furniture_product(UUID, UUID, TIMESTAMPTZ, BOOLEAN, TEXT, BOOLEAN, TEXT, BOOLEAN, UUID, BOOLEAN, UUID, BOOLEAN, TEXT, BOOLEAN, TEXT, BOOLEAN, TEXT, TEXT) TO service_role;

REVOKE ALL ON FUNCTION public.admin_create_furniture_variant(UUID, UUID, TEXT, TEXT, BOOLEAN, TEXT, TEXT, TEXT, INTEGER, INTEGER, INTEGER, INTEGER, BOOLEAN, TEXT) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.admin_create_furniture_variant(UUID, UUID, TEXT, TEXT, BOOLEAN, TEXT, TEXT, TEXT, INTEGER, INTEGER, INTEGER, INTEGER, BOOLEAN, TEXT) TO service_role;

REVOKE ALL ON FUNCTION public.admin_update_furniture_variant(UUID, UUID, UUID, TIMESTAMPTZ, BOOLEAN, TEXT, BOOLEAN, TEXT, BOOLEAN, BOOLEAN, BOOLEAN, TEXT, BOOLEAN, TEXT, BOOLEAN, TEXT, BOOLEAN, INTEGER, BOOLEAN, INTEGER, BOOLEAN, INTEGER, BOOLEAN, INTEGER, BOOLEAN, BOOLEAN, TEXT) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.admin_update_furniture_variant(UUID, UUID, UUID, TIMESTAMPTZ, BOOLEAN, TEXT, BOOLEAN, TEXT, BOOLEAN, BOOLEAN, BOOLEAN, TEXT, BOOLEAN, TEXT, BOOLEAN, TEXT, BOOLEAN, INTEGER, BOOLEAN, INTEGER, BOOLEAN, INTEGER, BOOLEAN, INTEGER, BOOLEAN, BOOLEAN, TEXT) TO service_role;

REVOKE ALL ON FUNCTION public.admin_delete_furniture_variant(UUID, UUID, UUID, TEXT) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.admin_delete_furniture_variant(UUID, UUID, UUID, TEXT) TO service_role;

REVOKE ALL ON FUNCTION public.admin_replace_product_classifications(UUID, UUID, UUID[], TEXT[], TEXT) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.admin_replace_product_classifications(UUID, UUID, UUID[], TEXT[], TEXT) TO service_role;

REVOKE ALL ON FUNCTION public.admin_transition_furniture_product_status(UUID, UUID, TEXT, TIMESTAMPTZ, TEXT, TEXT) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.admin_transition_furniture_product_status(UUID, UUID, TEXT, TIMESTAMPTZ, TEXT, TEXT) TO service_role;
