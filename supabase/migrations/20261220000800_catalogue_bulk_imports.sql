-- Ruumivo Bulk Product Import & Validation Migration (PART 13.11)
-- Forward-only, non-destructive migration designed for PostgreSQL 15+ / Supabase.
--
-- Security & Architecture Policy:
--   - Dedicated PRIVATE Storage bucket `catalogue-imports` (20 MB, CSV/XLSX only,
--     zero direct anon/authenticated policies).
--   - Authoritative staging state in PostgreSQL (`catalogue_import_jobs` and
--     `catalogue_import_rows`) — Redis is NEVER the sole source of import truth.
--   - RLS enabled, `service_role`-only access on staging tables.
--   - Partial unique index enforces at most 1 concurrent active import per administrator.
--   - Audit trail reuses existing `public.record_admin_audit_log(...)` ledger.
--   - Newly imported products stay strictly in `draft` publication status.

-- ---------------------------------------------------------------------------
-- 1. Dedicated Private Storage Bucket (`catalogue-imports`)
-- ---------------------------------------------------------------------------
INSERT INTO storage.buckets (id, name, public, file_size_limit, allowed_mime_types)
VALUES (
  'catalogue-imports',
  'catalogue-imports',
  false,
  20971520,
  ARRAY[
    'text/csv',
    'application/csv',
    'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
  ]
)
ON CONFLICT (id) DO NOTHING;

-- ---------------------------------------------------------------------------
-- 2. Authoritative Import Jobs Table (`service_role` only)
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS public.catalogue_import_jobs (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  created_by UUID NOT NULL REFERENCES auth.users(id) ON DELETE RESTRICT,
  import_type TEXT NOT NULL,
  import_mode TEXT NOT NULL,
  template_version TEXT NOT NULL,
  source_filename TEXT NOT NULL,
  source_file_path TEXT NOT NULL,
  source_file_sha256 TEXT NOT NULL,
  source_mime_type TEXT NOT NULL,
  source_size_bytes BIGINT NOT NULL,
  status TEXT NOT NULL DEFAULT 'uploaded',
  validation_version TEXT NOT NULL DEFAULT 'imp-val-v1.0.0',
  mapping_config JSONB NOT NULL DEFAULT '{}'::jsonb,
  validation_snapshot_hash TEXT NULL,
  validation_confirmed_at TIMESTAMPTZ NULL,
  validation_confirmed_by UUID NULL REFERENCES auth.users(id) ON DELETE SET NULL,
  allow_partial_import BOOLEAN NOT NULL DEFAULT false,
  background_job_id UUID NULL REFERENCES public.background_jobs(id) ON DELETE SET NULL,
  idempotency_key TEXT NULL,
  total_rows INTEGER NOT NULL DEFAULT 0,
  valid_rows INTEGER NOT NULL DEFAULT 0,
  invalid_rows INTEGER NOT NULL DEFAULT 0,
  warning_count INTEGER NOT NULL DEFAULT 0,
  processed_rows INTEGER NOT NULL DEFAULT 0,
  successful_rows INTEGER NOT NULL DEFAULT 0,
  failed_rows INTEGER NOT NULL DEFAULT 0,
  skipped_rows INTEGER NOT NULL DEFAULT 0,
  created_count INTEGER NOT NULL DEFAULT 0,
  updated_count INTEGER NOT NULL DEFAULT 0,
  cancellation_requested_at TIMESTAMPTZ NULL,
  error_summary TEXT NULL,
  retention_expires_at TIMESTAMPTZ NOT NULL DEFAULT (pg_catalog.now() + interval '7 days'),
  created_at TIMESTAMPTZ NOT NULL DEFAULT pg_catalog.now(),
  started_at TIMESTAMPTZ NULL,
  completed_at TIMESTAMPTZ NULL,
  updated_at TIMESTAMPTZ NOT NULL DEFAULT pg_catalog.now(),

  CONSTRAINT cat_import_type_valid CHECK (
    import_type IN ('products', 'variants', 'attributes', 'offers', 'price_availability', 'workbook')
  ),
  CONSTRAINT cat_import_mode_valid CHECK (
    import_mode IN ('CREATE_ONLY', 'UPDATE_ONLY', 'UPSERT')
  ),
  CONSTRAINT cat_import_status_valid CHECK (
    status IN (
      'uploaded', 'validating', 'validation_failed', 'ready_for_import',
      'queued', 'processing', 'completed', 'partially_completed',
      'failed', 'cancelled', 'reconciliation_required'
    )
  ),
  CONSTRAINT cat_import_sha256_valid CHECK (
    source_file_sha256 ~ '^[0-9a-f]{64}$'
  ),
  CONSTRAINT cat_import_size_valid CHECK (
    source_size_bytes BETWEEN 1 AND 20971520
  ),
  CONSTRAINT cat_import_path_prefix CHECK (
    source_file_path ~ '^imports/[0-9a-f-]+/[0-9a-f-]+\.(csv|xlsx)$'
    AND position('..' IN source_file_path) = 0
  ),
  CONSTRAINT cat_import_counts_non_negative CHECK (
    total_rows >= 0 AND valid_rows >= 0 AND invalid_rows >= 0
    AND warning_count >= 0 AND processed_rows >= 0
    AND successful_rows >= 0 AND failed_rows >= 0 AND skipped_rows >= 0
    AND created_count >= 0 AND updated_count >= 0
  )
);

