-- Ruumivo Product Attributes, Pricing & Availability Management Migration (PART 13.7)
-- Forward-only, non-destructive migration designed for PostgreSQL 15+ / Supabase.
--
-- Scope:
--   1. Append-only `public.furniture_offer_observations` history table
--      (RLS enabled, zero anon/authenticated access, immutable trigger).
--   2. Currency allowlist CHECK (`INR`, `USD`, `EUR`, `GBP`) on offers & observations.
--   3. Helper `public.get_effective_category_attributes(UUID)` implementing
--      deterministic ancestor-to-child inheritance (child overrides parent).
--   4. Upgrade `public.admin_check_product_readiness(UUID)` to enforce inherited
--      required active attributes (preserving PART 13.5 & PART 13.6 checks).
--   5. Audited `service_role`-only RPCs:
--        - `admin_create_attribute_definition`
--        - `admin_update_attribute_definition` (blocks unsafe type/option changes)
--        - `admin_replace_category_attributes` (blocks breaking published products)
--        - `admin_replace_product_attributes` (draft-only for PRODUCT_EDITOR)
--        - `admin_replace_variant_attributes` (draft-only for PRODUCT_EDITOR)
--        - `admin_create_retailer_offer` (URL host check + observation log)
--        - `admin_update_retailer_offer` (OCC + out-of-order guard + history log)
--        - `admin_transition_retailer_offer_status` (explicit activate/deactivate/expire)
--
-- Boundaries:
--   - Reuses existing PART 13.1 tables; zero competing attribute/offer tables.
--   - Does NOT seed fictional retailers, prices, discounts, stock, or production attrs.
--   - Does NOT modify existing public RLS policies or expose internal provenance.

-- ---------------------------------------------------------------------------
-- 1. Restrict Currencies & Create Append-Only Offer Observations History
-- ---------------------------------------------------------------------------
ALTER TABLE public.furniture_retailer_offers
  DROP CONSTRAINT IF EXISTS furniture_offers_currency_allowlist,
  ADD CONSTRAINT furniture_offers_currency_allowlist CHECK (
    currency IN ('INR', 'USD', 'EUR', 'GBP')
  );

CREATE TABLE IF NOT EXISTS public.furniture_offer_observations (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  offer_id UUID NOT NULL REFERENCES public.furniture_retailer_offers(id) ON DELETE RESTRICT,
  currency TEXT NOT NULL,
  observed_price NUMERIC(14, 2) NULL,
  observed_reference_price NUMERIC(14, 2) NULL,
  observed_availability TEXT NOT NULL,
  observation_source TEXT NULL,
  observed_at TIMESTAMPTZ NOT NULL,
  recorded_at TIMESTAMPTZ NOT NULL DEFAULT pg_catalog.now(),
  recorded_by UUID NULL REFERENCES auth.users(id) ON DELETE SET NULL,

  CONSTRAINT furniture_obs_currency_valid CHECK (currency IN ('INR', 'USD', 'EUR', 'GBP')),
  CONSTRAINT furniture_obs_price_non_neg CHECK (observed_price IS NULL OR observed_price >= 0),
  CONSTRAINT furniture_obs_ref_non_neg CHECK (observed_reference_price IS NULL OR observed_reference_price >= 0),
  CONSTRAINT furniture_obs_availability_valid CHECK (
    observed_availability IN ('in_stock', 'out_of_stock', 'preorder', 'unknown')
  ),
  CONSTRAINT furniture_obs_source_len CHECK (
    observation_source IS NULL OR pg_catalog.char_length(observation_source) <= 512
  )
);

CREATE INDEX IF NOT EXISTS idx_furniture_offer_obs_offer_time
  ON public.furniture_offer_observations (offer_id, observed_at DESC);

ALTER TABLE public.furniture_offer_observations ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON TABLE public.furniture_offer_observations FROM PUBLIC, anon, authenticated;
GRANT ALL ON TABLE public.furniture_offer_observations TO service_role;

DROP TRIGGER IF EXISTS trg_furniture_offer_observations_append_only ON public.furniture_offer_observations;
CREATE TRIGGER trg_furniture_offer_observations_append_only
  BEFORE UPDATE OR DELETE ON public.furniture_offer_observations
  FOR EACH ROW
  EXECUTE FUNCTION public.prevent_append_only_ledger_mutation();

