-- Ruumivo Furniture Category & Subcategory Management Migration (PART 13.4)
-- Forward-only, non-destructive migration designed for PostgreSQL 15+ / Supabase.
--
-- Scope:
--   1. Tighten `enforce_furniture_category_no_cycle()` to enforce max hierarchy depth = 3
--      (root = 1, child = 2, grandchild = 3) AND validate the full moved subtree height
--      under transaction-scoped advisory lock `public.furniture_categories.hierarchy`.
--   2. Add `public.is_furniture_category_effectively_active(UUID)` so inactive ancestors
--      hide descendants and linked products in public RLS reads without overwriting stored
--      descendant `is_active` flags.
--   3. Replace direct-category-only `is_active = true` RLS predicates on public catalogue
--      SELECT policies with effective ancestor visibility.
--   4. Add transactional, RBAC-enforced, audited `service_role`-only RPCs:
--        - `admin_create_furniture_category`
--        - `admin_update_furniture_category` (optimistic concurrency via `p_expected_updated_at`)
--        - `admin_reorder_furniture_categories` (atomic exact sibling validation)
--        - `admin_set_furniture_category_active` (archive/restore preserving descendant states)
--
-- Boundaries:
--   - Does NOT create competing category/subcategory tables.
--   - Does NOT enable permanent deletion (no `catalogue.categories.delete` permission yet).
--   - Does NOT insert proposed taxonomy seeds into production.
--   - Does NOT create public Storage buckets or grant direct write access to anon/authenticated.

-- ---------------------------------------------------------------------------
-- 1. Enforce max depth = 3 (including full moved subtree) & concurrent cycle prevention
-- ---------------------------------------------------------------------------
CREATE OR REPLACE FUNCTION public.enforce_furniture_category_no_cycle()
RETURNS TRIGGER
LANGUAGE plpgsql
SET search_path = ''
AS $$
DECLARE
  v_found_cycle BOOLEAN := false;
  v_ancestor_depth INTEGER := 0;
  v_descendant_height INTEGER := 0;
BEGIN
  -- Serialize hierarchy changes globally to prevent MVCC write-skew cycles and depth races.
  PERFORM pg_catalog.pg_advisory_xact_lock(
    pg_catalog.hashtext('public.furniture_categories.hierarchy')
  );

  IF NEW.parent_id IS NOT NULL THEN
    IF NEW.parent_id = NEW.id THEN
      RAISE EXCEPTION 'Category cannot reference itself as parent.'
        USING ERRCODE = '23514';
    END IF;

    WITH RECURSIVE ancestors (cat_id, parent_id, depth) AS (
      SELECT c.id, c.parent_id, 1
      FROM public.furniture_categories AS c
      WHERE c.id = NEW.parent_id
      UNION ALL
      SELECT c.id, c.parent_id, a.depth + 1
      FROM public.furniture_categories AS c
      INNER JOIN ancestors AS a ON c.id = a.parent_id
      WHERE a.depth < 6
    )
    SELECT
      COALESCE(bool_or(ancestors.cat_id = NEW.id), false),
      COALESCE(max(ancestors.depth), 0)
    INTO v_found_cycle, v_ancestor_depth
    FROM ancestors;

    IF v_ancestor_depth = 0 THEN
      RAISE EXCEPTION 'Parent category % does not exist.', NEW.parent_id
        USING ERRCODE = '23503';
    END IF;

    IF v_found_cycle THEN
      RAISE EXCEPTION 'Category hierarchy cycle detected for category %.', NEW.id
        USING ERRCODE = '23514';
    END IF;
  END IF;

  -- Measure longest path below NEW.id on UPDATE so moving a parent subtree cannot exceed depth 3.
  IF TG_OP = 'UPDATE' THEN
    WITH RECURSIVE descendants (cat_id, depth) AS (
      SELECT c.id, 1
      FROM public.furniture_categories AS c
      WHERE c.parent_id = NEW.id
      UNION ALL
      SELECT c.id, d.depth + 1
      FROM public.furniture_categories AS c
      INNER JOIN descendants AS d ON c.parent_id = d.cat_id
      WHERE d.depth < 6
    )
    SELECT COALESCE(max(depth), 0) INTO v_descendant_height FROM descendants;
  END IF;

  IF (v_ancestor_depth + 1 + v_descendant_height) > 3 THEN
    RAISE EXCEPTION 'Category hierarchy exceeds maximum supported depth (3).'
      USING ERRCODE = '23514';
  END IF;

  RETURN NEW;
