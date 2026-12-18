-- Ruumivo Furniture Catalogue Architecture & Database Schema Migration (PART 13.1)
-- Forward-only, non-destructive migration designed for PostgreSQL 15+ / Supabase.
--
-- Scope:
--   1. Reusable validation helpers (relative asset paths, safe HTTPS destination URLs).
--   2. Normalized catalogue tables (13 entities):
--        - public.furniture_categories (hierarchical, concurrency-safe cycle prevention)
--        - public.furniture_brands (separate from retailers, provenance kept internal)
--        - public.furniture_retailers (no affiliate keys/secrets; internal host allowlist)
--        - public.furniture_products (draft/published/archived, native PostgreSQL FTS)
--        - public.furniture_product_variants (canonical mm/grams, NULL = unknown, default strategy)
--        - public.furniture_product_images (composite product+variant FK, rights/provenance gate)
--        - public.furniture_attribute_definitions (typed schema + validation_rules)
--        - public.furniture_category_attributes (per-category applicable/required mapping)
--        - public.furniture_product_attribute_values (strictly typed single-column values)
--        - public.furniture_variant_attribute_values (strictly typed single-column values)
--        - public.furniture_product_styles (reuses public.interior_styles)
--        - public.furniture_product_room_types (reuses public.rooms room_type taxonomy)
--        - public.furniture_retailer_offers (NUMERIC prices, ISO currency, freshness timestamps)
--   3. Strict RLS, zero anon/authenticated write grants, column-restricted SELECT grants,
--      and SECURITY INVOKER public views (`public.public_catalogue_*`).
--
-- Boundaries:
--   - Does NOT create public Storage buckets (deferred to PART 13.6).
--   - Does NOT create admin RBAC roles (deferred to PART 13.2; writes stay fail-closed).
--   - Does NOT enable pgvector / pg_trgm or external extensions.
--   - Does NOT seed real products, brands, retailers, prices, or fictional landing page items.

