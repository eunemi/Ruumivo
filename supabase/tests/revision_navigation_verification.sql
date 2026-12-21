-- Verification script for PART 14.6 revision navigation migration.
-- Execute inside a transaction on PostgreSQL 15+ after applying all migrations.

BEGIN;

DO $$
DECLARE
  v_def TEXT;
  v_col TEXT;
BEGIN
  SELECT pg_get_constraintdef(c.oid)
    INTO v_def
  FROM pg_constraint c
  JOIN pg_class t ON t.oid = c.conrelid
  JOIN pg_namespace n ON n.oid = t.relnamespace
  WHERE n.nspname = 'public'
    AND t.relname = 'design_revision_events'
    AND c.conname = 'dre_event_type_valid';

  IF v_def IS NULL
     OR v_def NOT LIKE '%revision_undone%'
     OR v_def NOT LIKE '%revision_redone%'
     OR v_def NOT LIKE '%revision_restored%' THEN
    RAISE EXCEPTION 'Expected dre_event_type_valid to allow undo/redo/restore events, got: %', v_def;
  END IF;

  SELECT column_name INTO v_col
  FROM information_schema.columns
  WHERE table_schema = 'public'
    AND table_name = 'customization_sessions'
    AND column_name = 'last_navigation_child_map';

  IF v_col IS NULL THEN
    RAISE EXCEPTION 'Missing customization_sessions.last_navigation_child_map column';
  END IF;
END;
$$;

ROLLBACK;
