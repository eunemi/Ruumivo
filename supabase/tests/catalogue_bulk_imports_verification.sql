-- Ruumivo Bulk Product Import & Validation Verification Script (PART 13.11)
-- Wrapped in BEGIN ... ROLLBACK so running in authorized dev/staging leaves zero test rows.
-- NOT EXECUTED in this workspace (no live PostgreSQL server or supabase CLI available).

BEGIN;

DO $$
DECLARE
  v_bucket_public BOOLEAN;
  v_rls_jobs BOOLEAN;
  v_rls_rows BOOLEAN;
  v_anon_grant_jobs BOOLEAN;
BEGIN
  SELECT public INTO v_bucket_public FROM storage.buckets WHERE id = 'catalogue-imports';
  IF v_bucket_public IS DISTINCT FROM false THEN
    RAISE EXCEPTION 'FAIL: catalogue-imports bucket must exist and be private.';
  END IF;

  SELECT relrowsecurity INTO v_rls_jobs
  FROM pg_class WHERE oid = 'public.catalogue_import_jobs'::regclass;
  SELECT relrowsecurity INTO v_rls_rows
  FROM pg_class WHERE oid = 'public.catalogue_import_rows'::regclass;
  IF NOT v_rls_jobs OR NOT v_rls_rows THEN
    RAISE EXCEPTION 'FAIL: RLS must be enabled on catalogue_import_jobs and catalogue_import_rows.';
  END IF;

  SELECT has_table_privilege('anon', 'public.catalogue_import_jobs', 'SELECT')
  INTO v_anon_grant_jobs;
  IF v_anon_grant_jobs THEN
    RAISE EXCEPTION 'FAIL: anon must NOT have SELECT privilege on catalogue_import_jobs.';
  END IF;

  RAISE NOTICE 'PASS: PART 13.11 bucket privacy, RLS & privilege checks passed.';
END;
$$;

ROLLBACK;