END;
$$;

-- ---------------------------------------------------------------------------
-- 2. Effective Ancestor Visibility Helper (max 4 hops; pure SQL read)
-- ---------------------------------------------------------------------------
CREATE OR REPLACE FUNCTION public.is_furniture_category_effectively_active(
  p_category_id UUID
)
RETURNS BOOLEAN
LANGUAGE sql
STABLE
SECURITY DEFINER
SET search_path = ''
AS $$
  WITH RECURSIVE chain (id, parent_id, is_active, depth) AS (
    SELECT c.id, c.parent_id, c.is_active, 1
    FROM public.furniture_categories AS c
    WHERE c.id = p_category_id
    UNION ALL
    SELECT p.id, p.parent_id, p.is_active, ch.depth + 1
    FROM public.furniture_categories AS p
    INNER JOIN chain AS ch ON p.id = ch.parent_id
    WHERE ch.depth < 5
  )
  SELECT COALESCE(
    (SELECT count(*) > 0 AND bool_and(is_active) FROM chain),
    false
  );
$$;

REVOKE ALL ON FUNCTION public.is_furniture_category_effectively_active(UUID) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION public.is_furniture_category_effectively_active(UUID)
  TO anon, authenticated, service_role;

-- ---------------------------------------------------------------------------
-- 3. Tighten Public Catalogue RLS Policies for Effective Category Visibility
-- ---------------------------------------------------------------------------
DROP POLICY IF EXISTS furniture_categories_select_active ON public.furniture_categories;
CREATE POLICY furniture_categories_select_active
  ON public.furniture_categories FOR SELECT TO anon, authenticated
  USING (public.is_furniture_category_effectively_active(id));

DROP POLICY IF EXISTS furniture_products_select_published ON public.furniture_products;
CREATE POLICY furniture_products_select_published
  ON public.furniture_products FOR SELECT TO anon, authenticated
  USING (
    publication_status = 'published'
    AND public.is_furniture_category_effectively_active(category_id)
  );

DROP POLICY IF EXISTS furniture_variants_select_active_published ON public.furniture_product_variants;
CREATE POLICY furniture_variants_select_active_published
  ON public.furniture_product_variants FOR SELECT TO anon, authenticated
  USING (
    is_active = true
    AND EXISTS (
      SELECT 1 FROM public.furniture_products AS p
      WHERE p.id = furniture_product_variants.product_id
        AND p.publication_status = 'published'
        AND public.is_furniture_category_effectively_active(p.category_id)
    )
  );

DROP POLICY IF EXISTS furniture_images_select_public_eligible ON public.furniture_product_images;
CREATE POLICY furniture_images_select_public_eligible
  ON public.furniture_product_images FOR SELECT TO anon, authenticated
  USING (
    is_public_eligible = true
    AND EXISTS (
      SELECT 1 FROM public.furniture_products AS p
      WHERE p.id = furniture_product_images.product_id
        AND p.publication_status = 'published'
        AND public.is_furniture_category_effectively_active(p.category_id)
    )
    AND (
      furniture_product_images.variant_id IS NULL
      OR EXISTS (
        SELECT 1 FROM public.furniture_product_variants AS v
        WHERE v.id = furniture_product_images.variant_id
          AND v.product_id = furniture_product_images.product_id
          AND v.is_active = true
      )
    )
  );

DROP POLICY IF EXISTS furniture_category_attrs_select_active ON public.furniture_category_attributes;
CREATE POLICY furniture_category_attrs_select_active
  ON public.furniture_category_attributes FOR SELECT TO anon, authenticated
  USING (
    public.is_furniture_category_effectively_active(category_id)
    AND EXISTS (
      SELECT 1 FROM public.furniture_attribute_definitions AS d
      WHERE d.id = furniture_category_attributes.attribute_id
        AND d.is_active = true
    )
  );

