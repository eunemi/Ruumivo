-- Ruumivo Product Details, Full-Text Search & Faceted Indexing Migration (PART 13.10)
-- Forward-only, non-destructive migration designed for PostgreSQL 15+ / Supabase.
--
-- Extensions Policy:
--   - Uses ONLY built-in PostgreSQL full-text search (`tsvector`, `GIN`, `english` + `simple`).
--   - Does NOT enable `pg_trgm`, `pgvector`, or any unapproved extension.
--
-- Security & Privacy Policy:
--   - `public.furniture_product_search_documents` stores ONLY public-safe searchable text
--     (zero `internal_notes`, zero `source_reference`, zero `approved_hosts`, zero
--     `external_product_identifier`, zero unpublished/draft/archived products).
--   - RLS enabled with zero direct write access for `anon`/`authenticated`.
--   - Public search queries MUST still join/verify live publication & category visibility
--     independently of the search index.

-- ---------------------------------------------------------------------------
-- 1. Maintained Public Search Document Table (`service_role` write-only)
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS public.furniture_product_search_documents (
  product_id UUID PRIMARY KEY REFERENCES public.furniture_products(id) ON DELETE CASCADE,
  product_name TEXT NOT NULL,
  product_slug TEXT NOT NULL,
  category_id UUID NOT NULL REFERENCES public.furniture_categories(id) ON DELETE RESTRICT,
  brand_id UUID NULL REFERENCES public.furniture_brands(id) ON DELETE SET NULL,
  search_text TEXT NOT NULL,
  search_vector TSVECTOR NOT NULL,
  updated_at TIMESTAMPTZ NOT NULL DEFAULT pg_catalog.now()
);

CREATE INDEX IF NOT EXISTS idx_prod_search_docs_vector_gin
  ON public.furniture_product_search_documents USING GIN (search_vector);

CREATE INDEX IF NOT EXISTS idx_prod_search_docs_name_lower
  ON public.furniture_product_search_documents (pg_catalog.lower(product_name));

CREATE INDEX IF NOT EXISTS idx_prod_search_docs_category
  ON public.furniture_product_search_documents (category_id);

CREATE INDEX IF NOT EXISTS idx_prod_search_docs_brand
  ON public.furniture_product_search_documents (brand_id)
  WHERE brand_id IS NOT NULL;

ALTER TABLE public.furniture_product_search_documents ENABLE ROW LEVEL SECURITY;

REVOKE ALL ON TABLE public.furniture_product_search_documents FROM PUBLIC, anon, authenticated;
GRANT ALL ON TABLE public.furniture_product_search_documents TO service_role;

-- ---------------------------------------------------------------------------
-- 2. Variant-Aware & Offer-Aware Performance Indexes
-- ---------------------------------------------------------------------------
CREATE INDEX IF NOT EXISTS idx_furniture_variants_dims_active
  ON public.furniture_product_variants (product_id, width_mm, depth_mm, height_mm)
  WHERE is_active = true;

CREATE INDEX IF NOT EXISTS idx_furniture_offers_variant_curr_avail_price
  ON public.furniture_retailer_offers (variant_id, currency, availability_status, current_price)
  WHERE offer_status = 'active';

CREATE INDEX IF NOT EXISTS idx_furniture_cat_attrs_filterable
  ON public.furniture_category_attributes (category_id, attribute_id);

-- ---------------------------------------------------------------------------
-- 3. Deterministic Public-Safe Search Document Rebuilder
-- ---------------------------------------------------------------------------
CREATE OR REPLACE FUNCTION public.rebuild_furniture_product_search_document(
  p_product_id UUID
)
RETURNS VOID
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = ''
AS $$
DECLARE
  v_prod RECORD;
  v_brand_name TEXT := '';
  v_category_names TEXT := '';
  v_style_names TEXT := '';
  v_room_labels TEXT := '';
  v_attr_text TEXT := '';
  v_name_vec TSVECTOR;
  v_tax_vec TSVECTOR;
  v_attr_vec TSVECTOR;
  v_desc_vec TSVECTOR;
  v_combined TSVECTOR;
  v_search_text TEXT;
