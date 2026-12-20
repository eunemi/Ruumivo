-- Ruumivo Brand & Retailer Management Migration (PART 13.8)
-- Forward-only, non-destructive migration designed for PostgreSQL 15+ / Supabase.
--
-- Scope:
--   1. Extend `public.furniture_brands` & `public.furniture_retailers` with logo
--      provenance/metadata columns and retailer verification columns (ALL omitted
--      from existing column-level public SELECT grants).
--   2. Create normalized `public.furniture_retailer_domains` table (exact match
--      by default, allow_subdomains opt-in, RLS enabled, service_role only).
--   3. Create `service_role`-only audited RPCs:
--        - `admin_create_furniture_brand`
--        - `admin_update_furniture_brand` (verification approval disabled fail-closed)
--        - `admin_set_brand_active` (archive blocks if published integrity violated)
--        - `admin_set_brand_logo` / `admin_clear_brand_logo`
--        - `admin_create_furniture_retailer`
--        - `admin_update_furniture_retailer` (verification approval disabled fail-closed)
--        - `admin_set_retailer_active` (deactivation preserves offers & history)
--        - `admin_add_retailer_domain` (starts pending_review + inactive!)
--        - `admin_revoke_retailer_domain` (revokes domain; approval disabled fail-closed)
--        - `admin_set_retailer_logo` / `admin_clear_retailer_logo`
--
-- Boundaries:
--   - Does NOT create competing brand/retailer tables.
--   - Does NOT seed fictional brands, commercial partnerships, or affiliate keys.
--   - Does NOT enable permanent deletion or domain/verification approval.

-- ---------------------------------------------------------------------------
-- 1. Extend `public.furniture_brands` & `public.furniture_retailers`
-- ---------------------------------------------------------------------------
ALTER TABLE public.furniture_brands
  ADD COLUMN IF NOT EXISTS logo_media_id UUID NULL,
  ADD COLUMN IF NOT EXISTS logo_revision_id UUID NULL,
  ADD COLUMN IF NOT EXISTS logo_alt_text TEXT NULL,
  ADD COLUMN IF NOT EXISTS logo_width INTEGER NULL,
  ADD COLUMN IF NOT EXISTS logo_height INTEGER NULL,
  ADD COLUMN IF NOT EXISTS logo_size_bytes INTEGER NULL,
  ADD COLUMN IF NOT EXISTS logo_content_type TEXT NULL,
  ADD COLUMN IF NOT EXISTS logo_sha256 TEXT NULL,
  ADD COLUMN IF NOT EXISTS logo_rights_status TEXT NOT NULL DEFAULT 'pending_verification',
  ADD COLUMN IF NOT EXISTS logo_source_reference TEXT NULL,
  ADD COLUMN IF NOT EXISTS logo_uploaded_by UUID NULL REFERENCES auth.users(id) ON DELETE SET NULL;

ALTER TABLE public.furniture_brands
  DROP CONSTRAINT IF EXISTS furniture_brands_logo_size_valid,
  ADD CONSTRAINT furniture_brands_logo_size_valid CHECK (logo_size_bytes IS NULL OR logo_size_bytes BETWEEN 1 AND 5242880),
  DROP CONSTRAINT IF EXISTS furniture_brands_logo_rights_valid,
  ADD CONSTRAINT furniture_brands_logo_rights_valid CHECK (
    logo_rights_status IN ('pending_verification', 'licensed', 'manufacturer_authorized', 'owned', 'restricted', 'rejected')
  );