DROP POLICY IF EXISTS furniture_prod_attr_vals_select_published ON public.furniture_product_attribute_values;
CREATE POLICY furniture_prod_attr_vals_select_published
  ON public.furniture_product_attribute_values FOR SELECT TO anon, authenticated
  USING (
    EXISTS (
      SELECT 1 FROM public.furniture_products AS p
      WHERE p.id = furniture_product_attribute_values.product_id
        AND p.publication_status = 'published'
        AND public.is_furniture_category_effectively_active(p.category_id)
    )
    AND EXISTS (
      SELECT 1 FROM public.furniture_attribute_definitions AS d
      WHERE d.id = furniture_product_attribute_values.attribute_id
        AND d.is_active = true
    )
  );

DROP POLICY IF EXISTS furniture_var_attr_vals_select_published ON public.furniture_variant_attribute_values;
CREATE POLICY furniture_var_attr_vals_select_published
  ON public.furniture_variant_attribute_values FOR SELECT TO anon, authenticated
  USING (
    EXISTS (
      SELECT 1
      FROM public.furniture_product_variants AS v
      INNER JOIN public.furniture_products AS p ON p.id = v.product_id
      WHERE v.id = furniture_variant_attribute_values.variant_id
        AND v.is_active = true
        AND p.publication_status = 'published'
        AND public.is_furniture_category_effectively_active(p.category_id)
    )
    AND EXISTS (
      SELECT 1 FROM public.furniture_attribute_definitions AS d
      WHERE d.id = furniture_variant_attribute_values.attribute_id
        AND d.is_active = true
    )
  );

DROP POLICY IF EXISTS furniture_product_styles_select_published ON public.furniture_product_styles;
CREATE POLICY furniture_product_styles_select_published
  ON public.furniture_product_styles FOR SELECT TO anon, authenticated
  USING (
    EXISTS (
      SELECT 1 FROM public.furniture_products AS p
      WHERE p.id = furniture_product_styles.product_id
        AND p.publication_status = 'published'
        AND public.is_furniture_category_effectively_active(p.category_id)
    )
    AND EXISTS (
      SELECT 1 FROM public.interior_styles AS s
      WHERE s.id = furniture_product_styles.style_id
        AND s.is_active = true
    )
  );

DROP POLICY IF EXISTS furniture_product_room_types_select_published ON public.furniture_product_room_types;
CREATE POLICY furniture_product_room_types_select_published
  ON public.furniture_product_room_types FOR SELECT TO anon, authenticated
  USING (
    EXISTS (
      SELECT 1 FROM public.furniture_products AS p
      WHERE p.id = furniture_product_room_types.product_id
        AND p.publication_status = 'published'
        AND public.is_furniture_category_effectively_active(p.category_id)
    )
  );

DROP POLICY IF EXISTS furniture_offers_select_active_published ON public.furniture_retailer_offers;
CREATE POLICY furniture_offers_select_active_published
  ON public.furniture_retailer_offers FOR SELECT TO anon, authenticated
  USING (
    offer_status = 'active'
    AND EXISTS (
      SELECT 1 FROM public.furniture_retailers AS r
      WHERE r.id = furniture_retailer_offers.retailer_id
        AND r.is_active = true
    )
    AND EXISTS (
      SELECT 1
      FROM public.furniture_product_variants AS v
      INNER JOIN public.furniture_products AS p ON p.id = v.product_id
      WHERE v.id = furniture_retailer_offers.variant_id
        AND v.is_active = true
        AND p.publication_status = 'published'
        AND public.is_furniture_category_effectively_active(p.category_id)
    )
  );

-- ---------------------------------------------------------------------------
-- 4. Atomic, RBAC-Checked, Audited Category Mutation RPCs (service_role only)
-- ---------------------------------------------------------------------------
CREATE OR REPLACE FUNCTION public.admin_create_furniture_category(
  p_actor_user_id UUID,
  p_name TEXT,
  p_slug TEXT,
  p_description TEXT,
  p_parent_id UUID,
  p_sort_order INTEGER,
  p_is_active BOOLEAN,
  p_request_id TEXT DEFAULT NULL
)
RETURNS JSONB
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = ''
AS $$
DECLARE
  v_row public.furniture_categories%ROWTYPE;