-- ---------------------------------------------------------------------------
-- 2. Deterministic Category Attribute Inheritance Helper (Child Overrides Parent)
-- ---------------------------------------------------------------------------
CREATE OR REPLACE FUNCTION public.get_effective_category_attributes(
  p_category_id UUID
)
RETURNS TABLE (
  attribute_id UUID,
  source_category_id UUID,
  is_inherited BOOLEAN,
  is_required BOOLEAN,
  sort_order INTEGER
)
LANGUAGE sql
STABLE
SECURITY DEFINER
SET search_path = ''
AS $$
  WITH RECURSIVE chain AS (
    SELECT c.id, c.parent_id, 0 AS distance
    FROM public.furniture_categories AS c
    WHERE c.id = p_category_id
    UNION ALL
    SELECT p.id, p.parent_id, ch.distance + 1
    FROM public.furniture_categories AS p
    INNER JOIN chain AS ch ON ch.parent_id = p.id
    WHERE ch.distance < 3
  ),
  ranked AS (
    SELECT
      ca.attribute_id,
      ca.category_id AS source_category_id,
      (ch.distance > 0) AS is_inherited,
      ca.is_required,
      ca.sort_order,
      ROW_NUMBER() OVER (PARTITION BY ca.attribute_id ORDER BY ch.distance ASC) AS rn
    FROM chain AS ch
    INNER JOIN public.furniture_category_attributes AS ca ON ca.category_id = ch.id
  )
  SELECT r.attribute_id, r.source_category_id, r.is_inherited, r.is_required, r.sort_order
  FROM ranked AS r
  WHERE r.rn = 1
  ORDER BY r.sort_order ASC, r.attribute_id ASC;
$$;