BEGIN
  SELECT
    p.id,
    p.name,
    p.slug,
    p.short_description,
    p.description,
    p.manufacturer_model_number,
    p.category_id,
    p.brand_id,
    p.publication_status
  INTO v_prod
  FROM public.furniture_products AS p
  WHERE p.id = p_product_id;

  -- Immediately remove search document if missing, unpublished, or category effectively inactive.
  IF NOT FOUND
     OR v_prod.publication_status <> 'published'
     OR NOT public.is_furniture_category_effectively_active(v_prod.category_id)
  THEN
    DELETE FROM public.furniture_product_search_documents
    WHERE product_id = p_product_id;
    RETURN;
  END IF;

  IF v_prod.brand_id IS NOT NULL THEN
    SELECT COALESCE(b.name, '')
    INTO v_brand_name
    FROM public.furniture_brands AS b
    WHERE b.id = v_prod.brand_id AND b.is_active = true;
  END IF;

  WITH RECURSIVE cat_chain (id, parent_id, name, depth) AS (
    SELECT c.id, c.parent_id, c.name, 1
    FROM public.furniture_categories AS c
    WHERE c.id = v_prod.category_id
    UNION ALL
    SELECT p.id, p.parent_id, p.name, ch.depth + 1
    FROM public.furniture_categories AS p
    INNER JOIN cat_chain AS ch ON p.id = ch.parent_id
    WHERE ch.depth < 5
  )
  SELECT COALESCE(pg_catalog.string_agg(name, ' '), '')
  INTO v_category_names
  FROM cat_chain;

  SELECT COALESCE(pg_catalog.string_agg(s.name, ' '), '')
  INTO v_style_names
  FROM public.furniture_product_styles AS ps
  INNER JOIN public.interior_styles AS s ON s.id = ps.style_id
  WHERE ps.product_id = p_product_id AND s.is_active = true;

  SELECT COALESCE(
    pg_catalog.string_agg(pg_catalog.replace(pr.room_type, '_', ' '), ' '),
    ''
  )
  INTO v_room_labels
  FROM public.furniture_product_room_types AS pr
  WHERE pr.product_id = p_product_id;

  SELECT COALESCE(
    pg_catalog.string_agg(
      pg_catalog.trim(
        COALESCE(pav.value_text, '') || ' ' ||
        COALESCE(pg_catalog.replace(pav.value_enum, '_', ' '), '') || ' ' ||
        COALESCE(pg_catalog.replace(pg_catalog.array_to_string(pav.value_multi_enum, ' '), '_', ' '), '')
      ),
      ' '
    ),
    ''
  )
  INTO v_attr_text
  FROM public.furniture_product_attribute_values AS pav
  INNER JOIN public.furniture_attribute_definitions AS d ON d.id = pav.attribute_id
  WHERE pav.product_id = p_product_id
    AND d.is_active = true
    AND d.is_filterable = true;

  -- Combine `english` (stemmed) and `simple` (preserves Indian/multilingual furniture terms).
  v_name_vec :=
    pg_catalog.setweight(pg_catalog.to_tsvector('english'::pg_catalog.regconfig, COALESCE(v_prod.name, '')), 'A')
    || pg_catalog.setweight(pg_catalog.to_tsvector('simple'::pg_catalog.regconfig, COALESCE(v_prod.name, '')), 'A');

  v_tax_vec :=
    pg_catalog.setweight(
      pg_catalog.to_tsvector(
        'simple'::pg_catalog.regconfig,
        pg_catalog.trim(COALESCE(v_brand_name, '') || ' ' || COALESCE(v_category_names, '') || ' ' || COALESCE(v_prod.manufacturer_model_number, ''))
      ),
      'B'
    )
    || pg_catalog.setweight(
      pg_catalog.to_tsvector(
        'english'::pg_catalog.regconfig,
        COALESCE(v_prod.short_description, '')
      ),
      'B'
    );

  v_attr_vec :=
    pg_catalog.setweight(
      pg_catalog.to_tsvector(
        'simple'::pg_catalog.regconfig,
        pg_catalog.trim(COALESCE(v_style_names, '') || ' ' || COALESCE(v_room_labels, '') || ' ' || COALESCE(v_attr_text, ''))
      ),
      'C'
    );

  v_desc_vec :=
    pg_catalog.setweight(
      pg_catalog.to_tsvector('english'::pg_catalog.regconfig, COALESCE(v_prod.description, '')),
      'D'
    );

  v_combined := v_name_vec || v_tax_vec || v_attr_vec || v_desc_vec;
  v_search_text := pg_catalog.lower(
    pg_catalog.trim(
      pg_catalog.concat_ws(
        ' ',
        v_prod.name,
        v_brand_name,
        v_category_names,
        v_style_names,
        v_room_labels,
        v_attr_text,
        v_prod.manufacturer_model_number,
        v_prod.short_description,
        v_prod.description
      )
    )
  );

  INSERT INTO public.furniture_product_search_documents (
    product_id, product_name, product_slug, category_id, brand_id,
    search_text, search_vector, updated_at
  )
  VALUES (
    v_prod.id, v_prod.name, v_prod.slug, v_prod.category_id, v_prod.brand_id,
    v_search_text, v_combined, pg_catalog.now()
  )
  ON CONFLICT (product_id) DO UPDATE SET
    product_name = EXCLUDED.product_name,
    product_slug = EXCLUDED.product_slug,
    category_id = EXCLUDED.category_id,
    brand_id = EXCLUDED.brand_id,
    search_text = EXCLUDED.search_text,
    search_vector = EXCLUDED.search_vector,
    updated_at = EXCLUDED.updated_at;