ALTER TABLE public.furniture_retailers
  ADD COLUMN IF NOT EXISTS description TEXT NULL,
  ADD COLUMN IF NOT EXISTS verification_status TEXT NOT NULL DEFAULT 'unverified',
  ADD COLUMN IF NOT EXISTS source_reference TEXT NULL,
  ADD COLUMN IF NOT EXISTS verified_at TIMESTAMPTZ NULL,
  ADD COLUMN IF NOT EXISTS logo_media_id UUID NULL,
  ADD COLUMN IF NOT EXISTS logo_revision_id UUID NULL,
  ADD COLUMN IF NOT EXISTS logo_alt_text TEXT NULL,
  ADD COLUMN IF NOT EXISTS logo_width INTEGER NULL,
  ADD COLUMN IF NOT EXISTS logo_height INTEGER NULL,
  ADD COLUMN IF NOT EXISTS logo_size_bytes INTEGER NULL,
  ADD COLUMN IF NOT EXISTS logo_content_type TEXT NULL,
  ADD COLUMN IF NOT EXISTS logo_sha256 TEXT NULL,
  ADD COLUMN IF NOT EXISTS logo_rights_status TEXT NOT NULL DEFAULT 'pending_verification',
  ADD COLUMN IF NOT EXISTS logo_source_reference TEXT NULL,
  ADD COLUMN IF NOT EXISTS logo_uploaded_by UUID NULL REFERENCES auth.users(id) ON DELETE SET NULL;

ALTER TABLE public.furniture_retailers
  DROP CONSTRAINT IF EXISTS furniture_retailers_desc_len,
  ADD CONSTRAINT furniture_retailers_desc_len CHECK (description IS NULL OR pg_catalog.char_length(description) <= 2000),
  DROP CONSTRAINT IF EXISTS furniture_retailers_verification_valid,
  ADD CONSTRAINT furniture_retailers_verification_valid CHECK (
    verification_status IN ('unverified', 'pending_review', 'verified', 'rejected')
  ),
  DROP CONSTRAINT IF EXISTS furniture_retailers_logo_size_valid,
  ADD CONSTRAINT furniture_retailers_logo_size_valid CHECK (logo_size_bytes IS NULL OR logo_size_bytes BETWEEN 1 AND 5242880),
  DROP CONSTRAINT IF EXISTS furniture_retailers_logo_rights_valid,
  ADD CONSTRAINT furniture_retailers_logo_rights_valid CHECK (
    logo_rights_status IN ('pending_verification', 'licensed', 'manufacturer_authorized', 'owned', 'restricted', 'rejected')
  );

-- ---------------------------------------------------------------------------
-- 2. Normalized Approved Destination Domains (`service_role` only)
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS public.furniture_retailer_domains (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  retailer_id UUID NOT NULL REFERENCES public.furniture_retailers(id) ON DELETE RESTRICT,
  hostname TEXT NOT NULL,
  allow_subdomains BOOLEAN NOT NULL DEFAULT false,
  verification_status TEXT NOT NULL DEFAULT 'pending_review',
  verification_reference TEXT NULL,
  verified_at TIMESTAMPTZ NULL,
  verified_by UUID NULL REFERENCES auth.users(id) ON DELETE SET NULL,
  is_active BOOLEAN NOT NULL DEFAULT false,
  created_at TIMESTAMPTZ NOT NULL DEFAULT pg_catalog.now(),
  updated_at TIMESTAMPTZ NOT NULL DEFAULT pg_catalog.now(),

  CONSTRAINT uq_retailer_domain_host UNIQUE (retailer_id, hostname),
  CONSTRAINT retailer_domain_host_valid CHECK (public.are_valid_dns_hosts(ARRAY[hostname])),
  CONSTRAINT retailer_domain_verification_valid CHECK (
    verification_status IN ('pending_review', 'verified', 'rejected', 'revoked')
  ),
  CONSTRAINT retailer_domain_active_requires_verified CHECK (
    NOT is_active OR verification_status = 'verified'
  ),
  CONSTRAINT retailer_domain_ref_len CHECK (
    verification_reference IS NULL OR pg_catalog.char_length(verification_reference) <= 512
  )
);

CREATE INDEX IF NOT EXISTS idx_retailer_domains_retailer_active
  ON public.furniture_retailer_domains (retailer_id, is_active, verification_status);

