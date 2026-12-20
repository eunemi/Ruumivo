-- Ruumivo Product Images & Catalogue Media Management Migration (PART 13.6)
-- Forward-only, non-destructive migration designed for PostgreSQL 15+ / Supabase.
--
-- Scope:
--   1. Dedicated private Storage bucket `catalogue-media` (public = false,
--      15 MB cap, WebP-only normalized derivatives, zero anon/authenticated
--      direct storage.objects policies — strictly mediated by FastAPI).
--   2. Extend `public.furniture_product_images` (preserving existing table as
--      sole authoritative product/variant media record and keeping internal
--      metadata excluded from public SELECT grants / views).
--   3. Extend `public.furniture_categories` with category image metadata
--      (reusing `image_path`; zero competing category image table).
--   4. Create `public.catalogue_media_orphan_objects` (service_role-only durable
--      reconciliation queue for failed Storage cleanup / DB rollback orphans).
--   5. Update `furniture_images_select_public_eligible` and
--      `admin_check_product_readiness` to require `media_status = 'ready'`.
--   6. Server-side `service_role`-only audited RPCs enforcing RBAC,
--      PRODUCT_EDITOR draft-only isolation, gallery caps (12 product / 6 variant),
--      scope-local primary uniqueness, published integrity, and fail-closed
--      rights-approval denial until `catalogue.media.approve_rights` exists.
--
-- Boundaries:
--   - Does NOT modify `avatars`, `room-originals`, or `generated-designs`.
--   - Does NOT create public Storage buckets.
--   - Does NOT enable rights approval (no `catalogue.media.approve_rights` perm).

-- ---------------------------------------------------------------------------
-- 1. Private Storage Bucket (`catalogue-media`) — Zero Direct Client Access
-- ---------------------------------------------------------------------------
INSERT INTO storage.buckets (id, name, public, file_size_limit, allowed_mime_types)
VALUES (
  'catalogue-media',
  'catalogue-media',
  false,
  15728640,
  ARRAY['image/webp']::text[]
)
ON CONFLICT (id) DO UPDATE SET
  public = false,
  file_size_limit = EXCLUDED.file_size_limit,
  allowed_mime_types = EXCLUDED.allowed_mime_types;

-- Explicitly ensure no direct anon/authenticated policies grant bucket bypass.
-- FastAPI verifies authorization/eligibility and mints short-lived signed URLs.

-- ---------------------------------------------------------------------------
-- 2. Extend `public.furniture_product_images`
-- ---------------------------------------------------------------------------
ALTER TABLE public.furniture_product_images
  ADD COLUMN IF NOT EXISTS revision_id UUID NULL,
  ADD COLUMN IF NOT EXISTS thumbnail_path TEXT NULL,
  ADD COLUMN IF NOT EXISTS card_path TEXT NULL,
  ADD COLUMN IF NOT EXISTS detail_path TEXT NULL,
  ADD COLUMN IF NOT EXISTS size_bytes INTEGER NULL,
  ADD COLUMN IF NOT EXISTS content_sha256 TEXT NULL,
  ADD COLUMN IF NOT EXISTS media_status TEXT NOT NULL DEFAULT 'ready',
  ADD COLUMN IF NOT EXISTS source_attribution TEXT NULL,
  ADD COLUMN IF NOT EXISTS license_reference TEXT NULL,
  ADD COLUMN IF NOT EXISTS usage_restrictions TEXT NULL,
  ADD COLUMN IF NOT EXISTS rights_verified_at TIMESTAMPTZ NULL,
  ADD COLUMN IF NOT EXISTS uploaded_by UUID NULL REFERENCES auth.users(id) ON DELETE SET NULL;

ALTER TABLE public.furniture_product_images
  DROP CONSTRAINT IF EXISTS furniture_images_thumbnail_path_valid,
  ADD CONSTRAINT furniture_images_thumbnail_path_valid CHECK (
    thumbnail_path IS NULL OR public.is_safe_relative_asset_path(thumbnail_path)
  ),
  DROP CONSTRAINT IF EXISTS furniture_images_card_path_valid,
  ADD CONSTRAINT furniture_images_card_path_valid CHECK (
    card_path IS NULL OR public.is_safe_relative_asset_path(card_path)
  ),
  DROP CONSTRAINT IF EXISTS furniture_images_detail_path_valid,
  ADD CONSTRAINT furniture_images_detail_path_valid CHECK (
    detail_path IS NULL OR public.is_safe_relative_asset_path(detail_path)
  ),
  DROP CONSTRAINT IF EXISTS furniture_images_size_bytes_valid,
  ADD CONSTRAINT furniture_images_size_bytes_valid CHECK (
    size_bytes IS NULL OR size_bytes BETWEEN 1 AND 15728640
  ),
  DROP CONSTRAINT IF EXISTS furniture_images_sha256_valid,
  ADD CONSTRAINT furniture_images_sha256_valid CHECK (
    content_sha256 IS NULL OR content_sha256 ~ '^[0-9a-f]{64}$'
  ),
  DROP CONSTRAINT IF EXISTS furniture_images_media_status_valid,
  ADD CONSTRAINT furniture_images_media_status_valid CHECK (
    media_status IN ('ready', 'unavailable', 'deleted')
  ),
  DROP CONSTRAINT IF EXISTS furniture_images_source_attribution_len,
  ADD CONSTRAINT furniture_images_source_attribution_len CHECK (
    source_attribution IS NULL OR pg_catalog.char_length(source_attribution) <= 280
  ),
  DROP CONSTRAINT IF EXISTS furniture_images_license_ref_len,
  ADD CONSTRAINT furniture_images_license_ref_len CHECK (
    license_reference IS NULL OR pg_catalog.char_length(license_reference) <= 280
  ),
  DROP CONSTRAINT IF EXISTS furniture_images_usage_restrictions_len,
  ADD CONSTRAINT furniture_images_usage_restrictions_len CHECK (
    usage_restrictions IS NULL OR pg_catalog.char_length(usage_restrictions) <= 512
  );