END;
$$;

REVOKE ALL ON FUNCTION public.rebuild_furniture_product_search_document(UUID) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.rebuild_furniture_product_search_document(UUID) TO service_role;

-- ---------------------------------------------------------------------------
-- 4. Trigger Synchronization Across Related Public Catalogue Entities
-- ---------------------------------------------------------------------------
CREATE OR REPLACE FUNCTION public.trg_sync_search_doc_from_product()
RETURNS TRIGGER
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = ''
AS $$
BEGIN
  IF TG_OP = 'DELETE' THEN
    DELETE FROM public.furniture_product_search_documents WHERE product_id = OLD.id;
    RETURN OLD;
  END IF;
  PERFORM public.rebuild_furniture_product_search_document(NEW.id);
  RETURN NEW;
END;
$$;

CREATE OR REPLACE FUNCTION public.trg_sync_search_doc_from_product_child()
RETURNS TRIGGER
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = ''
AS $$
BEGIN
  PERFORM public.rebuild_furniture_product_search_document(
    CASE WHEN TG_OP = 'DELETE' THEN OLD.product_id ELSE NEW.product_id END
  );
  RETURN COALESCE(NEW, OLD);
END;
$$;

CREATE OR REPLACE FUNCTION public.trg_sync_search_docs_from_brand()
RETURNS TRIGGER
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = ''
AS $$
DECLARE
  v_pid UUID;
BEGIN
  FOR v_pid IN
    SELECT p.id FROM public.furniture_products AS p
    WHERE p.brand_id = NEW.id
  LOOP
    PERFORM public.rebuild_furniture_product_search_document(v_pid);
  END LOOP;
  RETURN NEW;
END;
$$;

CREATE OR REPLACE FUNCTION public.trg_sync_search_docs_from_category()
RETURNS TRIGGER
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = ''
AS $$
DECLARE
  v_pid UUID;
BEGIN
  FOR v_pid IN
    WITH RECURSIVE subtree (id, depth) AS (
      SELECT c.id, 1 FROM public.furniture_categories AS c WHERE c.id = NEW.id
      UNION ALL
      SELECT ch.id, s.depth + 1
      FROM public.furniture_categories AS ch
      INNER JOIN subtree AS s ON ch.parent_id = s.id
      WHERE s.depth < 5
    )
    SELECT p.id FROM public.furniture_products AS p
    INNER JOIN subtree AS s ON s.id = p.category_id
  LOOP
    PERFORM public.rebuild_furniture_product_search_document(v_pid);
  END LOOP;
  RETURN NEW;
END;
$$;

CREATE OR REPLACE FUNCTION public.trg_sync_search_docs_from_style()
RETURNS TRIGGER
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = ''
AS $$
DECLARE
  v_pid UUID;
BEGIN
  FOR v_pid IN
    SELECT ps.product_id FROM public.furniture_product_styles AS ps
    WHERE ps.style_id = NEW.id
  LOOP
    PERFORM public.rebuild_furniture_product_search_document(v_pid);
  END LOOP;
  RETURN NEW;