DROP TRIGGER IF EXISTS trg_furniture_retailer_domains_set_updated_at ON public.furniture_retailer_domains;
CREATE TRIGGER trg_furniture_retailer_domains_set_updated_at
  BEFORE UPDATE ON public.furniture_retailer_domains
  FOR EACH ROW
  EXECUTE FUNCTION public.set_updated_at();

ALTER TABLE public.furniture_retailer_domains ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON TABLE public.furniture_retailer_domains FROM PUBLIC, anon, authenticated;
GRANT ALL ON TABLE public.furniture_retailer_domains TO service_role;

-- ---------------------------------------------------------------------------
-- 3. Brand Audited RPCs (`catalogue.brands.manage`)
-- ---------------------------------------------------------------------------
CREATE OR REPLACE FUNCTION public.admin_create_furniture_brand(
  p_actor_user_id UUID,
  p_name TEXT,
  p_slug TEXT,
  p_description TEXT,
  p_website_url TEXT,
  p_country_code TEXT,
  p_source_reference TEXT,
  p_request_id TEXT DEFAULT NULL
)
RETURNS JSONB
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = ''
AS $$
DECLARE
  v_row public.furniture_brands%ROWTYPE;
BEGIN
  IF NOT public.admin_has_permission(p_actor_user_id, 'catalogue.brands.manage') THEN
    RETURN jsonb_build_object('outcome', 'forbidden');
  END IF;

  INSERT INTO public.furniture_brands (
    name, slug, description, website_url, country_code,
    source_reference, verification_status, is_active
  )
  VALUES (
    pg_catalog.btrim(p_name),
    pg_catalog.btrim(p_slug),
    NULLIF(pg_catalog.btrim(COALESCE(p_description, '')), ''),
    NULLIF(pg_catalog.btrim(COALESCE(p_website_url, '')), ''),
    NULLIF(pg_catalog.upper(pg_catalog.btrim(COALESCE(p_country_code, ''))), ''),
    NULLIF(pg_catalog.btrim(COALESCE(p_source_reference, '')), ''),
    'unverified',
    true
  )
  RETURNING * INTO v_row;

  PERFORM public.record_admin_audit_log(
    p_actor_user_id, 'catalogue.brand.create', 'furniture_brands', v_row.id::text,
    p_request_id, 'succeeded',
    jsonb_build_object('slug', v_row.slug, 'country_code', v_row.country_code),
    'Created furniture brand record (unverified).'
  );

  RETURN jsonb_build_object('outcome', 'created', 'brand', pg_catalog.to_jsonb(v_row));
EXCEPTION
  WHEN unique_violation THEN
    RETURN jsonb_build_object('outcome', 'duplicate_slug');
  WHEN check_violation THEN
    RETURN jsonb_build_object('outcome', 'validation_failed', 'detail', SQLERRM);
END;
$$;

CREATE OR REPLACE FUNCTION public.admin_update_furniture_brand(
  p_actor_user_id UUID,
  p_brand_id UUID,
  p_expected_updated_at TIMESTAMPTZ,
  p_patch_name BOOLEAN, p_name TEXT,
  p_patch_slug BOOLEAN, p_slug TEXT,
  p_patch_description BOOLEAN, p_description TEXT,
  p_patch_website_url BOOLEAN, p_website_url TEXT,
  p_patch_country_code BOOLEAN, p_country_code TEXT,
  p_patch_source_reference BOOLEAN, p_source_reference TEXT,
  p_request_id TEXT DEFAULT NULL
)
RETURNS JSONB
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = ''
AS $$
DECLARE
  v_old public.furniture_brands%ROWTYPE;
  v_new public.furniture_brands%ROWTYPE;