BEGIN
  IF NOT public.admin_has_permission(p_actor_user_id, 'catalogue.categories.create') THEN
    RETURN jsonb_build_object('outcome', 'forbidden');
  END IF;

  INSERT INTO public.furniture_categories (
    parent_id, name, slug, description, sort_order, is_active
  )
  VALUES (
    p_parent_id, pg_catalog.btrim(p_name), pg_catalog.btrim(p_slug),
    NULLIF(pg_catalog.btrim(COALESCE(p_description, '')), ''),
    COALESCE(p_sort_order, 0),
    COALESCE(p_is_active, true)
  )
  RETURNING * INTO v_row;

  PERFORM public.record_admin_audit_log(
    p_actor_user_id, 'catalogue.category.create', 'furniture_categories', v_row.id::text,
    p_request_id, 'succeeded',
    jsonb_build_object('slug', v_row.slug, 'parent_id', v_row.parent_id, 'is_active', v_row.is_active),
    'Created furniture category.'
  );

  RETURN jsonb_build_object('outcome', 'created', 'category', pg_catalog.to_jsonb(v_row));
EXCEPTION
  WHEN unique_violation THEN
    RETURN jsonb_build_object('outcome', 'duplicate_slug');
  WHEN foreign_key_violation THEN
    RETURN jsonb_build_object('outcome', 'invalid_parent');
  WHEN check_violation THEN
    RETURN jsonb_build_object('outcome', 'validation_failed', 'detail', SQLERRM);
END;
$$;

CREATE OR REPLACE FUNCTION public.admin_update_furniture_category(
  p_actor_user_id UUID,
  p_category_id UUID,
  p_expected_updated_at TIMESTAMPTZ,
  p_patch_name BOOLEAN,
  p_name TEXT,
  p_patch_slug BOOLEAN,
  p_slug TEXT,
  p_patch_description BOOLEAN,
  p_description TEXT,
  p_patch_parent_id BOOLEAN,
  p_parent_id UUID,
  p_patch_sort_order BOOLEAN,
  p_sort_order INTEGER,
  p_patch_is_active BOOLEAN,
  p_is_active BOOLEAN,
  p_request_id TEXT DEFAULT NULL
)
RETURNS JSONB
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = ''
AS $$
DECLARE
  v_old public.furniture_categories%ROWTYPE;
  v_new public.furniture_categories%ROWTYPE;
  v_action TEXT := 'catalogue.category.update';
BEGIN
  IF NOT public.admin_has_permission(p_actor_user_id, 'catalogue.categories.update') THEN
    RETURN jsonb_build_object('outcome', 'forbidden');
  END IF;

  IF p_patch_is_active AND p_is_active = false
     AND NOT public.admin_has_permission(p_actor_user_id, 'catalogue.categories.archive') THEN
    RETURN jsonb_build_object('outcome', 'forbidden');
  END IF;

  PERFORM pg_catalog.pg_advisory_xact_lock(
    pg_catalog.hashtext('public.furniture_categories.hierarchy')
  );

  SELECT * INTO v_old FROM public.furniture_categories WHERE id = p_category_id FOR UPDATE;
  IF NOT FOUND THEN
    RETURN jsonb_build_object('outcome', 'not_found');
  END IF;

  IF p_expected_updated_at IS NOT NULL AND v_old.updated_at <> p_expected_updated_at THEN
    RETURN jsonb_build_object('outcome', 'conflict', 'current_updated_at', v_old.updated_at);
  END IF;

  UPDATE public.furniture_categories
  SET
    name = CASE WHEN p_patch_name THEN pg_catalog.btrim(p_name) ELSE name END,
    slug = CASE WHEN p_patch_slug THEN pg_catalog.btrim(p_slug) ELSE slug END,
    description = CASE
      WHEN p_patch_description THEN NULLIF(pg_catalog.btrim(COALESCE(p_description, '')), '')
      ELSE description
    END,
    parent_id = CASE WHEN p_patch_parent_id THEN p_parent_id ELSE parent_id END,
    sort_order = CASE WHEN p_patch_sort_order THEN p_sort_order ELSE sort_order END,
    is_active = CASE WHEN p_patch_is_active THEN p_is_active ELSE is_active END
  WHERE id = p_category_id
  RETURNING * INTO v_new;

  IF v_new.slug <> v_old.slug THEN
    v_action := 'catalogue.category.slug_change';
  ELSIF v_new.parent_id IS DISTINCT FROM v_old.parent_id THEN
    v_action := 'catalogue.category.move';
  END IF;

  PERFORM public.record_admin_audit_log(
    p_actor_user_id, v_action, 'furniture_categories', v_new.id::text,
    p_request_id, 'succeeded',
    jsonb_build_object(
      'old_slug', v_old.slug,
      'new_slug', v_new.slug,
      'old_parent_id', v_old.parent_id,
      'new_parent_id', v_new.parent_id,
      'old_is_active', v_old.is_active,
      'new_is_active', v_new.is_active
    ),
    'Updated furniture category.'
  );

  RETURN jsonb_build_object('outcome', 'updated', 'category', pg_catalog.to_jsonb(v_new));