-- Enforce max 1 concurrent active import per administrator.
CREATE UNIQUE INDEX IF NOT EXISTS uq_cat_import_active_per_admin
  ON public.catalogue_import_jobs (created_by)
  WHERE status IN ('uploaded', 'validating', 'queued', 'processing');

CREATE UNIQUE INDEX IF NOT EXISTS uq_cat_import_idempotency_key
  ON public.catalogue_import_jobs (idempotency_key)
  WHERE idempotency_key IS NOT NULL;

CREATE INDEX IF NOT EXISTS idx_cat_import_jobs_created_by_created
  ON public.catalogue_import_jobs (created_by, created_at DESC);

CREATE INDEX IF NOT EXISTS idx_cat_import_jobs_status_retention
  ON public.catalogue_import_jobs (status, retention_expires_at);

DROP TRIGGER IF EXISTS trg_catalogue_import_jobs_set_updated_at ON public.catalogue_import_jobs;
CREATE TRIGGER trg_catalogue_import_jobs_set_updated_at
  BEFORE UPDATE ON public.catalogue_import_jobs
  FOR EACH ROW EXECUTE FUNCTION public.set_updated_at();

-- ---------------------------------------------------------------------------
-- 3. Authoritative Import Rows Table (`service_role` only)
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS public.catalogue_import_rows (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  import_job_id UUID NOT NULL REFERENCES public.catalogue_import_jobs(id) ON DELETE CASCADE,
  sheet_name TEXT NOT NULL,
  row_number INTEGER NOT NULL,
  logical_group_key TEXT NULL,
  normalized_payload JSONB NOT NULL DEFAULT '{}'::jsonb,
  validation_status TEXT NOT NULL DEFAULT 'pending',
  execution_status TEXT NOT NULL DEFAULT 'pending',
  proposed_action TEXT NULL,
  error_codes TEXT[] NOT NULL DEFAULT ARRAY[]::TEXT[],
  error_messages TEXT[] NOT NULL DEFAULT ARRAY[]::TEXT[],
  warning_messages TEXT[] NOT NULL DEFAULT ARRAY[]::TEXT[],
  resource_id UUID NULL,
  expected_updated_at TIMESTAMPTZ NULL,
  processed_at TIMESTAMPTZ NULL,
  created_at TIMESTAMPTZ NOT NULL DEFAULT pg_catalog.now(),

  CONSTRAINT uq_cat_import_row_coord UNIQUE (import_job_id, sheet_name, row_number),
  CONSTRAINT cat_import_row_num_positive CHECK (row_number >= 2),
  CONSTRAINT cat_import_row_val_status_valid CHECK (
    validation_status IN ('pending', 'valid', 'invalid')
  ),
  CONSTRAINT cat_import_row_exec_status_valid CHECK (
    execution_status IN ('pending', 'succeeded', 'failed', 'skipped', 'reconciliation_required')
  ),
  CONSTRAINT cat_import_row_proposed_action_valid CHECK (
    proposed_action IS NULL OR proposed_action IN ('create', 'update', 'skip', 'conflict')
  )
);

CREATE INDEX IF NOT EXISTS idx_cat_import_rows_job_val
  ON public.catalogue_import_rows (import_job_id, validation_status, row_number);

CREATE INDEX IF NOT EXISTS idx_cat_import_rows_job_exec
  ON public.catalogue_import_rows (import_job_id, execution_status, sheet_name, row_number);

-- ---------------------------------------------------------------------------
-- 4. Strict Fail-Closed RLS & Grants (`service_role` only)
-- ---------------------------------------------------------------------------
ALTER TABLE public.catalogue_import_jobs ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.catalogue_import_rows ENABLE ROW LEVEL SECURITY;

REVOKE ALL ON TABLE public.catalogue_import_jobs FROM PUBLIC, anon, authenticated;
REVOKE ALL ON TABLE public.catalogue_import_rows FROM PUBLIC, anon, authenticated;
GRANT ALL ON TABLE public.catalogue_import_jobs TO service_role;
GRANT ALL ON TABLE public.catalogue_import_rows TO service_role;

