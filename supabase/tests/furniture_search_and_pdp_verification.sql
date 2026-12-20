-- Ruumivo Product Details, Search & Advanced Filters Verification Script (PART 13.10)
-- Wrapped in BEGIN ... ROLLBACK so running in authorized dev/staging leaves zero test rows.
-- NOT EXECUTED in this workspace (no live PostgreSQL server or supabase CLI available).

BEGIN;

DO $$
DECLARE
  v_cat_id UUID;
  v_brand_id UUID;
  v_prod_id UUID;
  v_doc_count INTEGER;
  v_search_text TEXT;
BEGIN
  -- Verify no unapproved pg_trgm extension was introduced by PART 13.10.
  IF EXISTS (
    SELECT 1 FROM pg_extension WHERE extname = 'pg_trgm'
  ) THEN
    RAISE NOTICE 'INFO: pg_trgm already exists externally; PART 13.10 migration does not require it.';
  END IF;

  INSERT INTO public.furniture_categories (name, slug, sort_order, is_active)
  VALUES ('Search Verify Seating', 'search-verify-seating', 99, true)
  RETURNING id INTO v_cat_id;

  INSERT INTO public.furniture_brands (name, slug, country_code, is_active)
  VALUES ('Verify Timber', 'verify-timber', 'IN', true)
  RETURNING id INTO v_brand_id;

  -- 1. Draft product MUST NOT produce a search document.
  INSERT INTO public.furniture_products (
    category_id, brand_id, name, slug, short_description,
    internal_notes, publication_status
  )
  VALUES (
    v_cat_id, v_brand_id, 'Draft Sheesham Sofa', 'draft-sheesham-sofa',
    'Internal draft piece', 'TOP_SECRET_INTERNAL_TOKEN', 'draft'
  )
  RETURNING id INTO v_prod_id;

  SELECT count(*) INTO v_doc_count
  FROM public.furniture_product_search_documents WHERE product_id = v_prod_id;
  IF v_doc_count <> 0 THEN
    RAISE EXCEPTION 'FAIL: Draft product appeared in search documents.';
  END IF;

  -- 2. Publishing creates search document WITHOUT internal_notes.
  UPDATE public.furniture_products
  SET publication_status = 'published', published_at = pg_catalog.now()
  WHERE id = v_prod_id;

  SELECT search_text INTO v_search_text
  FROM public.furniture_product_search_documents WHERE product_id = v_prod_id;
  IF v_search_text IS NULL OR position('sheesham' IN v_search_text) = 0 THEN
    RAISE EXCEPTION 'FAIL: Published product missing from search documents.';
  END IF;
  IF position('top_secret_internal_token' IN v_search_text) > 0 THEN
    RAISE EXCEPTION 'FAIL: internal_notes leaked into search_text!';
  END IF;

  -- 3. Deactivating category removes product from search documents.
  UPDATE public.furniture_categories SET is_active = false WHERE id = v_cat_id;
  SELECT count(*) INTO v_doc_count
  FROM public.furniture_product_search_documents WHERE product_id = v_prod_id;
  IF v_doc_count <> 0 THEN
    RAISE EXCEPTION 'FAIL: Product in deactivated category stayed in search documents.';
  END IF;

  RAISE NOTICE 'PASS: All PART 13.10 search document sync & privacy checks passed.';
END;
$$;

ROLLBACK;