END;
$$;

CREATE OR REPLACE FUNCTION public.trg_sync_search_docs_from_attr_def()
RETURNS TRIGGER
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = ''
AS $$
DECLARE
  v_pid UUID;
BEGIN
  FOR v_pid IN
    SELECT pav.product_id FROM public.furniture_product_attribute_values AS pav
    WHERE pav.attribute_id = NEW.id
  LOOP
    PERFORM public.rebuild_furniture_product_search_document(v_pid);
  END LOOP;
  RETURN NEW;
END;
$$;

DROP TRIGGER IF EXISTS trg_fp_sync_search_doc ON public.furniture_products;
CREATE TRIGGER trg_fp_sync_search_doc
  AFTER INSERT OR UPDATE OF name, slug, short_description, description, manufacturer_model_number, category_id, brand_id, publication_status OR DELETE
  ON public.furniture_products
  FOR EACH ROW EXECUTE FUNCTION public.trg_sync_search_doc_from_product();

DROP TRIGGER IF EXISTS trg_fps_sync_search_doc ON public.furniture_product_styles;
CREATE TRIGGER trg_fps_sync_search_doc
  AFTER INSERT OR UPDATE OR DELETE ON public.furniture_product_styles
  FOR EACH ROW EXECUTE FUNCTION public.trg_sync_search_doc_from_product_child();

DROP TRIGGER IF EXISTS trg_fpr_sync_search_doc ON public.furniture_product_room_types;
CREATE TRIGGER trg_fpr_sync_search_doc
  AFTER INSERT OR UPDATE OR DELETE ON public.furniture_product_room_types
  FOR EACH ROW EXECUTE FUNCTION public.trg_sync_search_doc_from_product_child();

DROP TRIGGER IF EXISTS trg_fpav_sync_search_doc ON public.furniture_product_attribute_values;
CREATE TRIGGER trg_fpav_sync_search_doc
  AFTER INSERT OR UPDATE OR DELETE ON public.furniture_product_attribute_values
  FOR EACH ROW EXECUTE FUNCTION public.trg_sync_search_doc_from_product_child();

DROP TRIGGER IF EXISTS trg_fb_sync_search_docs ON public.furniture_brands;
CREATE TRIGGER trg_fb_sync_search_docs
  AFTER UPDATE OF name, is_active ON public.furniture_brands
  FOR EACH ROW EXECUTE FUNCTION public.trg_sync_search_docs_from_brand();

DROP TRIGGER IF EXISTS trg_fc_sync_search_docs ON public.furniture_categories;
CREATE TRIGGER trg_fc_sync_search_docs
  AFTER UPDATE OF name, parent_id, is_active ON public.furniture_categories
  FOR EACH ROW EXECUTE FUNCTION public.trg_sync_search_docs_from_category();

DROP TRIGGER IF EXISTS trg_is_sync_search_docs ON public.interior_styles;
CREATE TRIGGER trg_is_sync_search_docs
  AFTER UPDATE OF name, is_active ON public.interior_styles
  FOR EACH ROW EXECUTE FUNCTION public.trg_sync_search_docs_from_style();

DROP TRIGGER IF EXISTS trg_fad_sync_search_docs ON public.furniture_attribute_definitions;
CREATE TRIGGER trg_fad_sync_search_docs
  AFTER UPDATE OF is_active, is_filterable ON public.furniture_attribute_definitions
  FOR EACH ROW EXECUTE FUNCTION public.trg_sync_search_docs_from_attr_def();

REVOKE ALL ON FUNCTION public.trg_sync_search_doc_from_product() FROM PUBLIC, anon, authenticated;
REVOKE ALL ON FUNCTION public.trg_sync_search_doc_from_product_child() FROM PUBLIC, anon, authenticated;
REVOKE ALL ON FUNCTION public.trg_sync_search_docs_from_brand() FROM PUBLIC, anon, authenticated;
REVOKE ALL ON FUNCTION public.trg_sync_search_docs_from_category() FROM PUBLIC, anon, authenticated;
REVOKE ALL ON FUNCTION public.trg_sync_search_docs_from_style() FROM PUBLIC, anon, authenticated;
REVOKE ALL ON FUNCTION public.trg_sync_search_docs_from_attr_def() FROM PUBLIC, anon, authenticated;