EXCEPTION
  WHEN unique_violation THEN
    RETURN jsonb_build_object('outcome', 'duplicate_slug');
  WHEN foreign_key_violation THEN
    RETURN jsonb_build_object('outcome', 'invalid_parent');
  WHEN check_violation THEN
    RETURN jsonb_build_object('outcome', 'validation_failed', 'detail', SQLERRM);
END;
$$;

CREATE OR REPLACE FUNCTION public.admin_reorder_furniture_categories(
  p_actor_user_id UUID,
  p_parent_id UUID,
  p_ordered_ids UUID[],
  p_request_id TEXT DEFAULT NULL
)
RETURNS JSONB
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = ''
AS $$
DECLARE
  v_sibling_count INTEGER;
  v_distinct_count INTEGER;
  v_matched_count INTEGER;
  v_idx INTEGER := 0;
  v_cid UUID;
BEGIN
  IF NOT public.admin_has_permission(p_actor_user_id, 'catalogue.categories.update') THEN
    RETURN jsonb_build_object('outcome', 'forbidden');
  END IF;

  IF p_ordered_ids IS NULL OR pg_catalog.cardinality(p_ordered_ids) = 0 THEN
    RETURN jsonb_build_object('outcome', 'invalid_reorder_set');
  END IF;

  PERFORM pg_catalog.pg_advisory_xact_lock(
    pg_catalog.hashtext('public.furniture_categories.hierarchy')
  );

  SELECT COUNT(*) INTO v_sibling_count
  FROM public.furniture_categories
  WHERE parent_id IS NOT DISTINCT FROM p_parent_id;

  SELECT COUNT(DISTINCT x) INTO v_distinct_count FROM unnest(p_ordered_ids) AS x;
  IF v_distinct_count <> pg_catalog.cardinality(p_ordered_ids) OR v_distinct_count <> v_sibling_count THEN
    RETURN jsonb_build_object('outcome', 'invalid_reorder_set');
  END IF;

  SELECT COUNT(*) INTO v_matched_count
  FROM public.furniture_categories
  WHERE id = ANY (p_ordered_ids)
    AND parent_id IS NOT DISTINCT FROM p_parent_id;
  IF v_matched_count <> v_sibling_count THEN
    RETURN jsonb_build_object('outcome', 'invalid_reorder_set');
  END IF;

  FOREACH v_cid IN ARRAY p_ordered_ids LOOP
    UPDATE public.furniture_categories SET sort_order = v_idx * 10 WHERE id = v_cid;
    v_idx := v_idx + 1;
  END LOOP;

  PERFORM public.record_admin_audit_log(
    p_actor_user_id, 'catalogue.category.reorder', 'furniture_categories',
    COALESCE(p_parent_id::text, 'root'), p_request_id, 'succeeded',
    jsonb_build_object('parent_id', p_parent_id, 'count', v_distinct_count),
    'Reordered sibling furniture categories atomically.'
  );

  RETURN jsonb_build_object('outcome', 'reordered', 'count', v_distinct_count);
END;
$$;