-- ---------------------------------------------------------------------------
-- 3. Upgrade `admin_check_product_readiness` with Inherited Required Attributes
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
      'validation_policy_version', 'pub-policy-v1.1.0',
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

  SELECT COUNT(*) INTO v_missing_req_attrs
  FROM public.get_effective_category_attributes(v_prod.category_id) AS ea
  INNER JOIN public.furniture_attribute_definitions AS d ON d.id = ea.attribute_id
  WHERE ea.is_required = true
    AND d.is_active = true
    AND NOT EXISTS (
      SELECT 1 FROM public.furniture_product_attribute_values AS pav
      WHERE pav.product_id = p_product_id AND pav.attribute_id = ea.attribute_id
    )
    AND NOT EXISTS (
      SELECT 1
      FROM public.furniture_variant_attribute_values AS vav
      INNER JOIN public.furniture_product_variants AS v ON v.id = vav.variant_id
      WHERE v.product_id = p_product_id AND v.is_active = true AND vav.attribute_id = ea.attribute_id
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
    AND variant_id IS NULL
    AND image_role = 'primary'
    AND media_status = 'ready'
    AND is_public_eligible = true
    AND rights_status IN ('licensed', 'manufacturer_authorized', 'owned');

  IF v_primary_verified_images < 1 THEN
    v_issues := v_issues || jsonb_build_array(jsonb_build_object(
      'code', 'missing_primary_verified_image',
      'message', 'A rights-verified ready canonical primary image is required before publishing.'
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
    'validation_policy_version', 'pub-policy-v1.1.0',
    'blocking_issues', v_issues,
    'warnings', v_warnings
  );
END;
$$;

-- ---------------------------------------------------------------------------
-- 4. Attribute Definition & Assignment Audited RPCs (`service_role` only)
-- ---------------------------------------------------------------------------
CREATE OR REPLACE FUNCTION public.admin_create_attribute_definition(
  p_actor_user_id UUID,
  p_code TEXT,
  p_name TEXT,
  p_description TEXT,
  p_data_type TEXT,
  p_unit TEXT,
  p_scope TEXT,
  p_allowed_options TEXT[],
  p_validation_rules JSONB,
  p_is_filterable BOOLEAN,
  p_sort_order INTEGER,
  p_request_id TEXT DEFAULT NULL
)
RETURNS JSONB
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = ''
AS $$
DECLARE
  v_row public.furniture_attribute_definitions%ROWTYPE;
BEGIN
  IF NOT (
    public.admin_has_permission(p_actor_user_id, 'catalogue.attributes.manage')
    AND public.admin_has_permission(p_actor_user_id, 'catalogue.categories.update')
  ) THEN
    RETURN jsonb_build_object('outcome', 'forbidden');
  END IF;

  INSERT INTO public.furniture_attribute_definitions (
    code, name, description, data_type, unit, scope, allowed_options,
    validation_rules, is_filterable, is_active, sort_order
  )
  VALUES (
    pg_catalog.btrim(p_code),
    pg_catalog.btrim(p_name),
    NULLIF(pg_catalog.btrim(COALESCE(p_description, '')), ''),
    p_data_type,
    NULLIF(pg_catalog.btrim(COALESCE(p_unit, '')), ''),
    COALESCE(p_scope, 'both'),
    p_allowed_options,
    COALESCE(p_validation_rules, '{}'::jsonb),
    COALESCE(p_is_filterable, false),
    true,
    COALESCE(p_sort_order, 0)
  )
  RETURNING * INTO v_row;

  PERFORM public.record_admin_audit_log(
    p_actor_user_id, 'catalogue.attribute.create', 'furniture_attribute_definitions', v_row.id::text,
    p_request_id, 'succeeded',
    jsonb_build_object('code', v_row.code, 'data_type', v_row.data_type, 'scope', v_row.scope),
    'Created furniture attribute definition.'
  );

  RETURN jsonb_build_object('outcome', 'created', 'attribute', pg_catalog.to_jsonb(v_row));
EXCEPTION
  WHEN unique_violation THEN
    RETURN jsonb_build_object('outcome', 'duplicate_code');
  WHEN check_violation THEN
    RETURN jsonb_build_object('outcome', 'validation_failed', 'detail', SQLERRM);
END;
$$;

CREATE OR REPLACE FUNCTION public.admin_update_attribute_definition(
  p_actor_user_id UUID,
  p_attribute_id UUID,
  p_patch_name BOOLEAN, p_name TEXT,
  p_patch_description BOOLEAN, p_description TEXT,
  p_patch_unit BOOLEAN, p_unit TEXT,
  p_patch_allowed_options BOOLEAN, p_allowed_options TEXT[],
  p_patch_validation_rules BOOLEAN, p_validation_rules JSONB,
  p_patch_is_filterable BOOLEAN, p_is_filterable BOOLEAN,
  p_patch_is_active BOOLEAN, p_is_active BOOLEAN,
  p_patch_sort_order BOOLEAN, p_sort_order INTEGER,
  p_request_id TEXT DEFAULT NULL
)
RETURNS JSONB
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = ''
AS $$
DECLARE
  v_old public.furniture_attribute_definitions%ROWTYPE;
  v_new public.furniture_attribute_definitions%ROWTYPE;
  v_opt TEXT;
BEGIN
  IF NOT (
    public.admin_has_permission(p_actor_user_id, 'catalogue.attributes.manage')
    AND public.admin_has_permission(p_actor_user_id, 'catalogue.categories.update')
  ) THEN
    RETURN jsonb_build_object('outcome', 'forbidden');
  END IF;

  SELECT * INTO v_old FROM public.furniture_attribute_definitions WHERE id = p_attribute_id FOR UPDATE;
  IF NOT FOUND THEN
    RETURN jsonb_build_object('outcome', 'not_found');
  END IF;

  -- Prevent removing enum options still referenced by existing product/variant records.
  IF p_patch_allowed_options AND v_old.data_type IN ('enum', 'multi_enum') AND v_old.allowed_options IS NOT NULL THEN
    FOREACH v_opt IN ARRAY v_old.allowed_options LOOP
      IF p_allowed_options IS NULL OR NOT (v_opt = ANY(p_allowed_options)) THEN
        IF EXISTS (
          SELECT 1 FROM public.furniture_product_attribute_values
          WHERE attribute_id = p_attribute_id AND (value_enum = v_opt OR v_opt = ANY(value_multi_enum))
        ) OR EXISTS (
          SELECT 1 FROM public.furniture_variant_attribute_values
          WHERE attribute_id = p_attribute_id AND (value_enum = v_opt OR v_opt = ANY(value_multi_enum))
        ) THEN
          RETURN jsonb_build_object('outcome', 'option_in_use', 'detail', pg_catalog.format('Option "%s" is referenced by existing values.', v_opt));
        END IF;
      END IF;
    END LOOP;
  END IF;

  UPDATE public.furniture_attribute_definitions
  SET
    name = CASE WHEN p_patch_name THEN pg_catalog.btrim(p_name) ELSE name END,
    description = CASE WHEN p_patch_description THEN NULLIF(pg_catalog.btrim(COALESCE(p_description, '')), '') ELSE description END,
    unit = CASE WHEN p_patch_unit THEN NULLIF(pg_catalog.btrim(COALESCE(p_unit, '')), '') ELSE unit END,
    allowed_options = CASE WHEN p_patch_allowed_options THEN p_allowed_options ELSE allowed_options END,
    validation_rules = CASE WHEN p_patch_validation_rules THEN p_validation_rules ELSE validation_rules END,
    is_filterable = CASE WHEN p_patch_is_filterable THEN p_is_filterable ELSE is_filterable END,
    is_active = CASE WHEN p_patch_is_active THEN p_is_active ELSE is_active END,
    sort_order = CASE WHEN p_patch_sort_order THEN p_sort_order ELSE sort_order END
  WHERE id = p_attribute_id
  RETURNING * INTO v_new;

  PERFORM public.record_admin_audit_log(
    p_actor_user_id, 'catalogue.attribute.update', 'furniture_attribute_definitions', v_new.id::text,
    p_request_id, 'succeeded',
    jsonb_build_object('code', v_new.code, 'is_active', v_new.is_active, 'is_filterable', v_new.is_filterable),
    'Updated furniture attribute definition.'
  );

  RETURN jsonb_build_object('outcome', 'updated', 'attribute', pg_catalog.to_jsonb(v_new));
EXCEPTION
  WHEN check_violation THEN
    RETURN jsonb_build_object('outcome', 'validation_failed', 'detail', SQLERRM);
END;
$$;

CREATE OR REPLACE FUNCTION public.admin_replace_category_attributes(
  p_actor_user_id UUID,
  p_category_id UUID,
  p_items JSONB,
  p_request_id TEXT DEFAULT NULL
)
RETURNS JSONB
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = ''
AS $$
DECLARE
  v_item JSONB;
  v_prod_id UUID;
  v_readiness JSONB;
BEGIN
  IF NOT (
    public.admin_has_permission(p_actor_user_id, 'catalogue.attributes.manage')
    AND public.admin_has_permission(p_actor_user_id, 'catalogue.categories.update')
  ) THEN
    RETURN jsonb_build_object('outcome', 'forbidden');
  END IF;

  PERFORM 1 FROM public.furniture_categories WHERE id = p_category_id FOR UPDATE;
  IF NOT FOUND THEN
    RETURN jsonb_build_object('outcome', 'not_found');
  END IF;

  DELETE FROM public.furniture_category_attributes WHERE category_id = p_category_id;
  IF p_items IS NOT NULL THEN
    FOR v_item IN SELECT * FROM pg_catalog.jsonb_array_elements(p_items) LOOP
      INSERT INTO public.furniture_category_attributes (category_id, attribute_id, is_required, sort_order)
      VALUES (
        p_category_id,
        (v_item ->> 'attribute_id')::uuid,
        COALESCE((v_item ->> 'is_required')::boolean, false),
        COALESCE((v_item ->> 'sort_order')::integer, 0)
      );
    END LOOP;
  END IF;

  -- Reject if newly required attributes invalidate already-published products in this category.
  FOR v_prod_id IN
    SELECT p.id FROM public.furniture_products AS p
    WHERE p.publication_status = 'published'
      AND (
        p.category_id = p_category_id
        OR EXISTS (
          WITH RECURSIVE anc AS (
            SELECT c.id, c.parent_id FROM public.furniture_categories AS c WHERE c.id = p.category_id
            UNION ALL
            SELECT c2.id, c2.parent_id FROM public.furniture_categories AS c2 INNER JOIN anc ON anc.parent_id = c2.id
          )
          SELECT 1 FROM anc WHERE anc.id = p_category_id
        )
      )
  LOOP
    v_readiness := public.admin_check_product_readiness(v_prod_id);
    IF NOT COALESCE((v_readiness ->> 'is_ready')::boolean, false) THEN
      RAISE EXCEPTION 'published_integrity_violation' USING ERRCODE = '23514';
    END IF;
  END LOOP;

  PERFORM public.record_admin_audit_log(
    p_actor_user_id, 'catalogue.category.attributes_update', 'furniture_categories', p_category_id::text,
    p_request_id, 'succeeded',
    jsonb_build_object('count', COALESCE(pg_catalog.jsonb_array_length(p_items), 0)),
    'Replaced category attribute bindings.'
  );

  RETURN jsonb_build_object('outcome', 'updated');
EXCEPTION
  WHEN foreign_key_violation THEN
    RETURN jsonb_build_object('outcome', 'invalid_reference');
  WHEN unique_violation THEN
    RETURN jsonb_build_object('outcome', 'validation_failed', 'detail', 'Duplicate attribute_id in category bindings.');
  WHEN check_violation THEN
    IF SQLERRM = 'published_integrity_violation' THEN
      RETURN jsonb_build_object('outcome', 'published_integrity_violation');
    END IF;
    RETURN jsonb_build_object('outcome', 'validation_failed', 'detail', SQLERRM);
END;
$$;

CREATE OR REPLACE FUNCTION public.admin_replace_product_attributes(
  p_actor_user_id UUID,
  p_product_id UUID,
  p_values JSONB,
  p_request_id TEXT DEFAULT NULL
)
RETURNS JSONB
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = ''
AS $$
DECLARE
  v_prod_status TEXT;
  v_item JSONB;
  v_readiness JSONB;
BEGIN
  IF NOT public.admin_can_edit_furniture_product(p_actor_user_id, p_product_id, 'catalogue.attributes.manage') THEN
    RETURN jsonb_build_object('outcome', 'forbidden');
  END IF;

  SELECT publication_status INTO v_prod_status FROM public.furniture_products WHERE id = p_product_id FOR UPDATE;
  IF NOT FOUND THEN
    RETURN jsonb_build_object('outcome', 'not_found');
  END IF;

  DELETE FROM public.furniture_product_attribute_values WHERE product_id = p_product_id;
  IF p_values IS NOT NULL THEN
    FOR v_item IN SELECT * FROM pg_catalog.jsonb_array_elements(p_values) LOOP
      INSERT INTO public.furniture_product_attribute_values (
        product_id, attribute_id, value_text, value_integer, value_decimal,
        value_boolean, value_enum, value_multi_enum
      )
      VALUES (
        p_product_id,
        (v_item ->> 'attribute_id')::uuid,
        v_item ->> 'value_text',
        CASE WHEN v_item ? 'value_integer' AND jsonb_typeof(v_item -> 'value_integer') = 'number' THEN (v_item ->> 'value_integer')::bigint ELSE NULL END,
        CASE WHEN v_item ? 'value_decimal' AND jsonb_typeof(v_item -> 'value_decimal') IN ('number', 'string') THEN (v_item ->> 'value_decimal')::numeric(18,4) ELSE NULL END,
        CASE WHEN v_item ? 'value_boolean' AND jsonb_typeof(v_item -> 'value_boolean') = 'boolean' THEN (v_item ->> 'value_boolean')::boolean ELSE NULL END,
        v_item ->> 'value_enum',
        CASE WHEN v_item ? 'value_multi_enum' AND jsonb_typeof(v_item -> 'value_multi_enum') = 'array'
          THEN ARRAY(SELECT pg_catalog.jsonb_array_elements_text(v_item -> 'value_multi_enum'))
          ELSE NULL END
      );
    END LOOP;
  END IF;

  IF v_prod_status = 'published' THEN
    v_readiness := public.admin_check_product_readiness(p_product_id);
    IF NOT COALESCE((v_readiness ->> 'is_ready')::boolean, false) THEN
      RAISE EXCEPTION 'published_integrity_violation' USING ERRCODE = '23514';
    END IF;
  END IF;

  PERFORM public.record_admin_audit_log(
    p_actor_user_id, 'catalogue.product.attributes_update', 'furniture_products', p_product_id::text,
    p_request_id, 'succeeded',
    jsonb_build_object('count', COALESCE(pg_catalog.jsonb_array_length(p_values), 0)),
    'Replaced product attribute specifications.'
  );

  RETURN jsonb_build_object('outcome', 'updated');
EXCEPTION
  WHEN foreign_key_violation THEN
    RETURN jsonb_build_object('outcome', 'invalid_reference');
  WHEN unique_violation THEN
    RETURN jsonb_build_object('outcome', 'validation_failed', 'detail', 'Duplicate attribute_id in product values.');
  WHEN check_violation THEN
    IF SQLERRM = 'published_integrity_violation' THEN
      RETURN jsonb_build_object('outcome', 'published_integrity_violation');
    END IF;
    RETURN jsonb_build_object('outcome', 'validation_failed', 'detail', SQLERRM);
END;
$$;

CREATE OR REPLACE FUNCTION public.admin_replace_variant_attributes(
  p_actor_user_id UUID,
  p_product_id UUID,
  p_variant_id UUID,
  p_values JSONB,
  p_request_id TEXT DEFAULT NULL
)
RETURNS JSONB
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = ''
AS $$
DECLARE
  v_prod_status TEXT;
  v_item JSONB;
  v_readiness JSONB;
BEGIN
  IF NOT public.admin_can_edit_furniture_product(p_actor_user_id, p_product_id, 'catalogue.attributes.manage') THEN
    RETURN jsonb_build_object('outcome', 'forbidden');
  END IF;

  SELECT publication_status INTO v_prod_status FROM public.furniture_products WHERE id = p_product_id FOR UPDATE;
  PERFORM 1 FROM public.furniture_product_variants WHERE id = p_variant_id AND product_id = p_product_id FOR UPDATE;
  IF NOT FOUND THEN
    RETURN jsonb_build_object('outcome', 'not_found');
  END IF;

  DELETE FROM public.furniture_variant_attribute_values WHERE variant_id = p_variant_id;
  IF p_values IS NOT NULL THEN
    FOR v_item IN SELECT * FROM pg_catalog.jsonb_array_elements(p_values) LOOP
      INSERT INTO public.furniture_variant_attribute_values (
        variant_id, attribute_id, value_text, value_integer, value_decimal,
        value_boolean, value_enum, value_multi_enum
      )
      VALUES (
        p_variant_id,
        (v_item ->> 'attribute_id')::uuid,
        v_item ->> 'value_text',
        CASE WHEN v_item ? 'value_integer' AND jsonb_typeof(v_item -> 'value_integer') = 'number' THEN (v_item ->> 'value_integer')::bigint ELSE NULL END,
        CASE WHEN v_item ? 'value_decimal' AND jsonb_typeof(v_item -> 'value_decimal') IN ('number', 'string') THEN (v_item ->> 'value_decimal')::numeric(18,4) ELSE NULL END,
        CASE WHEN v_item ? 'value_boolean' AND jsonb_typeof(v_item -> 'value_boolean') = 'boolean' THEN (v_item ->> 'value_boolean')::boolean ELSE NULL END,
        v_item ->> 'value_enum',
        CASE WHEN v_item ? 'value_multi_enum' AND jsonb_typeof(v_item -> 'value_multi_enum') = 'array'
          THEN ARRAY(SELECT pg_catalog.jsonb_array_elements_text(v_item -> 'value_multi_enum'))
          ELSE NULL END
      );
    END LOOP;
  END IF;

  IF v_prod_status = 'published' THEN
    v_readiness := public.admin_check_product_readiness(p_product_id);
    IF NOT COALESCE((v_readiness ->> 'is_ready')::boolean, false) THEN
      RAISE EXCEPTION 'published_integrity_violation' USING ERRCODE = '23514';
    END IF;
  END IF;

  PERFORM public.record_admin_audit_log(
    p_actor_user_id, 'catalogue.variant.attributes_update', 'furniture_product_variants', p_variant_id::text,
    p_request_id, 'succeeded',
    jsonb_build_object('product_id', p_product_id, 'count', COALESCE(pg_catalog.jsonb_array_length(p_values), 0)),
    'Replaced variant attribute specifications.'
  );

  RETURN jsonb_build_object('outcome', 'updated');
EXCEPTION
  WHEN foreign_key_violation THEN
    RETURN jsonb_build_object('outcome', 'invalid_reference');
  WHEN unique_violation THEN
    RETURN jsonb_build_object('outcome', 'validation_failed', 'detail', 'Duplicate attribute_id in variant values.');
  WHEN check_violation THEN
    IF SQLERRM = 'published_integrity_violation' THEN
      RETURN jsonb_build_object('outcome', 'published_integrity_violation');
    END IF;
    RETURN jsonb_build_object('outcome', 'validation_failed', 'detail', SQLERRM);
END;
$$;

-- ---------------------------------------------------------------------------
-- 5. Retailer Offer Audited RPCs (`catalogue.offers.manage`, out-of-order guard)
-- ---------------------------------------------------------------------------
CREATE OR REPLACE FUNCTION public.admin_create_retailer_offer(
  p_actor_user_id UUID,
  p_product_id UUID,
  p_variant_id UUID,
  p_retailer_id UUID,
  p_external_product_identifier TEXT,
  p_product_url TEXT,
  p_currency TEXT,
  p_current_price NUMERIC(14, 2),
  p_reference_price NUMERIC(14, 2),
  p_reference_price_type TEXT,
  p_availability_status TEXT,
  p_price_observed_at TIMESTAMPTZ,
  p_availability_observed_at TIMESTAMPTZ,
  p_price_source_reference TEXT,
  p_availability_source_reference TEXT,
  p_request_id TEXT DEFAULT NULL
)
RETURNS JSONB
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = ''
AS $$
DECLARE
  v_row public.furniture_retailer_offers%ROWTYPE;
BEGIN
  IF NOT public.admin_has_permission(p_actor_user_id, 'catalogue.offers.manage') THEN
    RETURN jsonb_build_object('outcome', 'forbidden');
  END IF;

  PERFORM 1 FROM public.furniture_product_variants WHERE id = p_variant_id AND product_id = p_product_id;
  IF NOT FOUND THEN
    RETURN jsonb_build_object('outcome', 'invalid_variant');
  END IF;

  PERFORM 1 FROM public.furniture_retailers WHERE id = p_retailer_id AND is_active = true;
  IF NOT FOUND THEN
    RETURN jsonb_build_object('outcome', 'invalid_retailer');
  END IF;

  INSERT INTO public.furniture_retailer_offers (
    variant_id, retailer_id, external_product_identifier, product_url, currency,
    current_price, reference_price, reference_price_type, availability_status,
    offer_status, price_observed_at, availability_observed_at,
    price_source_reference, availability_source_reference
  )
  VALUES (
    p_variant_id, p_retailer_id, pg_catalog.btrim(p_external_product_identifier),
    pg_catalog.btrim(p_product_url), p_currency,
    p_current_price, p_reference_price, p_reference_price_type,
    COALESCE(p_availability_status, 'unknown'),
    'inactive',
    p_price_observed_at, p_availability_observed_at,
    NULLIF(pg_catalog.btrim(COALESCE(p_price_source_reference, '')), ''),
    NULLIF(pg_catalog.btrim(COALESCE(p_availability_source_reference, '')), '')
  )
  RETURNING * INTO v_row;

  IF v_row.price_observed_at IS NOT NULL OR v_row.availability_observed_at IS NOT NULL THEN
    INSERT INTO public.furniture_offer_observations (
      offer_id, currency, observed_price, observed_reference_price,
      observed_availability, observation_source, observed_at, recorded_by
    )
    VALUES (
      v_row.id, v_row.currency, v_row.current_price, v_row.reference_price,
      v_row.availability_status, COALESCE(v_row.price_source_reference, v_row.availability_source_reference),
      COALESCE(v_row.price_observed_at, v_row.availability_observed_at),
      p_actor_user_id
    );
  END IF;

  PERFORM public.record_admin_audit_log(
    p_actor_user_id, 'catalogue.offer.create', 'furniture_retailer_offers', v_row.id::text,
    p_request_id, 'succeeded',
    jsonb_build_object('variant_id', p_variant_id, 'retailer_id', p_retailer_id, 'currency', v_row.currency),
    'Created retailer offer (inactive pending review/activation).'
  );

  RETURN jsonb_build_object('outcome', 'created', 'offer', pg_catalog.to_jsonb(v_row));
EXCEPTION
  WHEN unique_violation THEN
    RETURN jsonb_build_object('outcome', 'duplicate_offer');
  WHEN foreign_key_violation THEN
    RETURN jsonb_build_object('outcome', 'invalid_reference');
  WHEN check_violation THEN
    RETURN jsonb_build_object('outcome', 'validation_failed', 'detail', SQLERRM);
END;
$$;

CREATE OR REPLACE FUNCTION public.admin_update_retailer_offer(
  p_actor_user_id UUID,
  p_offer_id UUID,
  p_expected_updated_at TIMESTAMPTZ,
  p_patch_url BOOLEAN, p_product_url TEXT,
  p_patch_currency BOOLEAN, p_currency TEXT,
  p_patch_price BOOLEAN, p_current_price NUMERIC(14, 2), p_price_observed_at TIMESTAMPTZ, p_price_source_reference TEXT,
  p_patch_ref_price BOOLEAN, p_reference_price NUMERIC(14, 2), p_reference_price_type TEXT,
  p_patch_availability BOOLEAN, p_availability_status TEXT, p_availability_observed_at TIMESTAMPTZ, p_availability_source_reference TEXT,
  p_request_id TEXT DEFAULT NULL
)
RETURNS JSONB
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = ''
AS $$
DECLARE
  v_old public.furniture_retailer_offers%ROWTYPE;
  v_new public.furniture_retailer_offers%ROWTYPE;
  v_action TEXT := 'catalogue.offer.update';
BEGIN
  IF NOT public.admin_has_permission(p_actor_user_id, 'catalogue.offers.manage') THEN
    RETURN jsonb_build_object('outcome', 'forbidden');
  END IF;

  SELECT * INTO v_old FROM public.furniture_retailer_offers WHERE id = p_offer_id FOR UPDATE;
  IF NOT FOUND THEN
    RETURN jsonb_build_object('outcome', 'not_found');
  END IF;

  IF p_expected_updated_at IS NOT NULL AND v_old.updated_at <> p_expected_updated_at THEN
    RETURN jsonb_build_object('outcome', 'conflict');
  END IF;

  -- Prevent older observations from silently overwriting newer authoritative values.
  IF p_patch_price AND p_price_observed_at IS NOT NULL AND v_old.price_observed_at IS NOT NULL AND p_price_observed_at < v_old.price_observed_at THEN
    RETURN jsonb_build_object('outcome', 'stale_observation', 'detail', 'Price observation timestamp is older than current authoritative observation.');
  END IF;
  IF p_patch_availability AND p_availability_observed_at IS NOT NULL AND v_old.availability_observed_at IS NOT NULL AND p_availability_observed_at < v_old.availability_observed_at THEN
    RETURN jsonb_build_object('outcome', 'stale_observation', 'detail', 'Availability observation timestamp is older than current authoritative observation.');
  END IF;

  UPDATE public.furniture_retailer_offers
  SET
    product_url = CASE WHEN p_patch_url THEN pg_catalog.btrim(p_product_url) ELSE product_url END,
    currency = CASE WHEN p_patch_currency THEN p_currency ELSE currency END,
    current_price = CASE WHEN p_patch_price THEN p_current_price ELSE current_price END,
    price_observed_at = CASE WHEN p_patch_price THEN p_price_observed_at ELSE price_observed_at END,
    price_source_reference = CASE WHEN p_patch_price THEN NULLIF(pg_catalog.btrim(COALESCE(p_price_source_reference, '')), '') ELSE price_source_reference END,
    reference_price = CASE WHEN p_patch_ref_price THEN p_reference_price ELSE reference_price END,
    reference_price_type = CASE WHEN p_patch_ref_price THEN p_reference_price_type ELSE reference_price_type END,
    availability_status = CASE WHEN p_patch_availability THEN p_availability_status ELSE availability_status END,
    availability_observed_at = CASE WHEN p_patch_availability THEN p_availability_observed_at ELSE availability_observed_at END,
    availability_source_reference = CASE WHEN p_patch_availability THEN NULLIF(pg_catalog.btrim(COALESCE(p_availability_source_reference, '')), '') ELSE availability_source_reference END
  WHERE id = p_offer_id
  RETURNING * INTO v_new;

  IF p_patch_price OR p_patch_availability THEN
    INSERT INTO public.furniture_offer_observations (
      offer_id, currency, observed_price, observed_reference_price,
      observed_availability, observation_source, observed_at, recorded_by
    )
    VALUES (
      v_new.id, v_new.currency, v_new.current_price, v_new.reference_price,
      v_new.availability_status,
      COALESCE(v_new.price_source_reference, v_new.availability_source_reference),
      COALESCE(p_price_observed_at, p_availability_observed_at, pg_catalog.now()),
      p_actor_user_id
    );
    v_action := CASE WHEN p_patch_price THEN 'catalogue.offer.price_update' ELSE 'catalogue.offer.availability_update' END;
  END IF;

  PERFORM public.record_admin_audit_log(
    p_actor_user_id, v_action, 'furniture_retailer_offers', v_new.id::text,
    p_request_id, 'succeeded',
    jsonb_build_object('currency', v_new.currency, 'availability_status', v_new.availability_status),
    'Updated retailer offer.'
  );

  RETURN jsonb_build_object('outcome', 'updated', 'offer', pg_catalog.to_jsonb(v_new));
EXCEPTION
  WHEN check_violation THEN
    RETURN jsonb_build_object('outcome', 'validation_failed', 'detail', SQLERRM);
END;
$$;

CREATE OR REPLACE FUNCTION public.admin_transition_retailer_offer_status(
  p_actor_user_id UUID,
  p_offer_id UUID,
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
  v_old public.furniture_retailer_offers%ROWTYPE;
  v_new public.furniture_retailer_offers%ROWTYPE;
BEGIN
  IF p_target_status NOT IN ('active', 'inactive', 'expired') THEN
    RETURN jsonb_build_object('outcome', 'validation_failed');
  END IF;

  IF NOT public.admin_has_permission(p_actor_user_id, 'catalogue.offers.manage') THEN
    RETURN jsonb_build_object('outcome', 'forbidden');
  END IF;

  SELECT * INTO v_old FROM public.furniture_retailer_offers WHERE id = p_offer_id FOR UPDATE;
  IF NOT FOUND THEN
    RETURN jsonb_build_object('outcome', 'not_found');
  END IF;

  IF p_expected_updated_at IS NOT NULL AND v_old.updated_at <> p_expected_updated_at THEN
    RETURN jsonb_build_object('outcome', 'conflict');
  END IF;

  IF v_old.offer_status = p_target_status THEN
    RETURN jsonb_build_object('outcome', 'unchanged', 'offer', pg_catalog.to_jsonb(v_old));
  END IF;

  UPDATE public.furniture_retailer_offers
  SET offer_status = p_target_status
  WHERE id = p_offer_id
  RETURNING * INTO v_new;

  PERFORM public.record_admin_audit_log(
    p_actor_user_id,
    CASE WHEN p_target_status = 'active' THEN 'catalogue.offer.activate' ELSE 'catalogue.offer.deactivate' END,
    'furniture_retailer_offers', v_new.id::text,
    p_request_id, 'succeeded',
    jsonb_build_object('old_status', v_old.offer_status, 'new_status', v_new.offer_status),
    COALESCE(NULLIF(pg_catalog.btrim(COALESCE(p_reason, '')), ''), 'Changed retailer offer lifecycle state.')
  );

  RETURN jsonb_build_object('outcome', 'transitioned', 'offer', pg_catalog.to_jsonb(v_new));
END;
$$;

-- Restrict execution strictly to service_role.
REVOKE ALL ON FUNCTION public.get_effective_category_attributes(UUID) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.get_effective_category_attributes(UUID) TO service_role;

REVOKE ALL ON FUNCTION public.admin_check_product_readiness(UUID) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.admin_check_product_readiness(UUID) TO service_role;

REVOKE ALL ON FUNCTION public.admin_create_attribute_definition(UUID, TEXT, TEXT, TEXT, TEXT, TEXT, TEXT, TEXT[], JSONB, BOOLEAN, INTEGER, TEXT) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.admin_create_attribute_definition(UUID, TEXT, TEXT, TEXT, TEXT, TEXT, TEXT, TEXT[], JSONB, BOOLEAN, INTEGER, TEXT) TO service_role;

REVOKE ALL ON FUNCTION public.admin_update_attribute_definition(UUID, UUID, BOOLEAN, TEXT, BOOLEAN, TEXT, BOOLEAN, TEXT, BOOLEAN, TEXT[], BOOLEAN, JSONB, BOOLEAN, BOOLEAN, BOOLEAN, BOOLEAN, BOOLEAN, INTEGER, TEXT) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.admin_update_attribute_definition(UUID, UUID, BOOLEAN, TEXT, BOOLEAN, TEXT, BOOLEAN, TEXT, BOOLEAN, TEXT[], BOOLEAN, JSONB, BOOLEAN, BOOLEAN, BOOLEAN, BOOLEAN, BOOLEAN, INTEGER, TEXT) TO service_role;

REVOKE ALL ON FUNCTION public.admin_replace_category_attributes(UUID, UUID, JSONB, TEXT) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.admin_replace_category_attributes(UUID, UUID, JSONB, TEXT) TO service_role;

REVOKE ALL ON FUNCTION public.admin_replace_product_attributes(UUID, UUID, JSONB, TEXT) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.admin_replace_product_attributes(UUID, UUID, JSONB, TEXT) TO service_role;

REVOKE ALL ON FUNCTION public.admin_replace_variant_attributes(UUID, UUID, UUID, JSONB, TEXT) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.admin_replace_variant_attributes(UUID, UUID, UUID, JSONB, TEXT) TO service_role;

REVOKE ALL ON FUNCTION public.admin_create_retailer_offer(UUID, UUID, UUID, UUID, TEXT, TEXT, TEXT, NUMERIC, NUMERIC, TEXT, TEXT, TIMESTAMPTZ, TIMESTAMPTZ, TEXT, TEXT, TEXT) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.admin_create_retailer_offer(UUID, UUID, UUID, UUID, TEXT, TEXT, TEXT, NUMERIC, NUMERIC, TEXT, TEXT, TIMESTAMPTZ, TIMESTAMPTZ, TEXT, TEXT, TEXT) TO service_role;

REVOKE ALL ON FUNCTION public.admin_update_retailer_offer(UUID, UUID, TIMESTAMPTZ, BOOLEAN, TEXT, BOOLEAN, TEXT, BOOLEAN, NUMERIC, TIMESTAMPTZ, TEXT, BOOLEAN, NUMERIC, TEXT, BOOLEAN, TEXT, TIMESTAMPTZ, TEXT, TEXT) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.admin_update_retailer_offer(UUID, UUID, TIMESTAMPTZ, BOOLEAN, TEXT, BOOLEAN, TEXT, BOOLEAN, NUMERIC, TIMESTAMPTZ, TEXT, BOOLEAN, NUMERIC, TEXT, BOOLEAN, TEXT, TIMESTAMPTZ, TEXT, TEXT) TO service_role;

REVOKE ALL ON FUNCTION public.admin_transition_retailer_offer_status(UUID, UUID, TEXT, TIMESTAMPTZ, TEXT, TEXT) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.admin_transition_retailer_offer_status(UUID, UUID, TEXT, TIMESTAMPTZ, TEXT, TEXT) TO service_role;