BEGIN
  IF NOT public.admin_has_permission(p_actor_user_id, 'catalogue.brands.manage') THEN
    RETURN jsonb_build_object('outcome', 'forbidden');
  END IF;

  SELECT * INTO v_old FROM public.furniture_brands WHERE id = p_brand_id FOR UPDATE;
  IF NOT FOUND THEN
    RETURN jsonb_build_object('outcome', 'not_found');
  END IF;

  IF p_expected_updated_at IS NOT NULL AND v_old.updated_at <> p_expected_updated_at THEN
    RETURN jsonb_build_object('outcome', 'conflict');
  END IF;

  UPDATE public.furniture_brands
  SET
    name = CASE WHEN p_patch_name THEN pg_catalog.btrim(p_name) ELSE name END,
    slug = CASE WHEN p_patch_slug THEN pg_catalog.btrim(p_slug) ELSE slug END,
    description = CASE WHEN p_patch_description THEN NULLIF(pg_catalog.btrim(COALESCE(p_description, '')), '') ELSE description END,
    website_url = CASE WHEN p_patch_website_url THEN NULLIF(pg_catalog.btrim(COALESCE(p_website_url, '')), '') ELSE website_url END,
    country_code = CASE WHEN p_patch_country_code THEN NULLIF(pg_catalog.upper(pg_catalog.btrim(COALESCE(p_country_code, ''))), '') ELSE country_code END,
    source_reference = CASE WHEN p_patch_source_reference THEN NULLIF(pg_catalog.btrim(COALESCE(p_source_reference, '')), '') ELSE source_reference END
  WHERE id = p_brand_id
  RETURNING * INTO v_new;

  PERFORM public.record_admin_audit_log(
    p_actor_user_id, 'catalogue.brand.update', 'furniture_brands', v_new.id::text,
    p_request_id, 'succeeded',
    jsonb_build_object('slug', v_new.slug, 'is_active', v_new.is_active),
    'Updated furniture brand metadata.'
  );

  RETURN jsonb_build_object('outcome', 'updated', 'brand', pg_catalog.to_jsonb(v_new));
EXCEPTION
  WHEN unique_violation THEN
    RETURN jsonb_build_object('outcome', 'duplicate_slug');
  WHEN check_violation THEN
    RETURN jsonb_build_object('outcome', 'validation_failed', 'detail', SQLERRM);
END;
$$;

CREATE OR REPLACE FUNCTION public.admin_set_brand_active(
  p_actor_user_id UUID,
  p_brand_id UUID,
  p_is_active BOOLEAN,
  p_expected_updated_at TIMESTAMPTZ,
  p_request_id TEXT DEFAULT NULL
)
RETURNS JSONB
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = ''
AS $$
DECLARE
  v_old public.furniture_brands%ROWTYPE;
  v_new public.furniture_brands%ROWTYPE;
  v_published_count INTEGER;
  v_total_count INTEGER;
BEGIN
  IF NOT public.admin_has_permission(p_actor_user_id, 'catalogue.brands.manage') THEN
    RETURN jsonb_build_object('outcome', 'forbidden');
  END IF;

  SELECT * INTO v_old FROM public.furniture_brands WHERE id = p_brand_id FOR UPDATE;
  IF NOT FOUND THEN
    RETURN jsonb_build_object('outcome', 'not_found');
  END IF;

  IF p_expected_updated_at IS NOT NULL AND v_old.updated_at <> p_expected_updated_at THEN
    RETURN jsonb_build_object('outcome', 'conflict');
  END IF;

  SELECT COUNT(*), COUNT(*) FILTER (WHERE publication_status = 'published')
  INTO v_total_count, v_published_count
  FROM public.furniture_products
  WHERE brand_id = p_brand_id;

  IF NOT p_is_active AND v_published_count > 0 THEN
    RETURN jsonb_build_object('outcome', 'published_integrity_violation', 'published_product_count', v_published_count);
  END IF;

  UPDATE public.furniture_brands SET is_active = p_is_active WHERE id = p_brand_id RETURNING * INTO v_new;

  PERFORM public.record_admin_audit_log(
    p_actor_user_id,
    CASE WHEN p_is_active THEN 'catalogue.brand.restore' ELSE 'catalogue.brand.archive' END,
    'furniture_brands', v_new.id::text, p_request_id, 'succeeded',
    jsonb_build_object('is_active', p_is_active, 'product_count', v_total_count),
    CASE WHEN p_is_active THEN 'Restored furniture brand.' ELSE 'Deactivated furniture brand.' END
  );

  RETURN jsonb_build_object('outcome', 'updated', 'brand', pg_catalog.to_jsonb(v_new), 'affected_products', v_total_count);