-- ---------------------------------------------------------------------------
-- 1. Validation Helper Functions (locked search_path = '', pure SQL)
-- ---------------------------------------------------------------------------
CREATE OR REPLACE FUNCTION public.is_safe_relative_asset_path(p_path TEXT)
RETURNS BOOLEAN
LANGUAGE sql
IMMUTABLE
SET search_path = ''
AS $$
  SELECT p_path IS NOT NULL
    AND pg_catalog.char_length(pg_catalog.btrim(p_path)) BETWEEN 1 AND 512
    AND p_path = pg_catalog.btrim(p_path)
    AND pg_catalog.strpos(p_path, '..') = 0
    AND pg_catalog.strpos(p_path, '\') = 0
    AND pg_catalog.strpos(p_path, '//') = 0
    AND pg_catalog.left(p_path, 1) <> '/'
    AND p_path !~* '^(https?|data|javascript|file):'
    AND p_path !~ '[[:cntrl:]]';
$$;

COMMENT ON FUNCTION public.is_safe_relative_asset_path(TEXT) IS
  'Validates relative Storage object keys without traversal, schemes, backslashes, or control characters.';

CREATE OR REPLACE FUNCTION public.extract_https_url_host(p_url TEXT)
RETURNS TEXT
LANGUAGE sql
IMMUTABLE
SET search_path = ''
AS $$
  SELECT CASE
    WHEN p_url IS NULL OR p_url !~* '^https://' THEN NULL
    ELSE pg_catalog.lower(
      pg_catalog.split_part(
        pg_catalog.split_part(
          pg_catalog.split_part(
            pg_catalog.regexp_replace(p_url, '^https://', '', 'i'),
            '/',
            1
          ),
          '?',
          1
        ),
        '#',
        1
      )
    )
  END;
$$;

COMMENT ON FUNCTION public.extract_https_url_host(TEXT) IS
  'Extracts the lowercased authority segment (host[:port]) from an HTTPS URL without network access.';

CREATE OR REPLACE FUNCTION public.is_safe_https_url(p_url TEXT)
RETURNS BOOLEAN
LANGUAGE sql
IMMUTABLE
SET search_path = ''
AS $$
  SELECT p_url IS NOT NULL
    AND pg_catalog.char_length(p_url) BETWEEN 12 AND 2048
    AND p_url ~* '^https://'
    AND p_url !~ '[[:space:][:cntrl:]]'
    AND p_url !~ '\\'
    -- Reject embedded userinfo credentials (e.g., https://user:pass@host/)
    AND pg_catalog.strpos(public.extract_https_url_host(p_url), '@') = 0
    -- Reject explicit ports (standard HTTPS 443 implied) and bracketed IPv6 literals
    AND pg_catalog.strpos(public.extract_https_url_host(p_url), ':') = 0
    AND pg_catalog.strpos(public.extract_https_url_host(p_url), '[') = 0
    -- Require valid lowercase DNS hostname with alphabetic TLD (rejects raw IPv4 literals)
    AND public.extract_https_url_host(p_url)
      ~ '^[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?(\.[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?)*\.[a-z]{2,63}$'
    -- Reject loopback and private-network special-use domains
    AND public.extract_https_url_host(p_url)
      !~ '(^|\.)(localhost|local|internal|arpa|home\.arpa)$';
$$;

COMMENT ON FUNCTION public.is_safe_https_url(TEXT) IS
  'Validates safe public HTTPS destination URLs (no userinfo, IP literals, non-standard ports, or internal hosts).';

CREATE OR REPLACE FUNCTION public.are_valid_dns_hosts(p_hosts TEXT[])
RETURNS BOOLEAN
LANGUAGE plpgsql
IMMUTABLE
SET search_path = ''
AS $$
DECLARE
  v_host TEXT;
BEGIN
  IF p_hosts IS NULL THEN
    RETURN false;
  END IF;
  FOREACH v_host IN ARRAY p_hosts LOOP
    IF v_host IS NULL
      OR v_host <> pg_catalog.lower(pg_catalog.btrim(v_host))
      OR v_host !~ '^[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?(\.[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?)*\.[a-z]{2,63}$'
      OR v_host ~ '(^|\.)(localhost|local|internal|arpa|home\.arpa)$'
    THEN
      RETURN false;
    END IF;
  END LOOP;
  RETURN true;
END;
$$;

COMMENT ON FUNCTION public.are_valid_dns_hosts(TEXT[]) IS
  'Validates retailer host allowlist entries as normalized lowercase public DNS hostnames.';

-- ---------------------------------------------------------------------------
-- 2. public.furniture_categories (Hierarchical Taxonomy)
-- ---------------------------------------------------------------------------
CREATE TABLE public.furniture_categories (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  parent_id UUID NULL REFERENCES public.furniture_categories(id) ON DELETE RESTRICT,
  name TEXT NOT NULL,
  slug TEXT NOT NULL UNIQUE,
  description TEXT NULL,
  image_path TEXT NULL,
  sort_order INTEGER NOT NULL DEFAULT 0,
  is_active BOOLEAN NOT NULL DEFAULT true,
  created_at TIMESTAMPTZ NOT NULL DEFAULT pg_catalog.now(),
  updated_at TIMESTAMPTZ NOT NULL DEFAULT pg_catalog.now(),

  CONSTRAINT furniture_categories_no_self_parent CHECK (
    parent_id IS NULL OR parent_id <> id
  ),
  CONSTRAINT furniture_categories_name_valid CHECK (
    pg_catalog.char_length(pg_catalog.btrim(name)) BETWEEN 2 AND 100
    AND name !~ '[[:cntrl:]]'
  ),
  CONSTRAINT furniture_categories_slug_valid CHECK (
    slug ~ '^[a-z0-9]+(-[a-z0-9]+)*$'
    AND pg_catalog.char_length(slug) BETWEEN 2 AND 80
  ),
  CONSTRAINT furniture_categories_description_length CHECK (
    description IS NULL
    OR (pg_catalog.char_length(description) <= 1000 AND description !~ '\x00')
  ),
  CONSTRAINT furniture_categories_image_path_valid CHECK (
    image_path IS NULL OR public.is_safe_relative_asset_path(image_path)
  ),
  CONSTRAINT furniture_categories_sort_order_non_negative CHECK (
    sort_order >= 0
  )
);

COMMENT ON TABLE public.furniture_categories IS
  'Hierarchical furniture category taxonomy. Deletion is restricted while child categories or products exist.';

CREATE INDEX idx_furniture_categories_parent_sort
  ON public.furniture_categories (parent_id, sort_order, name);

CREATE INDEX idx_furniture_categories_active_sort
  ON public.furniture_categories (sort_order, name)
  WHERE is_active = true;

CREATE TRIGGER trg_furniture_categories_set_updated_at
  BEFORE UPDATE ON public.furniture_categories
  FOR EACH ROW
  EXECUTE FUNCTION public.set_updated_at();

-- Serializes concurrent hierarchy changes via transaction-scoped advisory lock to prevent write-skew cycles.
CREATE OR REPLACE FUNCTION public.enforce_furniture_category_no_cycle()
RETURNS TRIGGER
LANGUAGE plpgsql
SET search_path = ''
AS $$
DECLARE
  v_found_cycle BOOLEAN := false;
  v_max_depth INTEGER := 0;
BEGIN
  IF NEW.parent_id IS NULL THEN
    RETURN NEW;
  END IF;

  IF NEW.parent_id = NEW.id THEN
    RAISE EXCEPTION 'Category cannot reference itself as parent.'
      USING ERRCODE = '23514';
  END IF;

  -- Transaction-scoped lock prevents concurrent A->B / B->A cycle creation under MVCC.
  PERFORM pg_catalog.pg_advisory_xact_lock(
    pg_catalog.hashtext('public.furniture_categories.hierarchy')
  );

  WITH RECURSIVE ancestors (cat_id, parent_id, depth) AS (
    SELECT c.id, c.parent_id, 1
    FROM public.furniture_categories AS c
    WHERE c.id = NEW.parent_id
    UNION ALL
    SELECT c.id, c.parent_id, a.depth + 1
    FROM public.furniture_categories AS c
    INNER JOIN ancestors AS a ON c.id = a.parent_id
    WHERE a.depth < 17
  )
  SELECT
    COALESCE(bool_or(ancestors.cat_id = NEW.id), false),
    COALESCE(max(ancestors.depth), 0)
  INTO v_found_cycle, v_max_depth
  FROM ancestors;

  IF v_found_cycle THEN
    RAISE EXCEPTION 'Category hierarchy cycle detected for category %.', NEW.id
      USING ERRCODE = '23514';
  END IF;

  IF v_max_depth >= 16 THEN
    RAISE EXCEPTION 'Category hierarchy exceeds maximum supported depth (16).'
      USING ERRCODE = '23514';
  END IF;

  RETURN NEW;
END;
$$;

CREATE TRIGGER trg_furniture_categories_no_cycle
  BEFORE INSERT OR UPDATE OF parent_id ON public.furniture_categories
  FOR EACH ROW
  EXECUTE FUNCTION public.enforce_furniture_category_no_cycle();

-- ---------------------------------------------------------------------------
-- 3. public.furniture_brands (Manufacturers / Marketed Brands)
-- ---------------------------------------------------------------------------
CREATE TABLE public.furniture_brands (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  name TEXT NOT NULL,
  slug TEXT NOT NULL UNIQUE,
  description TEXT NULL,
  logo_path TEXT NULL,
  website_url TEXT NULL,
  country_code TEXT NULL,
  verification_status TEXT NOT NULL DEFAULT 'unverified',
  source_reference TEXT NULL,
  last_verified_at TIMESTAMPTZ NULL,
  is_active BOOLEAN NOT NULL DEFAULT true,
  created_at TIMESTAMPTZ NOT NULL DEFAULT pg_catalog.now(),
  updated_at TIMESTAMPTZ NOT NULL DEFAULT pg_catalog.now(),

  CONSTRAINT furniture_brands_name_valid CHECK (
    pg_catalog.char_length(pg_catalog.btrim(name)) BETWEEN 2 AND 120
    AND name !~ '[[:cntrl:]]'
  ),
  CONSTRAINT furniture_brands_slug_valid CHECK (
    slug ~ '^[a-z0-9]+(-[a-z0-9]+)*$'
    AND pg_catalog.char_length(slug) BETWEEN 2 AND 80
  ),
  CONSTRAINT furniture_brands_description_length CHECK (
    description IS NULL
    OR (pg_catalog.char_length(description) <= 2000 AND description !~ '\x00')
  ),
  CONSTRAINT furniture_brands_logo_path_valid CHECK (
    logo_path IS NULL OR public.is_safe_relative_asset_path(logo_path)
  ),
  CONSTRAINT furniture_brands_website_url_valid CHECK (
    website_url IS NULL OR public.is_safe_https_url(website_url)
  ),
  CONSTRAINT furniture_brands_country_code_valid CHECK (
    country_code IS NULL OR country_code ~ '^[A-Z]{2}$'
  ),
  CONSTRAINT furniture_brands_verification_status_valid CHECK (
    verification_status IN ('unverified', 'verified', 'disputed')
  ),
  CONSTRAINT furniture_brands_source_ref_length CHECK (
    source_reference IS NULL OR pg_catalog.char_length(source_reference) <= 512
  )
);

COMMENT ON TABLE public.furniture_brands IS
  'Furniture manufacturers or marketed brands (distinct from external retailers/merchants).';
COMMENT ON COLUMN public.furniture_brands.verification_status IS
  'Internal provenance field; excluded from public SELECT grants and public views.';

CREATE INDEX idx_furniture_brands_active_name
  ON public.furniture_brands (name)
  WHERE is_active = true;

CREATE TRIGGER trg_furniture_brands_set_updated_at
  BEFORE UPDATE ON public.furniture_brands
  FOR EACH ROW
  EXECUTE FUNCTION public.set_updated_at();

-- ---------------------------------------------------------------------------
-- 4. public.furniture_retailers (External Merchants — Zero Credentials/Secrets)
-- ---------------------------------------------------------------------------
CREATE TABLE public.furniture_retailers (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  name TEXT NOT NULL,
  slug TEXT NOT NULL UNIQUE,
  website_url TEXT NULL,
  logo_path TEXT NULL,
  country_code TEXT NULL,
  approved_hosts TEXT[] NOT NULL DEFAULT ARRAY[]::TEXT[],
  is_active BOOLEAN NOT NULL DEFAULT true,
  created_at TIMESTAMPTZ NOT NULL DEFAULT pg_catalog.now(),
  updated_at TIMESTAMPTZ NOT NULL DEFAULT pg_catalog.now(),

  CONSTRAINT furniture_retailers_name_valid CHECK (
    pg_catalog.char_length(pg_catalog.btrim(name)) BETWEEN 2 AND 120
    AND name !~ '[[:cntrl:]]'
  ),
  CONSTRAINT furniture_retailers_slug_valid CHECK (
    slug ~ '^[a-z0-9]+(-[a-z0-9]+)*$'
    AND pg_catalog.char_length(slug) BETWEEN 2 AND 80
  ),
  CONSTRAINT furniture_retailers_website_url_valid CHECK (
    website_url IS NULL OR public.is_safe_https_url(website_url)
  ),
  CONSTRAINT furniture_retailers_logo_path_valid CHECK (
    logo_path IS NULL OR public.is_safe_relative_asset_path(logo_path)
  ),
  CONSTRAINT furniture_retailers_country_code_valid CHECK (
    country_code IS NULL OR country_code ~ '^[A-Z]{2}$'
  ),
  CONSTRAINT furniture_retailers_approved_hosts_valid CHECK (
    public.are_valid_dns_hosts(approved_hosts)
  )
);

COMMENT ON TABLE public.furniture_retailers IS
  'External merchants/sellers. Never store affiliate keys, merchant API credentials, or contracts here.';
COMMENT ON COLUMN public.furniture_retailers.approved_hosts IS
  'Internal HTTPS hostname allowlist used to validate outbound offer URLs; excluded from public grants.';

CREATE INDEX idx_furniture_retailers_active_name
  ON public.furniture_retailers (name)
  WHERE is_active = true;

CREATE TRIGGER trg_furniture_retailers_set_updated_at
  BEFORE UPDATE ON public.furniture_retailers
  FOR EACH ROW
  EXECUTE FUNCTION public.set_updated_at();

-- ---------------------------------------------------------------------------
-- 5. public.furniture_products (Canonical Products + Native PostgreSQL FTS)
-- ---------------------------------------------------------------------------
CREATE TABLE public.furniture_products (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  category_id UUID NOT NULL REFERENCES public.furniture_categories(id) ON DELETE RESTRICT,
  brand_id UUID NULL REFERENCES public.furniture_brands(id) ON DELETE RESTRICT,
  name TEXT NOT NULL,
  slug TEXT NOT NULL UNIQUE,
  short_description TEXT NULL,
  description TEXT NULL,
  manufacturer_model_number TEXT NULL,
  publication_status TEXT NOT NULL DEFAULT 'draft',
  spec_source_reference TEXT NULL,
  spec_verification_status TEXT NOT NULL DEFAULT 'unverified',
  last_verified_at TIMESTAMPTZ NULL,
  internal_notes TEXT NULL,
  search_vector TSVECTOR GENERATED ALWAYS AS (
    pg_catalog.setweight(pg_catalog.to_tsvector('english'::pg_catalog.regconfig, COALESCE(name, '')), 'A')
    || pg_catalog.setweight(pg_catalog.to_tsvector('english'::pg_catalog.regconfig, COALESCE(short_description, '')), 'B')
    || pg_catalog.setweight(pg_catalog.to_tsvector('english'::pg_catalog.regconfig, COALESCE(manufacturer_model_number, '')), 'C')
    || pg_catalog.setweight(pg_catalog.to_tsvector('english'::pg_catalog.regconfig, COALESCE(description, '')), 'D')
  ) STORED,
  created_at TIMESTAMPTZ NOT NULL DEFAULT pg_catalog.now(),
  updated_at TIMESTAMPTZ NOT NULL DEFAULT pg_catalog.now(),
  published_at TIMESTAMPTZ NULL,
  archived_at TIMESTAMPTZ NULL,

  CONSTRAINT furniture_products_name_valid CHECK (
    pg_catalog.char_length(pg_catalog.btrim(name)) BETWEEN 2 AND 180
    AND name !~ '[[:cntrl:]]'
  ),
  CONSTRAINT furniture_products_slug_valid CHECK (
    slug ~ '^[a-z0-9]+(-[a-z0-9]+)*$'
    AND pg_catalog.char_length(slug) BETWEEN 2 AND 120
  ),
  CONSTRAINT furniture_products_short_desc_length CHECK (
    short_description IS NULL
    OR (pg_catalog.char_length(short_description) <= 320 AND short_description !~ '\x00')
  ),
  CONSTRAINT furniture_products_description_length CHECK (
    description IS NULL
    OR (pg_catalog.char_length(description) <= 5000 AND description !~ '\x00')
  ),
  CONSTRAINT furniture_products_model_number_valid CHECK (
    manufacturer_model_number IS NULL
    OR (
      pg_catalog.char_length(pg_catalog.btrim(manufacturer_model_number)) BETWEEN 1 AND 120
      AND manufacturer_model_number !~ '[[:cntrl:]]'
    )
  ),
  CONSTRAINT furniture_products_publication_status_valid CHECK (
    publication_status IN ('draft', 'published', 'archived')
  ),
  CONSTRAINT furniture_products_published_timestamp CHECK (
    publication_status <> 'published' OR published_at IS NOT NULL
  ),
  CONSTRAINT furniture_products_archived_timestamp CHECK (
    publication_status <> 'archived' OR archived_at IS NOT NULL
  ),
  CONSTRAINT furniture_products_draft_not_archived CHECK (
    publication_status <> 'draft' OR archived_at IS NULL
  ),
  CONSTRAINT furniture_products_spec_verification_valid CHECK (
    spec_verification_status IN ('unverified', 'verified', 'disputed')
  ),
  CONSTRAINT furniture_products_source_ref_length CHECK (
    spec_source_reference IS NULL OR pg_catalog.char_length(spec_source_reference) <= 512
  ),
  CONSTRAINT furniture_products_internal_notes_length CHECK (
    internal_notes IS NULL OR pg_catalog.char_length(internal_notes) <= 2000
  )
);

COMMENT ON TABLE public.furniture_products IS
  'Canonical furniture products. Publication lifecycle is independent from external retailer availability.';
COMMENT ON COLUMN public.furniture_products.internal_notes IS
  'Internal administrative/curation notes; excluded from public SELECT grants and public views.';

CREATE INDEX idx_furniture_products_pub_category_created
  ON public.furniture_products (category_id, created_at DESC)
  WHERE publication_status = 'published';

CREATE INDEX idx_furniture_products_pub_brand_created
  ON public.furniture_products (brand_id, created_at DESC)
  WHERE publication_status = 'published' AND brand_id IS NOT NULL;

CREATE INDEX idx_furniture_products_status_updated
  ON public.furniture_products (publication_status, updated_at DESC);

CREATE INDEX idx_furniture_products_search_vector
  ON public.furniture_products USING GIN (search_vector)
  WHERE publication_status = 'published';

CREATE TRIGGER trg_furniture_products_set_updated_at
  BEFORE UPDATE ON public.furniture_products
  FOR EACH ROW
  EXECUTE FUNCTION public.set_updated_at();

-- ---------------------------------------------------------------------------
-- 6. public.furniture_product_variants (mm / grams; NULL = unknown, never 0)
-- ---------------------------------------------------------------------------
CREATE TABLE public.furniture_product_variants (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  product_id UUID NOT NULL REFERENCES public.furniture_products(id) ON DELETE RESTRICT,
  sku TEXT NOT NULL UNIQUE,
  variant_name TEXT NOT NULL,
  is_default BOOLEAN NOT NULL DEFAULT false,
  manufacturer_variant_identifier TEXT NULL,
  color_name TEXT NULL,
  color_hex TEXT NULL,
  width_mm INTEGER NULL,
  depth_mm INTEGER NULL,
  height_mm INTEGER NULL,
  weight_grams INTEGER NULL,
  is_active BOOLEAN NOT NULL DEFAULT true,
  created_at TIMESTAMPTZ NOT NULL DEFAULT pg_catalog.now(),
  updated_at TIMESTAMPTZ NOT NULL DEFAULT pg_catalog.now(),

  -- Enables composite FK enforcement from images so variant_id always belongs to product_id.
  CONSTRAINT uq_furniture_variants_id_product UNIQUE (id, product_id),
  CONSTRAINT furniture_variants_sku_valid CHECK (
    sku ~ '^[A-Za-z0-9][A-Za-z0-9._:/-]{1,99}$'
  ),
  CONSTRAINT furniture_variants_name_valid CHECK (
    pg_catalog.char_length(pg_catalog.btrim(variant_name)) BETWEEN 1 AND 180
    AND variant_name !~ '[[:cntrl:]]'
  ),
  CONSTRAINT furniture_variants_mfg_id_valid CHECK (
    manufacturer_variant_identifier IS NULL
    OR (
      pg_catalog.char_length(pg_catalog.btrim(manufacturer_variant_identifier)) BETWEEN 1 AND 120
      AND manufacturer_variant_identifier !~ '[[:cntrl:]]'
    )
  ),
  CONSTRAINT furniture_variants_color_name_valid CHECK (
    color_name IS NULL
    OR (
      pg_catalog.char_length(pg_catalog.btrim(color_name)) BETWEEN 1 AND 80
      AND color_name !~ '[[:cntrl:]]'
    )
  ),
  CONSTRAINT furniture_variants_color_hex_valid CHECK (
    color_hex IS NULL OR color_hex ~ '^#[0-9A-Fa-f]{6}$'
  ),
  CONSTRAINT furniture_variants_width_mm_positive CHECK (
    width_mm IS NULL OR width_mm BETWEEN 1 AND 50000
  ),
  CONSTRAINT furniture_variants_depth_mm_positive CHECK (
    depth_mm IS NULL OR depth_mm BETWEEN 1 AND 50000
  ),
  CONSTRAINT furniture_variants_height_mm_positive CHECK (
    height_mm IS NULL OR height_mm BETWEEN 1 AND 50000
  ),
  CONSTRAINT furniture_variants_weight_grams_positive CHECK (
    weight_grams IS NULL OR weight_grams BETWEEN 1 AND 5000000
  )
);

COMMENT ON TABLE public.furniture_product_variants IS
  'Concrete product configurations (color, material, size, finish, upholstery). Unknown measurements stay NULL (never 0).';

CREATE UNIQUE INDEX uq_furniture_variants_one_default_active
  ON public.furniture_product_variants (product_id)
  WHERE is_default = true AND is_active = true;

CREATE INDEX idx_furniture_variants_product_active
  ON public.furniture_product_variants (product_id, is_default DESC, variant_name)
  WHERE is_active = true;

CREATE INDEX idx_furniture_variants_color_name_active
  ON public.furniture_product_variants (pg_catalog.lower(color_name))
  WHERE is_active = true AND color_name IS NOT NULL;

CREATE TRIGGER trg_furniture_product_variants_set_updated_at
  BEFORE UPDATE ON public.furniture_product_variants
  FOR EACH ROW
  EXECUTE FUNCTION public.set_updated_at();

-- ---------------------------------------------------------------------------
-- 7. public.furniture_product_images (Provenance & Rights-Gated Metadata)
-- ---------------------------------------------------------------------------
CREATE TABLE public.furniture_product_images (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  product_id UUID NOT NULL REFERENCES public.furniture_products(id) ON DELETE CASCADE,
  variant_id UUID NULL,
  storage_path TEXT NOT NULL,
  alt_text TEXT NOT NULL,
  image_role TEXT NOT NULL,
  sort_order INTEGER NOT NULL DEFAULT 0,
  width INTEGER NULL,
  height INTEGER NULL,
  content_type TEXT NULL,
  rights_status TEXT NOT NULL DEFAULT 'pending_verification',
  source_reference TEXT NULL,
  is_public_eligible BOOLEAN NOT NULL DEFAULT false,
  created_at TIMESTAMPTZ NOT NULL DEFAULT pg_catalog.now(),
  updated_at TIMESTAMPTZ NOT NULL DEFAULT pg_catalog.now(),

  -- Prevents attaching a variant belonging to a different canonical product.
  CONSTRAINT fk_furniture_images_variant_product
    FOREIGN KEY (variant_id, product_id)
    REFERENCES public.furniture_product_variants(id, product_id)
    ON DELETE CASCADE,
  CONSTRAINT furniture_images_storage_path_valid CHECK (
    public.is_safe_relative_asset_path(storage_path)
  ),
  CONSTRAINT furniture_images_alt_text_valid CHECK (
    pg_catalog.char_length(pg_catalog.btrim(alt_text)) BETWEEN 2 AND 280
    AND alt_text !~ '[[:cntrl:]]'
  ),
  CONSTRAINT furniture_images_role_valid CHECK (
    image_role IN ('primary', 'gallery', 'detail', 'lifestyle', 'dimension_reference')
  ),
  CONSTRAINT furniture_images_sort_order_non_negative CHECK (
    sort_order >= 0
  ),
  CONSTRAINT furniture_images_width_positive CHECK (
    width IS NULL OR width BETWEEN 1 AND 20000
  ),
  CONSTRAINT furniture_images_height_positive CHECK (
    height IS NULL OR height BETWEEN 1 AND 20000
  ),
  CONSTRAINT furniture_images_content_type_valid CHECK (
    content_type IS NULL OR content_type IN ('image/jpeg', 'image/png', 'image/webp')
  ),
  CONSTRAINT furniture_images_rights_status_valid CHECK (
    rights_status IN (
      'pending_verification',
      'licensed',
      'manufacturer_authorized',
      'owned',
      'restricted',
      'rejected'
    )
  ),
  CONSTRAINT furniture_images_public_requires_rights CHECK (
    NOT is_public_eligible
    OR rights_status IN ('licensed', 'manufacturer_authorized', 'owned')
  ),
  CONSTRAINT furniture_images_source_ref_length CHECK (
    source_reference IS NULL OR pg_catalog.char_length(source_reference) <= 512
  )
);

COMMENT ON TABLE public.furniture_product_images IS
  'Catalogue media metadata only. Storage bucket creation and binary upload/delivery belong to PART 13.6.';
COMMENT ON COLUMN public.furniture_product_images.rights_status IS
  'Internal rights gate; only licensed, manufacturer_authorized, or owned images may set is_public_eligible = true.';

CREATE UNIQUE INDEX uq_furniture_images_primary_product
  ON public.furniture_product_images (product_id)
  WHERE image_role = 'primary' AND variant_id IS NULL;

CREATE UNIQUE INDEX uq_furniture_images_primary_variant
  ON public.furniture_product_images (product_id, variant_id)
  WHERE image_role = 'primary' AND variant_id IS NOT NULL;

CREATE INDEX idx_furniture_images_product_sort
  ON public.furniture_product_images (product_id, variant_id, sort_order)
  WHERE is_public_eligible = true;

CREATE TRIGGER trg_furniture_product_images_set_updated_at
  BEFORE UPDATE ON public.furniture_product_images
  FOR EACH ROW
  EXECUTE FUNCTION public.set_updated_at();

-- ---------------------------------------------------------------------------
-- 8. Controlled Attribute Definitions & Category Mapping
-- ---------------------------------------------------------------------------
CREATE TABLE public.furniture_attribute_definitions (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  code TEXT NOT NULL UNIQUE,
  name TEXT NOT NULL,
  description TEXT NULL,
  data_type TEXT NOT NULL,
  unit TEXT NULL,
  scope TEXT NOT NULL DEFAULT 'both',
  allowed_options TEXT[] NULL,
  validation_rules JSONB NOT NULL DEFAULT '{}'::jsonb,
  is_filterable BOOLEAN NOT NULL DEFAULT false,
  is_active BOOLEAN NOT NULL DEFAULT true,
  sort_order INTEGER NOT NULL DEFAULT 0,
  created_at TIMESTAMPTZ NOT NULL DEFAULT pg_catalog.now(),
  updated_at TIMESTAMPTZ NOT NULL DEFAULT pg_catalog.now(),

  CONSTRAINT furniture_attr_defs_code_valid CHECK (
    code ~ '^[a-z][a-z0-9_]{1,63}$'
  ),
  CONSTRAINT furniture_attr_defs_name_valid CHECK (
    pg_catalog.char_length(pg_catalog.btrim(name)) BETWEEN 2 AND 100
    AND name !~ '[[:cntrl:]]'
  ),
  CONSTRAINT furniture_attr_defs_desc_length CHECK (
    description IS NULL OR pg_catalog.char_length(description) <= 500
  ),
  CONSTRAINT furniture_attr_defs_data_type_valid CHECK (
    data_type IN ('text', 'integer', 'decimal', 'boolean', 'enum', 'multi_enum')
  ),
  CONSTRAINT furniture_attr_defs_unit_length CHECK (
    unit IS NULL OR pg_catalog.char_length(pg_catalog.btrim(unit)) BETWEEN 1 AND 32
  ),
  CONSTRAINT furniture_attr_defs_scope_valid CHECK (
    scope IN ('product', 'variant', 'both')
  ),
  CONSTRAINT furniture_attr_defs_options_match_type CHECK (
    (
      data_type IN ('enum', 'multi_enum')
      AND allowed_options IS NOT NULL
      AND pg_catalog.cardinality(allowed_options) >= 1
    )
    OR (
      data_type NOT IN ('enum', 'multi_enum')
      AND allowed_options IS NULL
    )
  ),
  CONSTRAINT furniture_attr_defs_validation_rules_safe CHECK (
    pg_catalog.jsonb_typeof(validation_rules) = 'object'
    AND NOT public.jsonb_has_disallowed_persistence_content(validation_rules)
  ),
  CONSTRAINT furniture_attr_defs_sort_order_non_negative CHECK (
    sort_order >= 0
  )
);

CREATE TRIGGER trg_furniture_attribute_definitions_set_updated_at
  BEFORE UPDATE ON public.furniture_attribute_definitions
  FOR EACH ROW
  EXECUTE FUNCTION public.set_updated_at();

CREATE TABLE public.furniture_category_attributes (
  category_id UUID NOT NULL REFERENCES public.furniture_categories(id) ON DELETE CASCADE,
  attribute_id UUID NOT NULL REFERENCES public.furniture_attribute_definitions(id) ON DELETE RESTRICT,
  is_required BOOLEAN NOT NULL DEFAULT false,
  sort_order INTEGER NOT NULL DEFAULT 0 CHECK (sort_order >= 0),
  created_at TIMESTAMPTZ NOT NULL DEFAULT pg_catalog.now(),
  PRIMARY KEY (category_id, attribute_id)
);

-- ---------------------------------------------------------------------------
-- 9. Typed Product-Level & Variant-Level Attribute Values
-- ---------------------------------------------------------------------------
CREATE TABLE public.furniture_product_attribute_values (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  product_id UUID NOT NULL REFERENCES public.furniture_products(id) ON DELETE CASCADE,
  attribute_id UUID NOT NULL REFERENCES public.furniture_attribute_definitions(id) ON DELETE RESTRICT,
  value_text TEXT NULL CHECK (value_text IS NULL OR (pg_catalog.char_length(value_text) <= 1000 AND value_text !~ '\x00')),
  value_integer BIGINT NULL,
  value_decimal NUMERIC(18, 4) NULL,
  value_boolean BOOLEAN NULL,
  value_enum TEXT NULL,
  value_multi_enum TEXT[] NULL,
  created_at TIMESTAMPTZ NOT NULL DEFAULT pg_catalog.now(),
  updated_at TIMESTAMPTZ NOT NULL DEFAULT pg_catalog.now(),

  CONSTRAINT uq_furniture_prod_attr_val UNIQUE (product_id, attribute_id),
  CONSTRAINT furniture_prod_attr_exactly_one_value CHECK (
    pg_catalog.num_nonnulls(
      value_text,
      value_integer,
      value_decimal,
      value_boolean,
      value_enum,
      value_multi_enum
    ) = 1
  )
);

CREATE INDEX idx_furniture_prod_attr_lookup_text
  ON public.furniture_product_attribute_values (attribute_id, pg_catalog.lower(value_text))
  WHERE value_text IS NOT NULL;

CREATE INDEX idx_furniture_prod_attr_lookup_enum
  ON public.furniture_product_attribute_values (attribute_id, value_enum)
  WHERE value_enum IS NOT NULL;

CREATE INDEX idx_furniture_prod_attr_lookup_multi_enum
  ON public.furniture_product_attribute_values USING GIN (value_multi_enum)
  WHERE value_multi_enum IS NOT NULL;

CREATE TRIGGER trg_furniture_product_attr_values_set_updated_at
  BEFORE UPDATE ON public.furniture_product_attribute_values
  FOR EACH ROW
  EXECUTE FUNCTION public.set_updated_at();

CREATE TABLE public.furniture_variant_attribute_values (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  variant_id UUID NOT NULL REFERENCES public.furniture_product_variants(id) ON DELETE CASCADE,
  attribute_id UUID NOT NULL REFERENCES public.furniture_attribute_definitions(id) ON DELETE RESTRICT,
  value_text TEXT NULL CHECK (value_text IS NULL OR (pg_catalog.char_length(value_text) <= 1000 AND value_text !~ '\x00')),
  value_integer BIGINT NULL,
  value_decimal NUMERIC(18, 4) NULL,
  value_boolean BOOLEAN NULL,
  value_enum TEXT NULL,
  value_multi_enum TEXT[] NULL,
  created_at TIMESTAMPTZ NOT NULL DEFAULT pg_catalog.now(),
  updated_at TIMESTAMPTZ NOT NULL DEFAULT pg_catalog.now(),

  CONSTRAINT uq_furniture_var_attr_val UNIQUE (variant_id, attribute_id),
  CONSTRAINT furniture_var_attr_exactly_one_value CHECK (
    pg_catalog.num_nonnulls(
      value_text,
      value_integer,
      value_decimal,
      value_boolean,
      value_enum,
      value_multi_enum
    ) = 1
  )
);

CREATE INDEX idx_furniture_var_attr_lookup_text
  ON public.furniture_variant_attribute_values (attribute_id, pg_catalog.lower(value_text))
  WHERE value_text IS NOT NULL;

CREATE INDEX idx_furniture_var_attr_lookup_enum
  ON public.furniture_variant_attribute_values (attribute_id, value_enum)
  WHERE value_enum IS NOT NULL;

CREATE INDEX idx_furniture_var_attr_lookup_multi_enum
  ON public.furniture_variant_attribute_values USING GIN (value_multi_enum)
  WHERE value_multi_enum IS NOT NULL;

CREATE TRIGGER trg_furniture_variant_attr_values_set_updated_at
  BEFORE UPDATE ON public.furniture_variant_attribute_values
  FOR EACH ROW
  EXECUTE FUNCTION public.set_updated_at();

-- Enforces attribute data_type, scope ('product'/'variant'/'both'), allowed_options, and numeric/text rules.
CREATE OR REPLACE FUNCTION public.enforce_furniture_attribute_value_integrity()
RETURNS TRIGGER
LANGUAGE plpgsql
SET search_path = ''
AS $$
DECLARE
  v_target_scope TEXT := TG_ARGV[0];
  v_def public.furniture_attribute_definitions%ROWTYPE;
  v_opt TEXT;
  v_seen TEXT[] := ARRAY[]::TEXT[];
  v_min NUMERIC;
  v_max NUMERIC;
  v_max_len INTEGER;
BEGIN
  SELECT * INTO v_def
  FROM public.furniture_attribute_definitions AS d
  WHERE d.id = NEW.attribute_id;

  IF NOT FOUND THEN
    RAISE EXCEPTION 'Unknown furniture attribute definition %.', NEW.attribute_id
      USING ERRCODE = '23503';
  END IF;

  IF NOT v_def.is_active THEN
    RAISE EXCEPTION 'Attribute definition % is inactive.', v_def.code
      USING ERRCODE = '23514';
  END IF;

  IF v_def.scope <> 'both' AND v_def.scope <> v_target_scope THEN
    RAISE EXCEPTION 'Attribute % cannot be assigned at % scope (allowed: %).',
      v_def.code, v_target_scope, v_def.scope
      USING ERRCODE = '23514';
  END IF;

  CASE v_def.data_type
    WHEN 'text' THEN
      IF NEW.value_text IS NULL OR pg_catalog.char_length(pg_catalog.btrim(NEW.value_text)) = 0 THEN
        RAISE EXCEPTION 'Attribute % requires non-blank value_text.', v_def.code USING ERRCODE = '23514';
      END IF;
      IF v_def.validation_rules ? 'max_length' THEN
        v_max_len := (v_def.validation_rules ->> 'max_length')::integer;
        IF pg_catalog.char_length(NEW.value_text) > v_max_len THEN
          RAISE EXCEPTION 'Attribute % exceeds max_length %.', v_def.code, v_max_len USING ERRCODE = '23514';
        END IF;
      END IF;
    WHEN 'integer' THEN
      IF NEW.value_integer IS NULL THEN
        RAISE EXCEPTION 'Attribute % requires value_integer.', v_def.code USING ERRCODE = '23514';
      END IF;
      IF v_def.validation_rules ? 'min' AND NEW.value_integer < (v_def.validation_rules ->> 'min')::numeric THEN
        RAISE EXCEPTION 'Attribute % is below minimum.', v_def.code USING ERRCODE = '23514';
      END IF;
      IF v_def.validation_rules ? 'max' AND NEW.value_integer > (v_def.validation_rules ->> 'max')::numeric THEN
        RAISE EXCEPTION 'Attribute % exceeds maximum.', v_def.code USING ERRCODE = '23514';
      END IF;
    WHEN 'decimal' THEN
      IF NEW.value_decimal IS NULL THEN
        RAISE EXCEPTION 'Attribute % requires value_decimal.', v_def.code USING ERRCODE = '23514';
      END IF;
      IF v_def.validation_rules ? 'min' THEN
        v_min := (v_def.validation_rules ->> 'min')::numeric;
        IF NEW.value_decimal < v_min THEN
          RAISE EXCEPTION 'Attribute % is below minimum.', v_def.code USING ERRCODE = '23514';
        END IF;
      END IF;
      IF v_def.validation_rules ? 'max' THEN
        v_max := (v_def.validation_rules ->> 'max')::numeric;
        IF NEW.value_decimal > v_max THEN
          RAISE EXCEPTION 'Attribute % exceeds maximum.', v_def.code USING ERRCODE = '23514';
        END IF;
      END IF;
    WHEN 'boolean' THEN
      IF NEW.value_boolean IS NULL THEN
        RAISE EXCEPTION 'Attribute % requires value_boolean.', v_def.code USING ERRCODE = '23514';
      END IF;
    WHEN 'enum' THEN
      IF NEW.value_enum IS NULL OR NOT (NEW.value_enum = ANY (v_def.allowed_options)) THEN
        RAISE EXCEPTION 'Attribute % value is not in allowed_options.', v_def.code USING ERRCODE = '23514';
      END IF;
    WHEN 'multi_enum' THEN
      IF NEW.value_multi_enum IS NULL OR pg_catalog.cardinality(NEW.value_multi_enum) = 0 THEN
        RAISE EXCEPTION 'Attribute % requires non-empty value_multi_enum.', v_def.code USING ERRCODE = '23514';
      END IF;
      FOREACH v_opt IN ARRAY NEW.value_multi_enum LOOP
        IF v_opt IS NULL OR NOT (v_opt = ANY (v_def.allowed_options)) THEN
          RAISE EXCEPTION 'Attribute % contains disallowed option.', v_def.code USING ERRCODE = '23514';
        END IF;
        IF v_opt = ANY (v_seen) THEN
          RAISE EXCEPTION 'Attribute % contains duplicate option.', v_def.code USING ERRCODE = '23514';
        END IF;
        v_seen := pg_catalog.array_append(v_seen, v_opt);
      END LOOP;
  END CASE;

  RETURN NEW;
END;
$$;

CREATE TRIGGER trg_furniture_prod_attr_validate
  BEFORE INSERT OR UPDATE ON public.furniture_product_attribute_values
  FOR EACH ROW
  EXECUTE FUNCTION public.enforce_furniture_attribute_value_integrity('product');

CREATE TRIGGER trg_furniture_var_attr_validate
  BEFORE INSERT OR UPDATE ON public.furniture_variant_attribute_values
  FOR EACH ROW
  EXECUTE FUNCTION public.enforce_furniture_attribute_value_integrity('variant');

-- ---------------------------------------------------------------------------
-- 10. Product Style & Room Compatibility (Reuses Existing Taxonomies)
-- ---------------------------------------------------------------------------
CREATE TABLE public.furniture_product_styles (
  product_id UUID NOT NULL REFERENCES public.furniture_products(id) ON DELETE CASCADE,
  style_id UUID NOT NULL REFERENCES public.interior_styles(id) ON DELETE RESTRICT,
  source_type TEXT NOT NULL DEFAULT 'manual_curated',
  created_at TIMESTAMPTZ NOT NULL DEFAULT pg_catalog.now(),
  PRIMARY KEY (product_id, style_id),

  CONSTRAINT furniture_product_styles_source_valid CHECK (
    source_type IN ('manual_curated', 'manufacturer_spec', 'import_review')
  )
);

CREATE INDEX idx_furniture_product_styles_style_id
  ON public.furniture_product_styles (style_id, product_id);

COMMENT ON TABLE public.furniture_product_styles IS
  'Many-to-many catalogue classification reusing public.interior_styles (not AI matching scores).';

CREATE TABLE public.furniture_product_room_types (
  product_id UUID NOT NULL REFERENCES public.furniture_products(id) ON DELETE CASCADE,
  room_type TEXT NOT NULL,
  source_type TEXT NOT NULL DEFAULT 'manual_curated',
  created_at TIMESTAMPTZ NOT NULL DEFAULT pg_catalog.now(),
  PRIMARY KEY (product_id, room_type),

  -- Matches canonical rooms_room_type_valid taxonomy in 20261210000100_initial_schema.sql.
  CONSTRAINT furniture_product_room_types_valid CHECK (
    room_type IN (
      'living_room',
      'bedroom',
      'kitchen',
      'dining_room',
      'home_office',
      'bathroom',
      'balcony',
      'other'
    )
  ),
  CONSTRAINT furniture_product_room_types_source_valid CHECK (
    source_type IN ('manual_curated', 'manufacturer_spec', 'import_review')
  )
);

CREATE INDEX idx_furniture_product_room_types_lookup
  ON public.furniture_product_room_types (room_type, product_id);

COMMENT ON TABLE public.furniture_product_room_types IS
  'Many-to-many room compatibility reusing canonical public.rooms room_type identifiers.';

-- ---------------------------------------------------------------------------
-- 11. public.furniture_retailer_offers (Listings, Prices, Availability & Freshness)
-- ---------------------------------------------------------------------------
CREATE TABLE public.furniture_retailer_offers (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  variant_id UUID NOT NULL REFERENCES public.furniture_product_variants(id) ON DELETE RESTRICT,
  retailer_id UUID NOT NULL REFERENCES public.furniture_retailers(id) ON DELETE RESTRICT,
  external_product_identifier TEXT NOT NULL,
  product_url TEXT NOT NULL,
  currency TEXT NOT NULL DEFAULT 'INR',
  current_price NUMERIC(14, 2) NULL,
  reference_price NUMERIC(14, 2) NULL,
  reference_price_type TEXT NULL,
  tax_included BOOLEAN NULL,
  delivery_included BOOLEAN NULL,
  installation_included BOOLEAN NULL,
  availability_status TEXT NOT NULL DEFAULT 'unknown',
  offer_status TEXT NOT NULL DEFAULT 'inactive',
  price_observed_at TIMESTAMPTZ NULL,
  availability_observed_at TIMESTAMPTZ NULL,
  price_source_reference TEXT NULL,
  availability_source_reference TEXT NULL,
  last_verified_at TIMESTAMPTZ NULL,
  created_at TIMESTAMPTZ NOT NULL DEFAULT pg_catalog.now(),
  updated_at TIMESTAMPTZ NOT NULL DEFAULT pg_catalog.now(),

  CONSTRAINT uq_furniture_offers_retailer_listing UNIQUE (retailer_id, external_product_identifier),
  CONSTRAINT furniture_offers_ext_id_valid CHECK (
    pg_catalog.char_length(pg_catalog.btrim(external_product_identifier)) BETWEEN 1 AND 200
    AND external_product_identifier !~ '[[:cntrl:]]'
  ),
  CONSTRAINT furniture_offers_url_valid CHECK (
    public.is_safe_https_url(product_url)
  ),
  CONSTRAINT furniture_offers_currency_valid CHECK (
    currency ~ '^[A-Z]{3}$'
  ),
  CONSTRAINT furniture_offers_current_price_non_neg CHECK (
    current_price IS NULL OR current_price >= 0
  ),
  CONSTRAINT furniture_offers_reference_price_non_neg CHECK (
    reference_price IS NULL OR reference_price >= 0
  ),
  CONSTRAINT furniture_offers_ref_type_valid CHECK (
    reference_price_type IS NULL
    OR reference_price_type IN ('unverified', 'mrp_verified', 'list_price_verified')
  ),
  CONSTRAINT furniture_offers_ref_type_requires_price CHECK (
    reference_price_type IS NULL OR reference_price IS NOT NULL
  ),
  CONSTRAINT furniture_offers_price_requires_observed_at CHECK (
    current_price IS NULL OR price_observed_at IS NOT NULL
  ),
  CONSTRAINT furniture_offers_availability_valid CHECK (
    availability_status IN ('in_stock', 'out_of_stock', 'preorder', 'unknown')
  ),
  CONSTRAINT furniture_offers_status_valid CHECK (
    offer_status IN ('active', 'inactive', 'expired')
  ),
  CONSTRAINT furniture_offers_price_src_length CHECK (
    price_source_reference IS NULL OR pg_catalog.char_length(price_source_reference) <= 512
  ),
  CONSTRAINT furniture_offers_avail_src_length CHECK (
    availability_source_reference IS NULL OR pg_catalog.char_length(availability_source_reference) <= 512
  )
);

COMMENT ON TABLE public.furniture_retailer_offers IS
  'External merchant listings (never Ruumivo-owned inventory). Observation timestamps enable stale-price detection.';
COMMENT ON COLUMN public.furniture_retailer_offers.reference_price_type IS
  'Prevents representing unverified reference_price values as MRP or verified discounts.';

CREATE INDEX idx_furniture_offers_variant_active_price
  ON public.furniture_retailer_offers (variant_id, currency, current_price ASC NULLS LAST)
  WHERE offer_status = 'active';

CREATE INDEX idx_furniture_offers_retailer_status
  ON public.furniture_retailer_offers (retailer_id, offer_status, availability_status);

CREATE INDEX idx_furniture_offers_active_freshness
  ON public.furniture_retailer_offers (price_observed_at ASC NULLS FIRST, availability_observed_at ASC NULLS FIRST)
  WHERE offer_status = 'active';

CREATE TRIGGER trg_furniture_retailer_offers_set_updated_at
  BEFORE UPDATE ON public.furniture_retailer_offers
  FOR EACH ROW
  EXECUTE FUNCTION public.set_updated_at();

-- Validates active offer URL hostname against the owning retailer's approved_hosts allowlist.
CREATE OR REPLACE FUNCTION public.enforce_furniture_offer_url_host()
RETURNS TRIGGER
LANGUAGE plpgsql
SET search_path = ''
AS $$
DECLARE
  v_hosts TEXT[];
  v_host TEXT;
  v_allowed TEXT;
  v_matched BOOLEAN := false;
BEGIN
  SELECT r.approved_hosts INTO v_hosts
  FROM public.furniture_retailers AS r
  WHERE r.id = NEW.retailer_id;

  IF v_hosts IS NULL THEN
    RAISE EXCEPTION 'Retailer % not found for offer destination check.', NEW.retailer_id
      USING ERRCODE = '23503';
  END IF;

  v_host := public.extract_https_url_host(NEW.product_url);
  IF v_host IS NULL OR NOT public.is_safe_https_url(NEW.product_url) THEN
    RAISE EXCEPTION 'Offer URL failed HTTPS destination safety validation.'
      USING ERRCODE = '23514';
  END IF;

  IF NEW.offer_status = 'active' THEN
    IF pg_catalog.cardinality(v_hosts) = 0 THEN
      RAISE EXCEPTION 'Cannot activate offer when retailer % has no approved_hosts configured.', NEW.retailer_id
        USING ERRCODE = '23514';
    END IF;
    FOREACH v_allowed IN ARRAY v_hosts LOOP
      IF v_host = v_allowed
        OR pg_catalog.right(v_host, pg_catalog.char_length(v_allowed) + 1) = '.' || v_allowed
      THEN
        v_matched := true;
        EXIT;
      END IF;
    END LOOP;
    IF NOT v_matched THEN
      RAISE EXCEPTION 'Offer destination host % is not permitted for retailer %.', v_host, NEW.retailer_id
        USING ERRCODE = '23514';
    END IF;
  END IF;

  RETURN NEW;
END;
$$;

CREATE TRIGGER trg_furniture_offers_url_host
  BEFORE INSERT OR UPDATE OF retailer_id, product_url, offer_status ON public.furniture_retailer_offers
  FOR EACH ROW
  EXECUTE FUNCTION public.enforce_furniture_offer_url_host();

-- ---------------------------------------------------------------------------
-- 12. Row Level Security, Least-Privilege Column Grants & Public Views
-- ---------------------------------------------------------------------------
ALTER TABLE public.furniture_categories ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.furniture_brands ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.furniture_retailers ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.furniture_products ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.furniture_product_variants ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.furniture_product_images ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.furniture_attribute_definitions ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.furniture_category_attributes ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.furniture_product_attribute_values ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.furniture_variant_attribute_values ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.furniture_product_styles ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.furniture_product_room_types ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.furniture_retailer_offers ENABLE ROW LEVEL SECURITY;

-- Reset default privileges across all catalogue tables (fail-closed: zero writes for anon/authenticated).
REVOKE ALL ON TABLE
  public.furniture_categories,
  public.furniture_brands,
  public.furniture_retailers,
  public.furniture_products,
  public.furniture_product_variants,
  public.furniture_product_images,
  public.furniture_attribute_definitions,
  public.furniture_category_attributes,
  public.furniture_product_attribute_values,
  public.furniture_variant_attribute_values,
  public.furniture_product_styles,
  public.furniture_product_room_types,
  public.furniture_retailer_offers
FROM PUBLIC, anon, authenticated;

-- Column-restricted SELECT grants (internal provenance, notes, verification, rights_status,
-- source_type, and retailer approved_hosts remain strictly unreadable via Supabase Data API).
GRANT SELECT (id, parent_id, name, slug, description, image_path, sort_order, is_active, created_at, updated_at)
  ON TABLE public.furniture_categories TO anon, authenticated;

GRANT SELECT (id, name, slug, description, logo_path, website_url, country_code, is_active, created_at, updated_at)
  ON TABLE public.furniture_brands TO anon, authenticated;

GRANT SELECT (id, name, slug, website_url, logo_path, country_code, is_active, created_at, updated_at)
  ON TABLE public.furniture_retailers TO anon, authenticated;

GRANT SELECT (
  id, category_id, brand_id, name, slug, short_description, description,
  manufacturer_model_number, publication_status, search_vector,
  created_at, updated_at, published_at
)
  ON TABLE public.furniture_products TO anon, authenticated;

GRANT SELECT (
  id, product_id, sku, variant_name, is_default, manufacturer_variant_identifier,
  color_name, color_hex, width_mm, depth_mm, height_mm, weight_grams,
  is_active, created_at, updated_at
)
  ON TABLE public.furniture_product_variants TO anon, authenticated;

GRANT SELECT (
  id, product_id, variant_id, storage_path, alt_text, image_role,
  sort_order, width, height, content_type, created_at, updated_at
)
  ON TABLE public.furniture_product_images TO anon, authenticated;

GRANT SELECT (
  id, code, name, description, data_type, unit, scope, allowed_options,
  is_filterable, is_active, sort_order, created_at, updated_at
)
  ON TABLE public.furniture_attribute_definitions TO anon, authenticated;

GRANT SELECT (category_id, attribute_id, is_required, sort_order, created_at)
  ON TABLE public.furniture_category_attributes TO anon, authenticated;

GRANT SELECT (
  id, product_id, attribute_id, value_text, value_integer, value_decimal,
  value_boolean, value_enum, value_multi_enum, created_at, updated_at
)
  ON TABLE public.furniture_product_attribute_values TO anon, authenticated;

GRANT SELECT (
  id, variant_id, attribute_id, value_text, value_integer, value_decimal,
  value_boolean, value_enum, value_multi_enum, created_at, updated_at
)
  ON TABLE public.furniture_variant_attribute_values TO anon, authenticated;

GRANT SELECT (product_id, style_id)
  ON TABLE public.furniture_product_styles TO anon, authenticated;

GRANT SELECT (product_id, room_type)
  ON TABLE public.furniture_product_room_types TO anon, authenticated;

GRANT SELECT (
  id, variant_id, retailer_id, product_url,
  currency, current_price, reference_price, reference_price_type,
  tax_included, delivery_included, installation_included,
  availability_status, offer_status, price_observed_at,
  availability_observed_at, created_at, updated_at
)
  ON TABLE public.furniture_retailer_offers TO anon, authenticated;

-- RLS SELECT policies (no INSERT/UPDATE/DELETE policies exist until PART 13.2 admin RBAC).
CREATE POLICY furniture_categories_select_active
  ON public.furniture_categories FOR SELECT TO anon, authenticated
  USING (is_active = true);

CREATE POLICY furniture_brands_select_active
  ON public.furniture_brands FOR SELECT TO anon, authenticated
  USING (is_active = true);

CREATE POLICY furniture_retailers_select_active
  ON public.furniture_retailers FOR SELECT TO anon, authenticated
  USING (is_active = true);

CREATE POLICY furniture_products_select_published
  ON public.furniture_products FOR SELECT TO anon, authenticated
  USING (
    publication_status = 'published'
    AND EXISTS (
      SELECT 1 FROM public.furniture_categories AS c
      WHERE c.id = furniture_products.category_id
        AND c.is_active = true
    )
  );

CREATE POLICY furniture_variants_select_active_published
  ON public.furniture_product_variants FOR SELECT TO anon, authenticated
  USING (
    is_active = true
    AND EXISTS (
      SELECT 1
      FROM public.furniture_products AS p
      INNER JOIN public.furniture_categories AS c ON c.id = p.category_id
      WHERE p.id = furniture_product_variants.product_id
        AND p.publication_status = 'published'
        AND c.is_active = true
    )
  );

CREATE POLICY furniture_images_select_public_eligible
  ON public.furniture_product_images FOR SELECT TO anon, authenticated
  USING (
    is_public_eligible = true
    AND EXISTS (
      SELECT 1
      FROM public.furniture_products AS p
      INNER JOIN public.furniture_categories AS c ON c.id = p.category_id
      WHERE p.id = furniture_product_images.product_id
        AND p.publication_status = 'published'
        AND c.is_active = true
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

CREATE POLICY furniture_attr_defs_select_active
  ON public.furniture_attribute_definitions FOR SELECT TO anon, authenticated
  USING (is_active = true);

CREATE POLICY furniture_category_attrs_select_active
  ON public.furniture_category_attributes FOR SELECT TO anon, authenticated
  USING (
    EXISTS (
      SELECT 1 FROM public.furniture_categories AS c
      WHERE c.id = furniture_category_attributes.category_id
        AND c.is_active = true
    )
    AND EXISTS (
      SELECT 1 FROM public.furniture_attribute_definitions AS d
      WHERE d.id = furniture_category_attributes.attribute_id
        AND d.is_active = true
    )
  );

CREATE POLICY furniture_prod_attr_vals_select_published
  ON public.furniture_product_attribute_values FOR SELECT TO anon, authenticated
  USING (
    EXISTS (
      SELECT 1
      FROM public.furniture_products AS p
      INNER JOIN public.furniture_categories AS c ON c.id = p.category_id
      WHERE p.id = furniture_product_attribute_values.product_id
        AND p.publication_status = 'published'
        AND c.is_active = true
    )
    AND EXISTS (
      SELECT 1 FROM public.furniture_attribute_definitions AS d
      WHERE d.id = furniture_product_attribute_values.attribute_id
        AND d.is_active = true
    )
  );

CREATE POLICY furniture_var_attr_vals_select_published
  ON public.furniture_variant_attribute_values FOR SELECT TO anon, authenticated
  USING (
    EXISTS (
      SELECT 1
      FROM public.furniture_product_variants AS v
      INNER JOIN public.furniture_products AS p ON p.id = v.product_id
      INNER JOIN public.furniture_categories AS c ON c.id = p.category_id
      WHERE v.id = furniture_variant_attribute_values.variant_id
        AND v.is_active = true
        AND p.publication_status = 'published'
        AND c.is_active = true
    )
    AND EXISTS (
      SELECT 1 FROM public.furniture_attribute_definitions AS d
      WHERE d.id = furniture_variant_attribute_values.attribute_id
        AND d.is_active = true
    )
  );

CREATE POLICY furniture_product_styles_select_published
  ON public.furniture_product_styles FOR SELECT TO anon, authenticated
  USING (
    EXISTS (
      SELECT 1
      FROM public.furniture_products AS p
      INNER JOIN public.furniture_categories AS c ON c.id = p.category_id
      WHERE p.id = furniture_product_styles.product_id
        AND p.publication_status = 'published'
        AND c.is_active = true
    )
    AND EXISTS (
      SELECT 1 FROM public.interior_styles AS s
      WHERE s.id = furniture_product_styles.style_id
        AND s.is_active = true
    )
  );

CREATE POLICY furniture_product_room_types_select_published
  ON public.furniture_product_room_types FOR SELECT TO anon, authenticated
  USING (
    EXISTS (
      SELECT 1
      FROM public.furniture_products AS p
      INNER JOIN public.furniture_categories AS c ON c.id = p.category_id
      WHERE p.id = furniture_product_room_types.product_id
        AND p.publication_status = 'published'
        AND c.is_active = true
    )
  );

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
      INNER JOIN public.furniture_categories AS c ON c.id = p.category_id
      WHERE v.id = furniture_retailer_offers.variant_id
        AND v.is_active = true
        AND p.publication_status = 'published'
        AND c.is_active = true
    )
  );

-- Explicit SECURITY INVOKER public views (clean column-safe read surface for Data API / SELECT *).
CREATE VIEW public.public_catalogue_brands
  WITH (security_invoker = true) AS
SELECT id, name, slug, description, logo_path, website_url, country_code
FROM public.furniture_brands
WHERE is_active = true;

CREATE VIEW public.public_catalogue_retailers
  WITH (security_invoker = true) AS
SELECT id, name, slug, website_url, logo_path, country_code
FROM public.furniture_retailers
WHERE is_active = true;

CREATE VIEW public.public_catalogue_products
  WITH (security_invoker = true) AS
SELECT
  id, category_id, brand_id, name, slug, short_description, description,
  manufacturer_model_number, published_at, created_at, updated_at
FROM public.furniture_products
WHERE publication_status = 'published';

CREATE VIEW public.public_catalogue_variants
  WITH (security_invoker = true) AS
SELECT
  id, product_id, sku, variant_name, is_default, manufacturer_variant_identifier,
  color_name, color_hex, width_mm, depth_mm, height_mm, weight_grams,
  created_at, updated_at
FROM public.furniture_product_variants
WHERE is_active = true;

CREATE VIEW public.public_catalogue_images
  WITH (security_invoker = true) AS
SELECT
  id, product_id, variant_id, storage_path, alt_text, image_role,
  sort_order, width, height, content_type, created_at, updated_at
FROM public.furniture_product_images;

CREATE VIEW public.public_catalogue_offers
  WITH (security_invoker = true) AS
SELECT
  id, variant_id, retailer_id, product_url, currency, current_price,
  reference_price, reference_price_type, tax_included, delivery_included,
  installation_included, availability_status, price_observed_at,
  availability_observed_at, updated_at
FROM public.furniture_retailer_offers
WHERE offer_status = 'active';

REVOKE ALL ON TABLE
  public.public_catalogue_brands,
  public.public_catalogue_retailers,
  public.public_catalogue_products,
  public.public_catalogue_variants,
  public.public_catalogue_images,
  public.public_catalogue_offers
FROM PUBLIC, anon, authenticated;

GRANT SELECT ON TABLE
  public.public_catalogue_brands,
  public.public_catalogue_retailers,
  public.public_catalogue_products,
  public.public_catalogue_variants,
  public.public_catalogue_images,
  public.public_catalogue_offers
TO anon, authenticated;

-- Revoke direct execution of internal trigger functions from public API roles.
REVOKE ALL ON FUNCTION public.enforce_furniture_category_no_cycle() FROM PUBLIC, anon, authenticated;
REVOKE ALL ON FUNCTION public.enforce_furniture_attribute_value_integrity() FROM PUBLIC, anon, authenticated;
REVOKE ALL ON FUNCTION public.enforce_furniture_offer_url_host() FROM PUBLIC, anon, authenticated;
