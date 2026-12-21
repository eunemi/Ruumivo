-- Ruumivo Room Customization Foundation Verification (PART 14.1)
-- Wrapped in BEGIN ... ROLLBACK so zero test records remain.
-- NOT EXECUTED in this workspace (no live PostgreSQL server or supabase CLI available).

BEGIN;

DO $$
DECLARE
  v_rls BOOLEAN;
  v_anon_sel BOOLEAN;
  v_auth_ins BOOLEAN;
BEGIN
  FOR v_rls IN
    SELECT relrowsecurity FROM pg_class
     WHERE oid IN (
       'public.customization_sessions'::regclass,
       'public.design_edit_requests'::regclass,
       'public.design_revisions'::regclass,
       'public.design_revision_events'::regclass
     )
  LOOP
    IF NOT v_rls THEN
      RAISE EXCEPTION 'FAIL: RLS must be enabled on all customization tables.';
    END IF;
  END LOOP;

  SELECT has_table_privilege('anon', 'public.customization_sessions', 'SELECT') INTO v_anon_sel;
  IF v_anon_sel THEN
    RAISE EXCEPTION 'FAIL: anon must NOT have SELECT on customization_sessions.';
  END IF;

  SELECT has_table_privilege('authenticated', 'public.design_revisions', 'INSERT') INTO v_auth_ins;
  IF v_auth_ins THEN
    RAISE EXCEPTION 'FAIL: authenticated must NOT directly INSERT design_revisions.';
  END IF;

  RAISE NOTICE 'PASS: PART 14.1 RLS & least-privilege checks passed.';
END;
$$;

ROLLBACK;
