-- Transactional Verification Script for PART 13.6 (Furniture Media Management)
-- Runs entirely inside a single transaction and rolls back cleanly (`ROLLBACK;`).
-- Execute against an authorized local/dev PostgreSQL instance with:
--   psql "$SUPABASE_DB_URL" -v ON_ERROR_STOP=1 -f supabase/tests/furniture_media_management_verification.sql

BEGIN;

DO $$
DECLARE
  v_bucket_public BOOLEAN;
  v_mgr UUID := gen_random_uuid();
  v_ed UUID := gen_random_uuid();
  v_cat UUID;
  v_prod UUID;
  v_img1 UUID := gen_random_uuid();
  v_rev1 UUID := gen_random_uuid();
  v_res JSONB;
BEGIN
  -- 1. Confirm `catalogue-media` bucket exists and is strictly private.
  SELECT public INTO v_bucket_public FROM storage.buckets WHERE id = 'catalogue-media';
  IF v_bucket_public IS DISTINCT FROM false THEN
    RAISE EXCEPTION 'catalogue-media bucket must exist with public = false';
  END IF;

  -- 2. Confirm zero anon/authenticated policies on catalogue-media storage.objects.
  IF EXISTS (
    SELECT 1 FROM pg_policies
    WHERE schemaname = 'storage' AND tablename = 'objects'
      AND (qual ILIKE '%catalogue-media%' OR with_check ILIKE '%catalogue-media%')
  ) THEN
    RAISE EXCEPTION 'Direct storage.objects policies must not expose catalogue-media';
  END IF;

  -- 3. Setup synthetic test users, category, product.
  INSERT INTO auth.users (id, email) VALUES (v_mgr, 'mgr-media-test@example.invalid'), (v_ed, 'ed-media-test@example.invalid');
  INSERT INTO public.admin_user_roles (user_id, role_id, reason)
  SELECT v_mgr, id, 'test' FROM public.admin_roles WHERE role_key = 'CATALOGUE_MANAGER';
  INSERT INTO public.admin_user_roles (user_id, role_id, reason)
  SELECT v_ed, id, 'test' FROM public.admin_roles WHERE role_key = 'PRODUCT_EDITOR';

  INSERT INTO public.furniture_categories (name, slug, is_active) VALUES ('Media Test Cat', 'media-test-cat', true) RETURNING id INTO v_cat;
  INSERT INTO public.furniture_products (category_id, name, slug, short_description, description, publication_status)
  VALUES (v_cat, 'Media Test Product', 'media-test-product', 'Short test.', 'Detailed test.', 'draft') RETURNING id INTO v_prod;

  -- 4. Upload product image creates rights = pending_verification, is_public_eligible = false.
  v_res := public.admin_create_product_image(
    v_mgr, v_prod, NULL, v_img1, v_rev1,
    format('products/%s/%s/%s.webp', v_prod, v_img1, v_rev1),
    format('products/%s/%s/%s_thumb.webp', v_prod, v_img1, v_rev1),
    format('products/%s/%s/%s_card.webp', v_prod, v_img1, v_rev1),
    format('products/%s/%s/%s_detail.webp', v_prod, v_img1, v_rev1),
    'Synthetic media test photo', 'primary', 1200, 900, 48000, repeat('a', 64)
  );
  IF v_res ->> 'outcome' <> 'created' THEN
    RAISE EXCEPTION 'Expected created outcome, got %', v_res;
  END IF;
  IF (v_res -> 'image' ->> 'rights_status') <> 'pending_verification' THEN
    RAISE EXCEPTION 'Uploaded image must default to pending_verification';
  END IF;
  IF (v_res -> 'image' ->> 'is_public_eligible')::boolean THEN
    RAISE EXCEPTION 'Uploaded image must not be public eligible automatically';
  END IF;

  -- 5. Approving image rights must fail closed (`rights_approval_disabled`).
  v_res := public.admin_update_product_image(
    v_mgr, v_prod, v_img1, NULL,
    false, NULL, false, NULL, false, NULL, false, NULL, false, NULL, false, NULL, false, NULL,
    true, 'licensed'
  );
  IF v_res ->> 'outcome' <> 'rights_approval_disabled' THEN
    RAISE EXCEPTION 'Expected rights_approval_disabled, got %', v_res;
  END IF;

  -- 6. PRODUCT_EDITOR cannot set category image (`catalogue.categories.update` required).
  v_res := public.admin_set_category_image(
    v_ed, v_cat, gen_random_uuid(), gen_random_uuid(),
    format('categories/%s/%s/%s.webp', v_cat, gen_random_uuid(), gen_random_uuid()),
    NULL, NULL, NULL, 'Cat image alt', 640, 480, 12000, repeat('b', 64)
  );
  IF v_res ->> 'outcome' <> 'forbidden' THEN
    RAISE EXCEPTION 'Expected forbidden for PRODUCT_EDITOR category image mutation';
  END IF;

  -- 7. Published product denies PRODUCT_EDITOR media edit.
  UPDATE public.furniture_product_images SET rights_status = 'owned', is_public_eligible = true WHERE id = v_img1;
  UPDATE public.furniture_products SET publication_status = 'published', published_at = now() WHERE id = v_prod;

  v_res := public.admin_delete_product_image(v_ed, v_prod, v_img1);
  IF v_res ->> 'outcome' <> 'forbidden' THEN
    RAISE EXCEPTION 'PRODUCT_EDITOR must not delete published product media';
  END IF;

  -- 8. Published product blocks CATALOGUE_MANAGER deleting sole verified primary image.
  v_res := public.admin_delete_product_image(v_mgr, v_prod, v_img1);
  IF v_res ->> 'outcome' <> 'published_integrity_violation' THEN
    RAISE EXCEPTION 'Deleting sole verified primary image on published product must fail';
  END IF;

  RAISE NOTICE 'PART 13.6 SQL verification assertions passed.';
END;
$$;

ROLLBACK;