CREATE OR REPLACE FUNCTION public.admin_set_furniture_category_active(
  p_actor_user_id UUID,
  p_category_id UUID,
  p_is_active BOOLEAN,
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
  v_old public.furniture_categories%ROWTYPE;
  v_new public.furniture_categories%ROWTYPE;
  v_req_perm TEXT := CASE WHEN p_is_active THEN 'catalogue.categories.update' ELSE 'catalogue.categories.archive' END;
  v_action TEXT := CASE WHEN p_is_active THEN 'catalogue.category.restore' ELSE 'catalogue.category.archive' END;
  v_descendants INTEGER := 0;
  v_products INTEGER := 0;
BEGIN
  IF NOT public.admin_has_permission(p_actor_user_id, v_req_perm) THEN
    RETURN jsonb_build_object('outcome', 'forbidden');
  END IF;

  PERFORM pg_catalog.pg_advisory_xact_lock(
    pg_catalog.hashtext('public.furniture_categories.hierarchy')
  );

  SELECT * INTO v_old FROM public.furniture_categories WHERE id = p_category_id FOR UPDATE;
  IF NOT FOUND THEN
    RETURN jsonb_build_object('outcome', 'not_found');
  END IF;

  IF p_expected_updated_at IS NOT NULL AND v_old.updated_at <> p_expected_updated_at THEN
    RETURN jsonb_build_object('outcome', 'conflict', 'current_updated_at', v_old.updated_at);
  END IF;

  WITH RECURSIVE sub (id) AS (
    SELECT p_category_id
    UNION ALL
    SELECT c.id FROM public.furniture_categories AS c INNER JOIN sub AS s ON c.parent_id = s.id
  )
  SELECT
    (SELECT GREATEST(COUNT(*) - 1, 0) FROM sub),
    (SELECT COUNT(*) FROM public.furniture_products AS p WHERE p.category_id IN (SELECT id FROM sub))
  INTO v_descendants, v_products;

  -- Does NOT overwrite descendants' stored `is_active` flags.
  UPDATE public.furniture_categories
  SET is_active = p_is_active
  WHERE id = p_category_id
  RETURNING * INTO v_new;

  PERFORM public.record_admin_audit_log(
    p_actor_user_id, v_action, 'furniture_categories', v_new.id::text,
    p_request_id, 'succeeded',
    jsonb_build_object(
      'old_is_active', v_old.is_active,
      'new_is_active', v_new.is_active,
      'affected_descendants', v_descendants,
      'affected_products', v_products
    ),
    COALESCE(NULLIF(pg_catalog.btrim(COALESCE(p_reason, '')), ''), 'Changed furniture category lifecycle status.')
  );

  RETURN jsonb_build_object(
    'outcome', 'updated',
    'category', pg_catalog.to_jsonb(v_new),
    'affected_descendants', v_descendants,
    'affected_products', v_products
  );
END;
$$;

REVOKE ALL ON FUNCTION public.admin_create_furniture_category(UUID, TEXT, TEXT, TEXT, UUID, INTEGER, BOOLEAN, TEXT) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.admin_create_furniture_category(UUID, TEXT, TEXT, TEXT, UUID, INTEGER, BOOLEAN, TEXT) TO service_role;

REVOKE ALL ON FUNCTION public.admin_update_furniture_category(UUID, UUID, TIMESTAMPTZ, BOOLEAN, TEXT, BOOLEAN, TEXT, BOOLEAN, TEXT, BOOLEAN, UUID, BOOLEAN, INTEGER, BOOLEAN, BOOLEAN, TEXT) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.admin_update_furniture_category(UUID, UUID, TIMESTAMPTZ, BOOLEAN, TEXT, BOOLEAN, TEXT, BOOLEAN, TEXT, BOOLEAN, UUID, BOOLEAN, INTEGER, BOOLEAN, BOOLEAN, TEXT) TO service_role;

REVOKE ALL ON FUNCTION public.admin_reorder_furniture_categories(UUID, UUID, UUID[], TEXT) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.admin_reorder_furniture_categories(UUID, UUID, UUID[], TEXT) TO service_role;

REVOKE ALL ON FUNCTION public.admin_set_furniture_category_active(UUID, UUID, BOOLEAN, TIMESTAMPTZ, TEXT, TEXT) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.admin_set_furniture_category_active(UUID, UUID, BOOLEAN, TIMESTAMPTZ, TEXT, TEXT) TO service_role;