END;
$$;

-- ---------------------------------------------------------------------------
-- 4. Retailer & Domain Audited RPCs (`catalogue.retailers.manage`)
-- ---------------------------------------------------------------------------
CREATE OR REPLACE FUNCTION public.admin_create_furniture_retailer(
  p_actor_user_id UUID,
  p_name TEXT,
  p_slug TEXT,
  p_description TEXT,
  p_website_url TEXT,
  p_country_code TEXT,
  p_source_reference TEXT,
  p_request_id TEXT DEFAULT NULL
)
RETURNS JSONB
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = ''
AS $$
DECLARE
  v_row public.furniture_retailers%ROWTYPE;
BEGIN
  IF NOT public.admin_has_permission(p_actor_user_id, 'catalogue.retailers.manage') THEN
    RETURN jsonb_build_object('outcome', 'forbidden');
  END IF;

  INSERT INTO public.furniture_retailers (
    name, slug, description, website_url, country_code,
    source_reference, verification_status, approved_hosts, is_active
  )
  VALUES (
    pg_catalog.btrim(p_name),
    pg_catalog.btrim(p_slug),
    NULLIF(pg_catalog.btrim(COALESCE(p_description, '')), ''),
    NULLIF(pg_catalog.btrim(COALESCE(p_website_url, '')), ''),
    NULLIF(pg_catalog.upper(pg_catalog.btrim(COALESCE(p_country_code, ''))), ''),
    NULLIF(pg_catalog.btrim(COALESCE(p_source_reference, '')), ''),
    'unverified',
    ARRAY[]::TEXT[],
    true
  )
  RETURNING * INTO v_row;

  PERFORM public.record_admin_audit_log(
    p_actor_user_id, 'catalogue.retailer.create', 'furniture_retailers', v_row.id::text,
    p_request_id, 'succeeded',
    jsonb_build_object('slug', v_row.slug, 'country_code', v_row.country_code),
    'Created furniture retailer record (unverified; zero approved domains).'
  );

  RETURN jsonb_build_object('outcome', 'created', 'retailer', pg_catalog.to_jsonb(v_row));
EXCEPTION
  WHEN unique_violation THEN
    RETURN jsonb_build_object('outcome', 'duplicate_slug');
  WHEN check_violation THEN
    RETURN jsonb_build_object('outcome', 'validation_failed', 'detail', SQLERRM);
END;
$$;

CREATE OR REPLACE FUNCTION public.admin_update_furniture_retailer(
  p_actor_user_id UUID,
  p_retailer_id UUID,
  p_expected_updated_at TIMESTAMPTZ,
  p_patch_name BOOLEAN, p_name TEXT,
  p_patch_slug BOOLEAN, p_slug TEXT,
  p_patch_description BOOLEAN, p_description TEXT,
  p_patch_website_url BOOLEAN, p_website_url TEXT,
  p_patch_country_code BOOLEAN, p_country_code TEXT,
  p_patch_source_reference BOOLEAN, p_source_reference TEXT,
  p_request_id TEXT DEFAULT NULL
)
RETURNS JSONB
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = ''
AS $$
DECLARE
  v_old public.furniture_retailers%ROWTYPE;
  v_new public.furniture_retailers%ROWTYPE;