-- ---------------------------------------------------------------------------
-- 5. Atomic `service_role`-Only Lifecycle RPCs (RBAC + Audit Enforced)
-- ---------------------------------------------------------------------------
CREATE OR REPLACE FUNCTION public.admin_create_catalogue_import_job(
  p_actor_user_id UUID,
  p_import_type TEXT,
  p_import_mode TEXT,
  p_template_version TEXT,
  p_source_filename TEXT,
  p_source_file_path TEXT,
  p_source_file_sha256 TEXT,
  p_source_mime_type TEXT,
  p_source_size_bytes BIGINT,
  p_request_id TEXT DEFAULT NULL
)
RETURNS JSONB
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = ''
AS $$
DECLARE
  v_row public.catalogue_import_jobs;
BEGIN
  IF NOT public.admin_has_permission(p_actor_user_id, 'catalogue.import.execute') THEN
    RETURN jsonb_build_object('outcome', 'forbidden');
  END IF;

  IF EXISTS (
    SELECT 1 FROM public.catalogue_import_jobs
    WHERE created_by = p_actor_user_id
      AND status IN ('uploaded', 'validating', 'queued', 'processing')
  ) THEN
    RETURN jsonb_build_object('outcome', 'concurrent_limit');
  END IF;

  INSERT INTO public.catalogue_import_jobs (
    created_by, import_type, import_mode, template_version,
    source_filename, source_file_path, source_file_sha256,
    source_mime_type, source_size_bytes, status
  )
  VALUES (
    p_actor_user_id, p_import_type, p_import_mode, p_template_version,
    p_source_filename, p_source_file_path, p_source_file_sha256,
    p_source_mime_type, p_source_size_bytes, 'uploaded'
  )
  RETURNING * INTO v_row;

  PERFORM public.record_admin_audit_log(
    p_actor_user_id,
    'catalogue.import.upload',
    'catalogue_import_jobs',
    v_row.id::TEXT,
    p_request_id,
    'succeeded',
    jsonb_build_object(
      'import_type', v_row.import_type,
      'import_mode', v_row.import_mode,
      'sha256', v_row.source_file_sha256,
      'size_bytes', v_row.source_size_bytes
    ),
    'Uploaded bulk import source file.'
  );

  RETURN jsonb_build_object('outcome', 'created', 'job', to_jsonb(v_row));
END;
$$;

CREATE OR REPLACE FUNCTION public.admin_request_catalogue_import_cancel(
  p_actor_user_id UUID,
  p_import_job_id UUID,
  p_request_id TEXT DEFAULT NULL
)
RETURNS JSONB
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = ''
AS $$
DECLARE
  v_row public.catalogue_import_jobs;
BEGIN
  IF NOT public.admin_has_permission(p_actor_user_id, 'catalogue.import.execute') THEN
    RETURN jsonb_build_object('outcome', 'forbidden');
  END IF;

  SELECT * INTO v_row
  FROM public.catalogue_import_jobs
  WHERE id = p_import_job_id
  FOR UPDATE;

  IF NOT FOUND THEN
    RETURN jsonb_build_object('outcome', 'not_found');
  END IF;

  IF v_row.status IN ('completed', 'partially_completed', 'failed', 'cancelled', 'reconciliation_required') THEN
    RETURN jsonb_build_object('outcome', 'invalid_transition');
  END IF;

  UPDATE public.catalogue_import_jobs
  SET
    cancellation_requested_at = COALESCE(cancellation_requested_at, pg_catalog.now()),
    status = CASE
      WHEN status IN ('uploaded', 'validation_failed', 'ready_for_import', 'queued') THEN 'cancelled'
      ELSE status
    END,
    completed_at = CASE
      WHEN status IN ('uploaded', 'validation_failed', 'ready_for_import', 'queued') THEN pg_catalog.now()
      ELSE completed_at
    END
  WHERE id = p_import_job_id
  RETURNING * INTO v_row;

  PERFORM public.record_admin_audit_log(
    p_actor_user_id,
    'catalogue.import.cancel',
    'catalogue_import_jobs',
    v_row.id::TEXT,
    p_request_id,
    'succeeded',
    jsonb_build_object('status', v_row.status),
    'Requested cancellation of bulk catalogue import.'
  );

  RETURN jsonb_build_object('outcome', 'updated', 'job', to_jsonb(v_row));
END;
$$;

REVOKE ALL ON FUNCTION public.admin_create_catalogue_import_job(UUID, TEXT, TEXT, TEXT, TEXT, TEXT, TEXT, TEXT, BIGINT, TEXT) FROM PUBLIC, anon, authenticated;
REVOKE ALL ON FUNCTION public.admin_request_catalogue_import_cancel(UUID, UUID, TEXT) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.admin_create_catalogue_import_job(UUID, TEXT, TEXT, TEXT, TEXT, TEXT, TEXT, TEXT, BIGINT, TEXT) TO service_role;
GRANT EXECUTE ON FUNCTION public.admin_request_catalogue_import_cancel(UUID, UUID, TEXT) TO service_role;
