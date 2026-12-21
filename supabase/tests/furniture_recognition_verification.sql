-- Ruumivo AI Furniture Recognition & Catalogue Matching Verification (PART 13.12)
-- Wrapped in BEGIN ... ROLLBACK so zero test records remain.
-- NOT EXECUTED in this workspace (no live PostgreSQL server or supabase CLI available).

BEGIN;

DO $$
DECLARE
  v_rls BOOLEAN;
  v_anon_sel BOOLEAN;
BEGIN
  IF EXISTS (SELECT 1 FROM pg_extension WHERE extname = 'pgvector') THEN
    RAISE NOTICE 'INFO: pgvector exists externally; PART 13.12 does not enable or require it.';
  END IF;

  SELECT relrowsecurity INTO v_rls
  FROM pg_class WHERE oid = 'public.furniture_recognition_runs'::regclass;
  IF NOT v_rls THEN
    RAISE EXCEPTION 'FAIL: RLS must be enabled on furniture_recognition_runs.';
  END IF;

  SELECT has_table_privilege('anon', 'public.furniture_recognition_runs', 'SELECT')
  INTO v_anon_sel;
  IF v_anon_sel THEN
    RAISE EXCEPTION 'FAIL: anon must NOT have SELECT on private recognition runs.';
  END IF;

  RAISE NOTICE 'PASS: PART 13.12 RLS & privacy assertions passed.';
END;
$$;

ROLLBACK;