BEGIN
  IF NOT public.admin_has_permission(p_actor_user_id, 'catalogue.retailers.manage') THEN
    RETURN jsonb_build_object('outcome', 'forbidden');
  END IF;

  SELECT * INTO v_old FROM public.furniture_retailers WHERE id = p_retailer_id FOR UPDATE;
  IF NOT FOUND THEN
    RETURN jsonb_build_object('outcome', 'not_found');
  END IF;

  IF p_expected_updated_at IS NOT NULL AND v_old.updated_at <> p_expected_updated_at THEN
    RETURN jsonb_build_object('outcome', 'conflict');
  END IF;

  UPDATE public.furniture_retailers
  SET
    name = CASE WHEN p_patch_name THEN pg_catalog.btrim(p_name) ELSE name END,
    slug = CASE WHEN p_patch_slug THEN pg_catalog.btrim(p_slug) ELSE slug END,
    description = CASE WHEN p_patch_description THEN NULLIF(pg_catalog.btrim(COALESCE(p_description, '')), '') ELSE description END,
    website_url = CASE WHEN p_patch_website_url THEN NULLIF(pg_catalog.btrim(COALESCE(p_website_url, '')), '') ELSE website_url END,
    country_code = CASE WHEN p_patch_country_code THEN NULLIF(pg_catalog.upper(pg_catalog.btrim(COALESCE(p_country_code, ''))), '') ELSE country_code END,
    source_reference = CASE WHEN p_patch_source_reference THEN NULLIF(pg_catalog.btrim(COALESCE(p_source_reference, '')), '') ELSE source_reference END
  WHERE id = p_retailer_id
  RETURNING * INTO v_new;

  PERFORM public.record_admin_audit_log(
    p_actor_user_id, 'catalogue.retailer.update', 'furniture_retailers', v_new.id::text,
    p_request_id, 'succeeded',
    jsonb_build_object('slug', v_new.slug, 'is_active', v_new.is_active),
    'Updated furniture retailer metadata.'
  );

  RETURN jsonb_build_object('outcome', 'updated', 'retailer', pg_catalog.to_jsonb(v_new));
EXCEPTION
  WHEN unique_violation THEN
    RETURN jsonb_build_object('outcome', 'duplicate_slug');
  WHEN check_violation THEN
    RETURN jsonb_build_object('outcome', 'validation_failed', 'detail', SQLERRM);
END;
$$;

CREATE OR REPLACE FUNCTION public.admin_set_retailer_active(
  p_actor_user_id UUID,
  p_retailer_id UUID,
  p_is_active BOOLEAN,
  p_expected_updated_at TIMESTAMPTZ,
  p_request_id TEXT DEFAULT NULL
)
RETURNS JSONB
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = ''
AS $$
DECLARE
  v_old public.furniture_retailers%ROWTYPE;
  v_new public.furniture_retailers%ROWTYPE;
  v_offers_count INTEGER;
BEGIN
  IF NOT public.admin_has_permission(p_actor_user_id, 'catalogue.retailers.manage') THEN
    RETURN jsonb_build_object('outcome', 'forbidden');
  END IF;

  SELECT * INTO v_old FROM public.furniture_retailers WHERE id = p_retailer_id FOR UPDATE;
  IF NOT FOUND THEN
    RETURN jsonb_build_object('outcome', 'not_found');
  END IF;

  IF p_expected_updated_at IS NOT NULL AND v_old.updated_at <> p_expected_updated_at THEN
    RETURN jsonb_build_object('outcome', 'conflict');
  END IF;

  SELECT COUNT(*) INTO v_offers_count FROM public.furniture_retailer_offers WHERE retailer_id = p_retailer_id;

  -- Never reactivate offers on restore; preserve historical offer states untouched.
  UPDATE public.furniture_retailers SET is_active = p_is_active WHERE id = p_retailer_id RETURNING * INTO v_new;

  PERFORM public.record_admin_audit_log(
    p_actor_user_id,
    CASE WHEN p_is_active THEN 'catalogue.retailer.restore' ELSE 'catalogue.retailer.archive' END,
    'furniture_retailers', v_new.id::text, p_request_id, 'succeeded',
    jsonb_build_object('is_active', p_is_active, 'offer_count', v_offers_count),
    CASE WHEN p_is_active THEN 'Restored retailer (offers remain in existing states).' ELSE 'Deactivated retailer (active offers excluded from eligibility).' END
  );

  RETURN jsonb_build_object('outcome', 'updated', 'retailer', pg_catalog.to_jsonb(v_new), 'affected_offers', v_offers_count);