-- ---------------------------------------------------------------------------
-- 3. Extend `public.furniture_categories` (Single Authoritative Category Media)
-- ---------------------------------------------------------------------------
ALTER TABLE public.furniture_categories
  ADD COLUMN IF NOT EXISTS image_media_id UUID NULL,
  ADD COLUMN IF NOT EXISTS image_revision_id UUID NULL,
  ADD COLUMN IF NOT EXISTS image_thumbnail_path TEXT NULL,
  ADD COLUMN IF NOT EXISTS image_card_path TEXT NULL,
  ADD COLUMN IF NOT EXISTS image_detail_path TEXT NULL,
  ADD COLUMN IF NOT EXISTS image_alt_text TEXT NULL,
  ADD COLUMN IF NOT EXISTS image_width INTEGER NULL,
  ADD COLUMN IF NOT EXISTS image_height INTEGER NULL,
  ADD COLUMN IF NOT EXISTS image_size_bytes INTEGER NULL,
  ADD COLUMN IF NOT EXISTS image_content_type TEXT NULL,
  ADD COLUMN IF NOT EXISTS image_sha256 TEXT NULL,
  ADD COLUMN IF NOT EXISTS image_rights_status TEXT NOT NULL DEFAULT 'pending_verification',
  ADD COLUMN IF NOT EXISTS image_source_reference TEXT NULL,
  ADD COLUMN IF NOT EXISTS image_source_attribution TEXT NULL,
  ADD COLUMN IF NOT EXISTS image_license_reference TEXT NULL,
  ADD COLUMN IF NOT EXISTS image_usage_restrictions TEXT NULL,
  ADD COLUMN IF NOT EXISTS image_is_public_eligible BOOLEAN NOT NULL DEFAULT false,
  ADD COLUMN IF NOT EXISTS image_media_status TEXT NOT NULL DEFAULT 'unavailable',
  ADD COLUMN IF NOT EXISTS image_uploaded_by UUID NULL REFERENCES auth.users(id) ON DELETE SET NULL;

ALTER TABLE public.furniture_categories
  DROP CONSTRAINT IF EXISTS furniture_categories_image_alt_valid,
  ADD CONSTRAINT furniture_categories_image_alt_valid CHECK (
    image_alt_text IS NULL
    OR (pg_catalog.char_length(pg_catalog.btrim(image_alt_text)) BETWEEN 2 AND 280 AND image_alt_text !~ '[[:cntrl:]]')
  ),
  DROP CONSTRAINT IF EXISTS furniture_categories_image_rights_valid,
  ADD CONSTRAINT furniture_categories_image_rights_valid CHECK (
    image_rights_status IN ('pending_verification', 'licensed', 'manufacturer_authorized', 'owned', 'restricted', 'rejected')
  ),
  DROP CONSTRAINT IF EXISTS furniture_categories_image_public_requires_rights,
  ADD CONSTRAINT furniture_categories_image_public_requires_rights CHECK (
    NOT image_is_public_eligible
    OR image_rights_status IN ('licensed', 'manufacturer_authorized', 'owned')
  ),
  DROP CONSTRAINT IF EXISTS furniture_categories_image_media_status_valid,
  ADD CONSTRAINT furniture_categories_image_media_status_valid CHECK (
    image_media_status IN ('ready', 'unavailable')
  ),
  DROP CONSTRAINT IF EXISTS furniture_categories_image_size_valid,
  ADD CONSTRAINT furniture_categories_image_size_valid CHECK (
    image_size_bytes IS NULL OR image_size_bytes BETWEEN 1 AND 15728640
  ),
  DROP CONSTRAINT IF EXISTS furniture_categories_image_sha256_valid,
  ADD CONSTRAINT furniture_categories_image_sha256_valid CHECK (
    image_sha256 IS NULL OR image_sha256 ~ '^[0-9a-f]{64}$'
  );

-- ---------------------------------------------------------------------------
-- 4. Durable Orphan Object Reconciliation Queue (`service_role` only)
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS public.catalogue_media_orphan_objects (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  bucket_name TEXT NOT NULL DEFAULT 'catalogue-media',
  object_path TEXT NOT NULL,
  reason TEXT NOT NULL,
  status TEXT NOT NULL DEFAULT 'pending',
  attempts INTEGER NOT NULL DEFAULT 0,
  created_at TIMESTAMPTZ NOT NULL DEFAULT pg_catalog.now(),
  resolved_at TIMESTAMPTZ NULL,

  CONSTRAINT catalogue_orphans_bucket_valid CHECK (bucket_name = 'catalogue-media'),
  CONSTRAINT catalogue_orphans_path_valid CHECK (public.is_safe_relative_asset_path(object_path)),
  CONSTRAINT catalogue_orphans_status_valid CHECK (status IN ('pending', 'resolved', 'failed')),
  CONSTRAINT catalogue_orphans_reason_len CHECK (pg_catalog.char_length(reason) BETWEEN 2 AND 160),
  CONSTRAINT catalogue_orphans_attempts_nonneg CHECK (attempts >= 0)
);

ALTER TABLE public.catalogue_media_orphan_objects ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON TABLE public.catalogue_media_orphan_objects FROM PUBLIC, anon, authenticated;
GRANT ALL ON TABLE public.catalogue_media_orphan_objects TO service_role;

