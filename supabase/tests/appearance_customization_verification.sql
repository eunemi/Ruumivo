-- Verification script for PART 14.5 ('change_texture' operation constraint check).
-- Run inside a transaction against a PostgreSQL 15+ database after applying all migrations.

BEGIN;

DO $$
DECLARE
  v_def TEXT;
BEGIN
  SELECT pg_get_constraintdef(c.oid)
    INTO v_def
  FROM pg_constraint c
  JOIN pg_class t ON t.oid = c.conrelid
  JOIN pg_namespace n ON n.oid = t.relnamespace
  WHERE n.nspname = 'public'
    AND t.relname = 'design_edit_requests'
    AND c.conname = 'der_operation_type_valid';

  IF v_def IS NULL OR v_def NOT LIKE '%change_texture%' THEN
    RAISE EXCEPTION 'Expected der_operation_type_valid to allow change_texture, got: %', v_def;
  END IF;
END;
$$;

ROLLBACK;