END;
$$;

CREATE OR REPLACE FUNCTION public.admin_add_retailer_domain(
  p_actor_user_id UUID,
  p_retailer_id UUID,
  p_hostname TEXT,
  p_allow_subdomains BOOLEAN,
  p_verification_reference TEXT,
  p_request_id TEXT DEFAULT NULL
)
RETURNS JSONB
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = ''
AS $$
DECLARE
  v_row public.furniture_retailer_domains%ROWTYPE;
BEGIN
  IF NOT public.admin_has_permission(p_actor_user_id, 'catalogue.retailers.manage') THEN
    RETURN jsonb_build_object('outcome', 'forbidden');
  END IF;

  PERFORM 1 FROM public.furniture_retailers WHERE id = p_retailer_id;
  IF NOT FOUND THEN
    RETURN jsonb_build_object('outcome', 'not_found');
  END IF;

  INSERT INTO public.furniture_retailer_domains (
    retailer_id, hostname, allow_subdomains, verification_status,
    verification_reference, is_active
  )
  VALUES (
    p_retailer_id,
    pg_catalog.lower(pg_catalog.btrim(p_hostname)),
    COALESCE(p_allow_subdomains, false),
    'pending_review',
    NULLIF(pg_catalog.btrim(COALESCE(p_verification_reference, '')), ''),
    false
  )
  RETURNING * INTO v_row;

  PERFORM public.record_admin_audit_log(
    p_actor_user_id, 'catalogue.retailer.domain_add', 'furniture_retailer_domains', v_row.id::text,
    p_request_id, 'succeeded',
    jsonb_build_object('retailer_id', p_retailer_id, 'hostname', v_row.hostname, 'allow_subdomains', v_row.allow_subdomains),
    'Added retailer destination domain (pending_review, inactive).'
  );

  RETURN jsonb_build_object('outcome', 'created', 'domain', pg_catalog.to_jsonb(v_row));
EXCEPTION
  WHEN unique_violation THEN
    RETURN jsonb_build_object('outcome', 'duplicate_domain');
  WHEN check_violation THEN
    RETURN jsonb_build_object('outcome', 'validation_failed', 'detail', SQLERRM);
END;
$$;

CREATE OR REPLACE FUNCTION public.admin_revoke_retailer_domain(
  p_actor_user_id UUID,
  p_retailer_id UUID,
  p_domain_id UUID,
  p_request_id TEXT DEFAULT NULL
)
RETURNS JSONB
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = ''
AS $$
DECLARE
  v_row public.furniture_retailer_domains%ROWTYPE;