-- ---------------------------------------------------------------------------
-- 5. Tighten Public Eligibility RLS & Publication Readiness (`media_status`)
-- ---------------------------------------------------------------------------
DROP POLICY IF EXISTS furniture_images_select_public_eligible ON public.furniture_product_images;
CREATE POLICY furniture_images_select_public_eligible
  ON public.furniture_product_images FOR SELECT TO anon, authenticated
  USING (
    is_public_eligible = true
    AND media_status = 'ready'
    AND EXISTS (
      SELECT 1
      FROM public.furniture_products AS p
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

-- Update PART 13.5 readiness check so only ready, verified primary images satisfy publish gate.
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
    'validation_policy_version', 'pub-policy-v1.0.0',
    'blocking_issues', v_issues,
    'warnings', v_warnings
  );
END;
$$;

-- ---------------------------------------------------------------------------
-- 6. Product & Variant Media Audited RPCs (`service_role` only)
-- ---------------------------------------------------------------------------
CREATE OR REPLACE FUNCTION public.admin_create_product_image(
  p_actor_user_id UUID,
  p_product_id UUID,
  p_variant_id UUID,
  p_media_id UUID,
  p_revision_id UUID,
  p_storage_path TEXT,
  p_thumbnail_path TEXT,
  p_card_path TEXT,
  p_detail_path TEXT,
  p_alt_text TEXT,
  p_image_role TEXT,
  p_width INTEGER,
  p_height INTEGER,
  p_size_bytes INTEGER,
  p_content_sha256 TEXT,
  p_source_reference TEXT DEFAULT NULL,
  p_source_attribution TEXT DEFAULT NULL,
  p_license_reference TEXT DEFAULT NULL,
  p_usage_restrictions TEXT DEFAULT NULL,
  p_request_id TEXT DEFAULT NULL
)
RETURNS JSONB
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = ''
AS $$
DECLARE
  v_prod_status TEXT;
  v_scope_count INTEGER;
  v_next_sort INTEGER;
  v_effective_role TEXT := p_image_role;
  v_row public.furniture_product_images%ROWTYPE;
BEGIN
  IF NOT public.admin_can_edit_furniture_product(p_actor_user_id, p_product_id, 'catalogue.media.manage') THEN
    RETURN jsonb_build_object('outcome', 'forbidden');
  END IF;

  SELECT publication_status INTO v_prod_status FROM public.furniture_products WHERE id = p_product_id FOR UPDATE;
  IF NOT FOUND THEN
    RETURN jsonb_build_object('outcome', 'not_found');
  END IF;

  IF p_variant_id IS NOT NULL THEN
    PERFORM 1 FROM public.furniture_product_variants
    WHERE id = p_variant_id AND product_id = p_product_id;
    IF NOT FOUND THEN
      RETURN jsonb_build_object('outcome', 'invalid_variant');
    END IF;
    SELECT COUNT(*) INTO v_scope_count FROM public.furniture_product_images
    WHERE product_id = p_product_id AND variant_id = p_variant_id AND media_status <> 'deleted';
    IF v_scope_count >= 6 THEN
      RETURN jsonb_build_object('outcome', 'gallery_limit_exceeded', 'detail', 'Variant gallery limit (6 images) reached.');
    END IF;
  ELSE
    SELECT COUNT(*) INTO v_scope_count FROM public.furniture_product_images
    WHERE product_id = p_product_id AND variant_id IS NULL AND media_status <> 'deleted';
    IF v_scope_count >= 12 THEN
      RETURN jsonb_build_object('outcome', 'gallery_limit_exceeded', 'detail', 'Product gallery limit (12 images) reached.');
    END IF;
  END IF;

  -- Never allow a new unverified upload to replace a published product's primary slot.
  IF v_effective_role = 'primary' THEN
    IF v_prod_status = 'published' AND p_variant_id IS NULL THEN
      v_effective_role := 'gallery';
    ELSE
      UPDATE public.furniture_product_images
      SET image_role = 'gallery'
      WHERE product_id = p_product_id
        AND variant_id IS NOT DISTINCT FROM p_variant_id
        AND image_role = 'primary';
    END IF;
  END IF;

  SELECT COALESCE(MAX(sort_order) + 10, 0) INTO v_next_sort
  FROM public.furniture_product_images
  WHERE product_id = p_product_id AND variant_id IS NOT DISTINCT FROM p_variant_id;

  INSERT INTO public.furniture_product_images (
    id, product_id, variant_id, revision_id, storage_path, thumbnail_path, card_path, detail_path,
    alt_text, image_role, sort_order, width, height, size_bytes, content_type, content_sha256,
    rights_status, source_reference, source_attribution, license_reference, usage_restrictions,
    is_public_eligible, media_status, uploaded_by
  )
  VALUES (
    p_media_id, p_product_id, p_variant_id, p_revision_id, p_storage_path, p_thumbnail_path, p_card_path, p_detail_path,
    pg_catalog.btrim(p_alt_text), v_effective_role, v_next_sort, p_width, p_height, p_size_bytes, 'image/webp', p_content_sha256,
    'pending_verification',
    NULLIF(pg_catalog.btrim(COALESCE(p_source_reference, '')), ''),
    NULLIF(pg_catalog.btrim(COALESCE(p_source_attribution, '')), ''),
    NULLIF(pg_catalog.btrim(COALESCE(p_license_reference, '')), ''),
    NULLIF(pg_catalog.btrim(COALESCE(p_usage_restrictions, '')), ''),
    false, 'ready', p_actor_user_id
  )
  RETURNING * INTO v_row;

  PERFORM public.record_admin_audit_log(
    p_actor_user_id, 'catalogue.media.upload', 'furniture_product_images', v_row.id::text,
    p_request_id, 'succeeded',
    jsonb_build_object(
      'product_id', p_product_id,
      'variant_id', p_variant_id,
      'image_role', v_row.image_role,
      'width', v_row.width,
      'height', v_row.height,
      'size_bytes', v_row.size_bytes
    ),
    'Uploaded catalogue product image (rights pending verification).'
  );

  RETURN jsonb_build_object('outcome', 'created', 'image', pg_catalog.to_jsonb(v_row));
EXCEPTION
  WHEN unique_violation THEN
    RETURN jsonb_build_object('outcome', 'conflict');
  WHEN check_violation THEN
    RETURN jsonb_build_object('outcome', 'validation_failed', 'detail', SQLERRM);
END;
$$;

CREATE OR REPLACE FUNCTION public.admin_update_product_image(
  p_actor_user_id UUID,
  p_product_id UUID,
  p_image_id UUID,
  p_expected_updated_at TIMESTAMPTZ,
  p_patch_alt_text BOOLEAN, p_alt_text TEXT,
  p_patch_image_role BOOLEAN, p_image_role TEXT,
  p_patch_variant_id BOOLEAN, p_variant_id UUID,
  p_patch_source_reference BOOLEAN, p_source_reference TEXT,
  p_patch_source_attribution BOOLEAN, p_source_attribution TEXT,
  p_patch_license_reference BOOLEAN, p_license_reference TEXT,
  p_patch_usage_restrictions BOOLEAN, p_usage_restrictions TEXT,
  p_patch_rights_status BOOLEAN, p_rights_status TEXT,
  p_request_id TEXT DEFAULT NULL
)
RETURNS JSONB
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = ''
AS $$
DECLARE
  v_prod_status TEXT;
  v_old public.furniture_product_images%ROWTYPE;
  v_new public.furniture_product_images%ROWTYPE;
  v_target_variant UUID;
  v_scope_count INTEGER;
  v_readiness JSONB;
  v_action TEXT := 'catalogue.media.update';
BEGIN
  IF NOT public.admin_can_edit_furniture_product(p_actor_user_id, p_product_id, 'catalogue.media.manage') THEN
    RETURN jsonb_build_object('outcome', 'forbidden');
  END IF;

  SELECT publication_status INTO v_prod_status FROM public.furniture_products WHERE id = p_product_id FOR UPDATE;
  SELECT * INTO v_old FROM public.furniture_product_images WHERE id = p_image_id AND product_id = p_product_id FOR UPDATE;
  IF NOT FOUND THEN
    RETURN jsonb_build_object('outcome', 'not_found');
  END IF;

  IF p_expected_updated_at IS NOT NULL AND v_old.updated_at <> p_expected_updated_at THEN
    RETURN jsonb_build_object('outcome', 'conflict');
  END IF;

  -- Fail closed: approving image rights requires dedicated catalogue.media.approve_rights permission.
  IF p_patch_rights_status AND p_rights_status IS DISTINCT FROM v_old.rights_status THEN
    IF p_rights_status IN ('licensed', 'manufacturer_authorized', 'owned') THEN
      RETURN jsonb_build_object('outcome', 'rights_approval_disabled');
    END IF;
    IF p_rights_status NOT IN ('pending_verification', 'restricted', 'rejected') THEN
      RETURN jsonb_build_object('outcome', 'validation_failed', 'detail', 'Unsupported rights status.');
    END IF;
  END IF;

  v_target_variant := CASE WHEN p_patch_variant_id THEN p_variant_id ELSE v_old.variant_id END;
  IF p_patch_variant_id AND v_target_variant IS DISTINCT FROM v_old.variant_id THEN
    IF v_target_variant IS NOT NULL THEN
      PERFORM 1 FROM public.furniture_product_variants WHERE id = v_target_variant AND product_id = p_product_id;
      IF NOT FOUND THEN
        RETURN jsonb_build_object('outcome', 'invalid_variant');
      END IF;
      SELECT COUNT(*) INTO v_scope_count FROM public.furniture_product_images
      WHERE product_id = p_product_id AND variant_id = v_target_variant AND media_status <> 'deleted';
      IF v_scope_count >= 6 THEN
        RETURN jsonb_build_object('outcome', 'gallery_limit_exceeded');
      END IF;
    ELSE
      SELECT COUNT(*) INTO v_scope_count FROM public.furniture_product_images
      WHERE product_id = p_product_id AND variant_id IS NULL AND media_status <> 'deleted';
      IF v_scope_count >= 12 THEN
        RETURN jsonb_build_object('outcome', 'gallery_limit_exceeded');
      END IF;
    END IF;
  END IF;

  IF p_patch_image_role AND p_image_role = 'primary' THEN
    UPDATE public.furniture_product_images
    SET image_role = 'gallery'
    WHERE product_id = p_product_id
      AND variant_id IS NOT DISTINCT FROM v_target_variant
      AND image_role = 'primary'
      AND id <> p_image_id;
  END IF;

  UPDATE public.furniture_product_images
  SET
    alt_text = CASE WHEN p_patch_alt_text THEN pg_catalog.btrim(p_alt_text) ELSE alt_text END,
    image_role = CASE WHEN p_patch_image_role THEN p_image_role ELSE image_role END,
    variant_id = v_target_variant,
    source_reference = CASE WHEN p_patch_source_reference THEN NULLIF(pg_catalog.btrim(COALESCE(p_source_reference, '')), '') ELSE source_reference END,
    source_attribution = CASE WHEN p_patch_source_attribution THEN NULLIF(pg_catalog.btrim(COALESCE(p_source_attribution, '')), '') ELSE source_attribution END,
    license_reference = CASE WHEN p_patch_license_reference THEN NULLIF(pg_catalog.btrim(COALESCE(p_license_reference, '')), '') ELSE license_reference END,
    usage_restrictions = CASE WHEN p_patch_usage_restrictions THEN NULLIF(pg_catalog.btrim(COALESCE(p_usage_restrictions, '')), '') ELSE usage_restrictions END,
    rights_status = CASE WHEN p_patch_rights_status THEN p_rights_status ELSE rights_status END,
    is_public_eligible = CASE WHEN p_patch_rights_status THEN false ELSE is_public_eligible END,
    rights_verified_at = CASE WHEN p_patch_rights_status THEN NULL ELSE rights_verified_at END
  WHERE id = p_image_id AND product_id = p_product_id
  RETURNING * INTO v_new;

  IF v_prod_status = 'published' THEN
    v_readiness := public.admin_check_product_readiness(p_product_id);
    IF NOT COALESCE((v_readiness ->> 'is_ready')::boolean, false) THEN
      RAISE EXCEPTION 'published_integrity_violation' USING ERRCODE = '23514';
    END IF;
  END IF;

  IF p_patch_rights_status AND v_new.rights_status IS DISTINCT FROM v_old.rights_status THEN
    v_action := 'catalogue.media.rights_revoked';
  ELSIF p_patch_variant_id AND v_new.variant_id IS DISTINCT FROM v_old.variant_id THEN
    v_action := 'catalogue.media.variant_change';
  ELSIF p_patch_alt_text AND v_new.alt_text IS DISTINCT FROM v_old.alt_text THEN
    v_action := 'catalogue.media.alt_text_update';
  END IF;

  PERFORM public.record_admin_audit_log(
    p_actor_user_id, v_action, 'furniture_product_images', v_new.id::text,
    p_request_id, 'succeeded',
    jsonb_build_object('product_id', p_product_id, 'image_role', v_new.image_role, 'rights_status', v_new.rights_status),
    'Updated product media metadata.'
  );

  RETURN jsonb_build_object('outcome', 'updated', 'image', pg_catalog.to_jsonb(v_new));
EXCEPTION
  WHEN unique_violation THEN
    RETURN jsonb_build_object('outcome', 'conflict');
  WHEN check_violation THEN
    IF SQLERRM = 'published_integrity_violation' THEN
      RETURN jsonb_build_object('outcome', 'published_integrity_violation');
    END IF;
    RETURN jsonb_build_object('outcome', 'validation_failed', 'detail', SQLERRM);
END;
$$;

CREATE OR REPLACE FUNCTION public.admin_set_primary_product_image(
  p_actor_user_id UUID,
  p_product_id UUID,
  p_image_id UUID,
  p_request_id TEXT DEFAULT NULL
)
RETURNS JSONB
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = ''
AS $$
DECLARE
  v_prod_status TEXT;
  v_old public.furniture_product_images%ROWTYPE;
  v_new public.furniture_product_images%ROWTYPE;
  v_readiness JSONB;
BEGIN
  IF NOT public.admin_can_edit_furniture_product(p_actor_user_id, p_product_id, 'catalogue.media.manage') THEN
    RETURN jsonb_build_object('outcome', 'forbidden');
  END IF;

  SELECT publication_status INTO v_prod_status FROM public.furniture_products WHERE id = p_product_id FOR UPDATE;
  SELECT * INTO v_old FROM public.furniture_product_images WHERE id = p_image_id AND product_id = p_product_id FOR UPDATE;
  IF NOT FOUND THEN
    RETURN jsonb_build_object('outcome', 'not_found');
  END IF;

  IF v_prod_status = 'published' AND v_old.variant_id IS NULL AND (NOT v_old.is_public_eligible OR v_old.media_status <> 'ready') THEN
    RETURN jsonb_build_object('outcome', 'published_integrity_violation');
  END IF;

  UPDATE public.furniture_product_images
  SET image_role = 'gallery'
  WHERE product_id = p_product_id
    AND variant_id IS NOT DISTINCT FROM v_old.variant_id
    AND image_role = 'primary'
    AND id <> p_image_id;

  UPDATE public.furniture_product_images
  SET image_role = 'primary'
  WHERE id = p_image_id AND product_id = p_product_id
  RETURNING * INTO v_new;

  IF v_prod_status = 'published' THEN
    v_readiness := public.admin_check_product_readiness(p_product_id);
    IF NOT COALESCE((v_readiness ->> 'is_ready')::boolean, false) THEN
      RAISE EXCEPTION 'published_integrity_violation' USING ERRCODE = '23514';
    END IF;
  END IF;

  PERFORM public.record_admin_audit_log(
    p_actor_user_id, 'catalogue.media.set_primary', 'furniture_product_images', v_new.id::text,
    p_request_id, 'succeeded',
    jsonb_build_object('product_id', p_product_id, 'variant_id', v_new.variant_id),
    'Set primary product/variant image.'
  );

  RETURN jsonb_build_object('outcome', 'updated', 'image', pg_catalog.to_jsonb(v_new));
EXCEPTION
  WHEN check_violation THEN
    RETURN jsonb_build_object('outcome', 'published_integrity_violation');
END;
$$;

CREATE OR REPLACE FUNCTION public.admin_reorder_product_images(
  p_actor_user_id UUID,
  p_product_id UUID,
  p_variant_id UUID,
  p_ordered_ids UUID[],
  p_request_id TEXT DEFAULT NULL
)
RETURNS JSONB
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = ''
AS $$
DECLARE
  v_existing UUID[];
  v_idx INTEGER := 0;
  v_id UUID;
BEGIN
  IF NOT public.admin_can_edit_furniture_product(p_actor_user_id, p_product_id, 'catalogue.media.manage') THEN
    RETURN jsonb_build_object('outcome', 'forbidden');
  END IF;

  PERFORM 1 FROM public.furniture_products WHERE id = p_product_id FOR UPDATE;
  IF NOT FOUND THEN
    RETURN jsonb_build_object('outcome', 'not_found');
  END IF;

  SELECT pg_catalog.array_agg(id ORDER BY id) INTO v_existing
  FROM public.furniture_product_images
  WHERE product_id = p_product_id
    AND variant_id IS NOT DISTINCT FROM p_variant_id
    AND media_status <> 'deleted';

  IF p_ordered_ids IS NULL OR v_existing IS NULL
     OR (SELECT pg_catalog.array_agg(x ORDER BY x) FROM pg_catalog.unnest(p_ordered_ids) AS x) IS DISTINCT FROM v_existing THEN
    RETURN jsonb_build_object('outcome', 'invalid_reorder_set');
  END IF;

  FOREACH v_id IN ARRAY p_ordered_ids LOOP
    UPDATE public.furniture_product_images
    SET sort_order = v_idx * 10
    WHERE id = v_id AND product_id = p_product_id;
    v_idx := v_idx + 1;
  END LOOP;

  PERFORM public.record_admin_audit_log(
    p_actor_user_id, 'catalogue.media.reorder', 'furniture_products', p_product_id::text,
    p_request_id, 'succeeded',
    jsonb_build_object('variant_id', p_variant_id, 'reordered_count', v_idx),
    'Reordered product gallery images.'
  );

  RETURN jsonb_build_object('outcome', 'reordered', 'reordered_count', v_idx);
END;
$$;

CREATE OR REPLACE FUNCTION public.admin_replace_product_image(
  p_actor_user_id UUID,
  p_product_id UUID,
  p_image_id UUID,
  p_expected_updated_at TIMESTAMPTZ,
  p_new_revision_id UUID,
  p_storage_path TEXT,
  p_thumbnail_path TEXT,
  p_card_path TEXT,
  p_detail_path TEXT,
  p_width INTEGER,
  p_height INTEGER,
  p_size_bytes INTEGER,
  p_content_sha256 TEXT,
  p_request_id TEXT DEFAULT NULL
)
RETURNS JSONB
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = ''
AS $$
DECLARE
  v_prod_status TEXT;
  v_old public.furniture_product_images%ROWTYPE;
  v_new public.furniture_product_images%ROWTYPE;
  v_old_paths JSONB;
BEGIN
  IF NOT public.admin_can_edit_furniture_product(p_actor_user_id, p_product_id, 'catalogue.media.manage') THEN
    RETURN jsonb_build_object('outcome', 'forbidden');
  END IF;

  SELECT publication_status INTO v_prod_status FROM public.furniture_products WHERE id = p_product_id FOR UPDATE;
  SELECT * INTO v_old FROM public.furniture_product_images WHERE id = p_image_id AND product_id = p_product_id FOR UPDATE;
  IF NOT FOUND THEN
    RETURN jsonb_build_object('outcome', 'not_found');
  END IF;

  IF p_expected_updated_at IS NOT NULL AND v_old.updated_at <> p_expected_updated_at THEN
    RETURN jsonb_build_object('outcome', 'conflict');
  END IF;

  -- Replacing a file resets rights to pending_verification; block if this would break a published product.
  IF v_prod_status = 'published' AND v_old.variant_id IS NULL AND v_old.image_role = 'primary' AND v_old.is_public_eligible THEN
    RETURN jsonb_build_object('outcome', 'published_integrity_violation');
  END IF;

  v_old_paths := pg_catalog.jsonb_strip_nulls(pg_catalog.jsonb_build_array(
    v_old.storage_path, v_old.thumbnail_path, v_old.card_path, v_old.detail_path
  ));

  UPDATE public.furniture_product_images
  SET
    revision_id = p_new_revision_id,
    storage_path = p_storage_path,
    thumbnail_path = p_thumbnail_path,
    card_path = p_card_path,
    detail_path = p_detail_path,
    width = p_width,
    height = p_height,
    size_bytes = p_size_bytes,
    content_type = 'image/webp',
    content_sha256 = p_content_sha256,
    rights_status = 'pending_verification',
    is_public_eligible = false,
    rights_verified_at = NULL,
    media_status = 'ready',
    uploaded_by = p_actor_user_id
  WHERE id = p_image_id AND product_id = p_product_id
  RETURNING * INTO v_new;

  PERFORM public.record_admin_audit_log(
    p_actor_user_id, 'catalogue.media.replace', 'furniture_product_images', v_new.id::text,
    p_request_id, 'succeeded',
    jsonb_build_object('product_id', p_product_id, 'width', v_new.width, 'height', v_new.height, 'size_bytes', v_new.size_bytes),
    'Replaced product image binary (rights reset to pending_verification).'
  );

  RETURN jsonb_build_object('outcome', 'replaced', 'image', pg_catalog.to_jsonb(v_new), 'superseded_paths', v_old_paths);
END;
$$;

CREATE OR REPLACE FUNCTION public.admin_delete_product_image(
  p_actor_user_id UUID,
  p_product_id UUID,
  p_image_id UUID,
  p_request_id TEXT DEFAULT NULL
)
RETURNS JSONB
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = ''
AS $$
DECLARE
  v_prod_status TEXT;
  v_old public.furniture_product_images%ROWTYPE;
  v_old_paths JSONB;
  v_remaining INTEGER;
BEGIN
  IF NOT public.admin_can_edit_furniture_product(p_actor_user_id, p_product_id, 'catalogue.media.manage') THEN
    RETURN jsonb_build_object('outcome', 'forbidden');
  END IF;

  SELECT publication_status INTO v_prod_status FROM public.furniture_products WHERE id = p_product_id FOR UPDATE;
  SELECT * INTO v_old FROM public.furniture_product_images WHERE id = p_image_id AND product_id = p_product_id FOR UPDATE;
  IF NOT FOUND THEN
    RETURN jsonb_build_object('outcome', 'not_found');
  END IF;

  IF v_prod_status = 'published' AND v_old.variant_id IS NULL AND v_old.image_role = 'primary' AND v_old.is_public_eligible THEN
    SELECT COUNT(*) INTO v_remaining
    FROM public.furniture_product_images
    WHERE product_id = p_product_id
      AND variant_id IS NULL
      AND image_role = 'primary'
      AND media_status = 'ready'
      AND is_public_eligible = true
      AND id <> p_image_id;
    IF v_remaining < 1 THEN
      RETURN jsonb_build_object('outcome', 'published_integrity_violation');
    END IF;
  END IF;

  v_old_paths := pg_catalog.jsonb_strip_nulls(pg_catalog.jsonb_build_array(
    v_old.storage_path, v_old.thumbnail_path, v_old.card_path, v_old.detail_path
  ));

  DELETE FROM public.furniture_product_images WHERE id = p_image_id AND product_id = p_product_id;

  PERFORM public.record_admin_audit_log(
    p_actor_user_id, 'catalogue.media.delete', 'furniture_product_images', p_image_id::text,
    p_request_id, 'succeeded',
    jsonb_build_object('product_id', p_product_id, 'variant_id', v_old.variant_id, 'image_role', v_old.image_role),
    'Removed product image record.'
  );

  RETURN jsonb_build_object('outcome', 'deleted', 'removed_paths', v_old_paths);
END;
$$;

-- ---------------------------------------------------------------------------
-- 7. Category Image Audited RPCs (independent `catalogue.categories.update`)
-- ---------------------------------------------------------------------------
CREATE OR REPLACE FUNCTION public.admin_set_category_image(
  p_actor_user_id UUID,
  p_category_id UUID,
  p_media_id UUID,
  p_revision_id UUID,
  p_image_path TEXT,
  p_thumbnail_path TEXT,
  p_card_path TEXT,
  p_detail_path TEXT,
  p_alt_text TEXT,
  p_width INTEGER,
  p_height INTEGER,
  p_size_bytes INTEGER,
  p_sha256 TEXT,
  p_source_reference TEXT DEFAULT NULL,
  p_source_attribution TEXT DEFAULT NULL,
  p_license_reference TEXT DEFAULT NULL,
  p_usage_restrictions TEXT DEFAULT NULL,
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
  v_old_paths JSONB;
BEGIN
  IF NOT public.admin_has_permission(p_actor_user_id, 'catalogue.categories.update') THEN
    RETURN jsonb_build_object('outcome', 'forbidden');
  END IF;

  SELECT * INTO v_old FROM public.furniture_categories WHERE id = p_category_id FOR UPDATE;
  IF NOT FOUND THEN
    RETURN jsonb_build_object('outcome', 'not_found');
  END IF;

  v_old_paths := pg_catalog.jsonb_strip_nulls(pg_catalog.jsonb_build_array(
    v_old.image_path, v_old.image_thumbnail_path, v_old.image_card_path, v_old.image_detail_path
  ));

  UPDATE public.furniture_categories
  SET
    image_media_id = p_media_id,
    image_revision_id = p_revision_id,
    image_path = p_image_path,
    image_thumbnail_path = p_thumbnail_path,
    image_card_path = p_card_path,
    image_detail_path = p_detail_path,
    image_alt_text = pg_catalog.btrim(p_alt_text),
    image_width = p_width,
    image_height = p_height,
    image_size_bytes = p_size_bytes,
    image_content_type = 'image/webp',
    image_sha256 = p_sha256,
    image_rights_status = 'pending_verification',
    image_source_reference = NULLIF(pg_catalog.btrim(COALESCE(p_source_reference, '')), ''),
    image_source_attribution = NULLIF(pg_catalog.btrim(COALESCE(p_source_attribution, '')), ''),
    image_license_reference = NULLIF(pg_catalog.btrim(COALESCE(p_license_reference, '')), ''),
    image_usage_restrictions = NULLIF(pg_catalog.btrim(COALESCE(p_usage_restrictions, '')), ''),
    image_is_public_eligible = false,
    image_media_status = 'ready',
    image_uploaded_by = p_actor_user_id
  WHERE id = p_category_id
  RETURNING * INTO v_new;

  PERFORM public.record_admin_audit_log(
    p_actor_user_id, 'catalogue.category.image_set', 'furniture_categories', p_category_id::text,
    p_request_id, 'succeeded',
    jsonb_build_object('width', p_width, 'height', p_height, 'size_bytes', p_size_bytes),
    'Set category image (rights pending verification).'
  );

  RETURN jsonb_build_object('outcome', 'updated', 'category', pg_catalog.to_jsonb(v_new), 'superseded_paths', v_old_paths);
END;
$$;

CREATE OR REPLACE FUNCTION public.admin_clear_category_image(
  p_actor_user_id UUID,
  p_category_id UUID,
  p_request_id TEXT DEFAULT NULL
)
RETURNS JSONB
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = ''
AS $$
DECLARE
  v_old public.furniture_categories%ROWTYPE;
  v_old_paths JSONB;
BEGIN
  IF NOT public.admin_has_permission(p_actor_user_id, 'catalogue.categories.update') THEN
    RETURN jsonb_build_object('outcome', 'forbidden');
  END IF;

  SELECT * INTO v_old FROM public.furniture_categories WHERE id = p_category_id FOR UPDATE;
  IF NOT FOUND THEN
    RETURN jsonb_build_object('outcome', 'not_found');
  END IF;

  v_old_paths := pg_catalog.jsonb_strip_nulls(pg_catalog.jsonb_build_array(
    v_old.image_path, v_old.image_thumbnail_path, v_old.image_card_path, v_old.image_detail_path
  ));

  UPDATE public.furniture_categories
  SET
    image_media_id = NULL,
    image_revision_id = NULL,
    image_path = NULL,
    image_thumbnail_path = NULL,
    image_card_path = NULL,
    image_detail_path = NULL,
    image_alt_text = NULL,
    image_width = NULL,
    image_height = NULL,
    image_size_bytes = NULL,
    image_content_type = NULL,
    image_sha256 = NULL,
    image_rights_status = 'pending_verification',
    image_source_reference = NULL,
    image_source_attribution = NULL,
    image_license_reference = NULL,
    image_usage_restrictions = NULL,
    image_is_public_eligible = false,
    image_media_status = 'unavailable',
    image_uploaded_by = NULL
  WHERE id = p_category_id;

  PERFORM public.record_admin_audit_log(
    p_actor_user_id, 'catalogue.category.image_clear', 'furniture_categories', p_category_id::text,
    p_request_id, 'succeeded',
    jsonb_build_object('had_image', v_old.image_path IS NOT NULL),
    'Removed category image.'
  );

  RETURN jsonb_build_object('outcome', 'cleared', 'removed_paths', v_old_paths);
END;
$$;

-- Restrict RPC execution strictly to service_role.
REVOKE ALL ON FUNCTION public.admin_check_product_readiness(UUID) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.admin_check_product_readiness(UUID) TO service_role;

REVOKE ALL ON FUNCTION public.admin_create_product_image(UUID, UUID, UUID, UUID, UUID, TEXT, TEXT, TEXT, TEXT, TEXT, TEXT, INTEGER, INTEGER, INTEGER, TEXT, TEXT, TEXT, TEXT, TEXT, TEXT) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.admin_create_product_image(UUID, UUID, UUID, UUID, UUID, TEXT, TEXT, TEXT, TEXT, TEXT, TEXT, INTEGER, INTEGER, INTEGER, TEXT, TEXT, TEXT, TEXT, TEXT, TEXT) TO service_role;

REVOKE ALL ON FUNCTION public.admin_update_product_image(UUID, UUID, UUID, TIMESTAMPTZ, BOOLEAN, TEXT, BOOLEAN, TEXT, BOOLEAN, UUID, BOOLEAN, TEXT, BOOLEAN, TEXT, BOOLEAN, TEXT, BOOLEAN, TEXT, BOOLEAN, TEXT, TEXT) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.admin_update_product_image(UUID, UUID, UUID, TIMESTAMPTZ, BOOLEAN, TEXT, BOOLEAN, TEXT, BOOLEAN, UUID, BOOLEAN, TEXT, BOOLEAN, TEXT, BOOLEAN, TEXT, BOOLEAN, TEXT, BOOLEAN, TEXT, TEXT) TO service_role;

REVOKE ALL ON FUNCTION public.admin_set_primary_product_image(UUID, UUID, UUID, TEXT) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.admin_set_primary_product_image(UUID, UUID, UUID, TEXT) TO service_role;

REVOKE ALL ON FUNCTION public.admin_reorder_product_images(UUID, UUID, UUID, UUID[], TEXT) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.admin_reorder_product_images(UUID, UUID, UUID, UUID[], TEXT) TO service_role;

REVOKE ALL ON FUNCTION public.admin_replace_product_image(UUID, UUID, UUID, TIMESTAMPTZ, UUID, TEXT, TEXT, TEXT, TEXT, INTEGER, INTEGER, INTEGER, TEXT, TEXT) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.admin_replace_product_image(UUID, UUID, UUID, TIMESTAMPTZ, UUID, TEXT, TEXT, TEXT, TEXT, INTEGER, INTEGER, INTEGER, TEXT, TEXT) TO service_role;

REVOKE ALL ON FUNCTION public.admin_delete_product_image(UUID, UUID, UUID, TEXT) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.admin_delete_product_image(UUID, UUID, UUID, TEXT) TO service_role;

REVOKE ALL ON FUNCTION public.admin_set_category_image(UUID, UUID, UUID, UUID, TEXT, TEXT, TEXT, TEXT, TEXT, INTEGER, INTEGER, INTEGER, TEXT, TEXT, TEXT, TEXT, TEXT, TEXT) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.admin_set_category_image(UUID, UUID, UUID, UUID, TEXT, TEXT, TEXT, TEXT, TEXT, INTEGER, INTEGER, INTEGER, TEXT, TEXT, TEXT, TEXT, TEXT, TEXT) TO service_role;

REVOKE ALL ON FUNCTION public.admin_clear_category_image(UUID, UUID, TEXT) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.admin_clear_category_image(UUID, UUID, TEXT) TO service_role;