BEGIN
  IF NOT public.admin_has_permission(p_actor_user_id, 'catalogue.retailers.manage') THEN
    RETURN jsonb_build_object('outcome', 'forbidden');
  END IF;

  UPDATE public.furniture_retailer_domains
  SET verification_status = 'revoked', is_active = false, verified_at = NULL
  WHERE id = p_domain_id AND retailer_id = p_retailer_id
  RETURNING * INTO v_row;

  IF NOT FOUND THEN
    RETURN jsonb_build_object('outcome', 'not_found');
  END IF;

  -- Synchronize legacy approved_hosts column to drop revoked hostname.
  UPDATE public.furniture_retailers
  SET approved_hosts = ARRAY(
    SELECT h FROM pg_catalog.unnest(approved_hosts) AS h WHERE h <> v_row.hostname
  )
  WHERE id = p_retailer_id;

  PERFORM public.record_admin_audit_log(
    p_actor_user_id, 'catalogue.retailer.domain_revoke', 'furniture_retailer_domains', v_row.id::text,
    p_request_id, 'succeeded',
    jsonb_build_object('retailer_id', p_retailer_id, 'hostname', v_row.hostname),
    'Revoked retailer destination domain.'
  );

  RETURN jsonb_build_object('outcome', 'revoked', 'domain', pg_catalog.to_jsonb(v_row));
END;
$$;

-- Restrict execution strictly to service_role.
REVOKE ALL ON FUNCTION public.admin_create_furniture_brand(UUID, TEXT, TEXT, TEXT, TEXT, TEXT, TEXT, TEXT) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.admin_create_furniture_brand(UUID, TEXT, TEXT, TEXT, TEXT, TEXT, TEXT, TEXT) TO service_role;

REVOKE ALL ON FUNCTION public.admin_update_furniture_brand(UUID, UUID, TIMESTAMPTZ, BOOLEAN, TEXT, BOOLEAN, TEXT, BOOLEAN, TEXT, BOOLEAN, TEXT, BOOLEAN, TEXT, BOOLEAN, TEXT, TEXT) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.admin_update_furniture_brand(UUID, UUID, TIMESTAMPTZ, BOOLEAN, TEXT, BOOLEAN, TEXT, BOOLEAN, TEXT, BOOLEAN, TEXT, BOOLEAN, TEXT, BOOLEAN, TEXT, TEXT) TO service_role;

REVOKE ALL ON FUNCTION public.admin_set_brand_active(UUID, UUID, BOOLEAN, TIMESTAMPTZ, TEXT) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.admin_set_brand_active(UUID, UUID, BOOLEAN, TIMESTAMPTZ, TEXT) TO service_role;

REVOKE ALL ON FUNCTION public.admin_create_furniture_retailer(UUID, TEXT, TEXT, TEXT, TEXT, TEXT, TEXT, TEXT) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.admin_create_furniture_retailer(UUID, TEXT, TEXT, TEXT, TEXT, TEXT, TEXT, TEXT) TO service_role;

REVOKE ALL ON FUNCTION public.admin_update_furniture_retailer(UUID, UUID, TIMESTAMPTZ, BOOLEAN, TEXT, BOOLEAN, TEXT, BOOLEAN, TEXT, BOOLEAN, TEXT, BOOLEAN, TEXT, BOOLEAN, TEXT, TEXT) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.admin_update_furniture_retailer(UUID, UUID, TIMESTAMPTZ, BOOLEAN, TEXT, BOOLEAN, TEXT, BOOLEAN, TEXT, BOOLEAN, TEXT, BOOLEAN, TEXT, BOOLEAN, TEXT, TEXT) TO service_role;

REVOKE ALL ON FUNCTION public.admin_set_retailer_active(UUID, UUID, BOOLEAN, TIMESTAMPTZ, TEXT) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.admin_set_retailer_active(UUID, UUID, BOOLEAN, TIMESTAMPTZ, TEXT) TO service_role;

REVOKE ALL ON FUNCTION public.admin_add_retailer_domain(UUID, UUID, TEXT, BOOLEAN, TEXT, TEXT) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.admin_add_retailer_domain(UUID, UUID, TEXT, BOOLEAN, TEXT, TEXT) TO service_role;

REVOKE ALL ON FUNCTION public.admin_revoke_retailer_domain(UUID, UUID, UUID, TEXT) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.admin_revoke_retailer_domain(UUID, UUID, UUID, TEXT) TO service_role;
