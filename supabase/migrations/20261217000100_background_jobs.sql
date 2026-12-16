-- Ruumivo Durable Background Jobs Schema, Lease Fencing, Outbox & Lifecycle RPCs
-- Scope:
--   1. Create `public.background_jobs` as PostgreSQL source of truth for async worker jobs.
--   2. Enforce valid statuses, bounded progress (0..100), scoped idempotency uniqueness,
--      project/room referential rules, and immutable/terminal-state triggers.
--   3. Restrict direct `authenticated` access to `SELECT` on own rows only (`RLS`), blocking direct
--      client writes or status forgery.
--   4. Provide atomic `service_role`-only CAS & lease-fencing RPCs for submission,
--      claiming, progress/heartbeat, completion, retry/failure, cancellation, and crash recovery.

-- ---------------------------------------------------------------------------
-- 1. Table: public.background_jobs
-- ---------------------------------------------------------------------------
CREATE TABLE public.background_jobs (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  user_id UUID NOT NULL REFERENCES auth.users(id) ON DELETE CASCADE,
  project_id UUID NULL REFERENCES public.projects(id) ON DELETE SET NULL,
  room_id UUID NULL REFERENCES public.rooms(id) ON DELETE SET NULL,
  job_type TEXT NOT NULL,
  status TEXT NOT NULL DEFAULT 'queued',
  progress INTEGER NULL,
  attempt_count INTEGER NOT NULL DEFAULT 0,
  max_retries INTEGER NOT NULL DEFAULT 3,
  idempotency_key TEXT NULL,
  request_fingerprint TEXT NULL,
  payload JSONB NOT NULL DEFAULT '{}'::jsonb,
  result_summary JSONB NULL,
  error_code TEXT NULL,
  enqueue_state TEXT NOT NULL DEFAULT 'pending_enqueue',
  cancel_requested BOOLEAN NOT NULL DEFAULT false,
  cancel_requested_at TIMESTAMPTZ NULL,
  lease_token UUID NULL,
  lease_expires_at TIMESTAMPTZ NULL,
  next_retry_at TIMESTAMPTZ NULL,
  created_at TIMESTAMPTZ NOT NULL DEFAULT pg_catalog.now(),
  updated_at TIMESTAMPTZ NOT NULL DEFAULT pg_catalog.now(),
  started_at TIMESTAMPTZ NULL,
  completed_at TIMESTAMPTZ NULL,

  CONSTRAINT background_jobs_job_type_valid CHECK (
    job_type IN ('diagnostic_echo')
  ),
  CONSTRAINT background_jobs_status_valid CHECK (
    status IN ('queued', 'running', 'retrying', 'succeeded', 'failed', 'cancelled')
  ),
  CONSTRAINT background_jobs_progress_range CHECK (
    progress IS NULL OR (progress BETWEEN 0 AND 100)
  ),
  CONSTRAINT background_jobs_attempt_count_non_negative CHECK (
    attempt_count >= 0
  ),
  CONSTRAINT background_jobs_max_retries_range CHECK (
    max_retries BETWEEN 0 AND 10
  ),
  CONSTRAINT background_jobs_idempotency_key_valid CHECK (
    idempotency_key IS NULL
    OR (
      pg_catalog.char_length(pg_catalog.btrim(idempotency_key)) BETWEEN 1 AND 128
      AND pg_catalog.strpos(idempotency_key, E'\n') = 0
      AND pg_catalog.strpos(idempotency_key, E'\r') = 0
    )
  ),
  CONSTRAINT background_jobs_fingerprint_hex CHECK (
    request_fingerprint IS NULL OR request_fingerprint ~ '^[0-9a-f]{64}$'
  ),
  CONSTRAINT background_jobs_payload_size CHECK (
    pg_catalog.octet_length(payload::text) <= 65536
  ),
  CONSTRAINT background_jobs_result_summary_size CHECK (
    result_summary IS NULL OR pg_catalog.octet_length(result_summary::text) <= 16384
  ),
  CONSTRAINT background_jobs_error_code_length CHECK (
    error_code IS NULL OR pg_catalog.char_length(pg_catalog.btrim(error_code)) BETWEEN 1 AND 80
  ),
  CONSTRAINT background_jobs_enqueue_state_valid CHECK (
    enqueue_state IN ('pending_enqueue', 'enqueued', 'dispatch_failed')
  ),
  CONSTRAINT background_jobs_room_requires_project CHECK (
    room_id IS NULL OR project_id IS NOT NULL
  )
);

COMMENT ON TABLE public.background_jobs IS
  'Authoritative user-scoped background job tracking table; Redis holds only transient queue dispatch references.';

-- Prevent duplicate job creation per user, operation, and explicit idempotency key.
CREATE UNIQUE INDEX uq_background_jobs_user_op_idempotency
  ON public.background_jobs (user_id, job_type, idempotency_key)
  WHERE idempotency_key IS NOT NULL;

CREATE INDEX idx_background_jobs_user_status_created
  ON public.background_jobs (user_id, status, created_at DESC);

CREATE INDEX idx_background_jobs_project_id
  ON public.background_jobs (project_id)
  WHERE project_id IS NOT NULL;

CREATE INDEX idx_background_jobs_room_id
  ON public.background_jobs (room_id)
  WHERE room_id IS NOT NULL;

CREATE INDEX idx_background_jobs_active_leases
  ON public.background_jobs (status, lease_expires_at)
  WHERE status IN ('running', 'retrying');

CREATE INDEX idx_background_jobs_outbox_pending
  ON public.background_jobs (enqueue_state, created_at)
  WHERE enqueue_state IN ('pending_enqueue', 'dispatch_failed');

CREATE TRIGGER trg_background_jobs_set_updated_at
  BEFORE UPDATE ON public.background_jobs
  FOR EACH ROW
  EXECUTE FUNCTION public.set_updated_at();

-- ---------------------------------------------------------------------------
-- 2. Integrity, Secret-Rejection & Terminal-State Immutability Trigger
-- ---------------------------------------------------------------------------
CREATE OR REPLACE FUNCTION public.enforce_background_job_integrity()
RETURNS TRIGGER
LANGUAGE plpgsql
SET search_path = ''
AS $$
DECLARE
  v_payload_lower TEXT;
BEGIN
  IF current_user IN ('anon', 'authenticated') THEN
    RAISE EXCEPTION 'Direct client mutations to background_jobs are forbidden.'
      USING ERRCODE = '42501';
  END IF;

  IF TG_OP = 'DELETE' THEN
    RETURN OLD;
  END IF;

  v_payload_lower := pg_catalog.lower(NEW.payload::text);
  IF v_payload_lower ~ '"(access_token|refresh_token|signed_url|signedurl|supabase_secret_key|service_role|redis_password|password)"\s*:' THEN
    RAISE EXCEPTION 'Sensitive credentials or signed URLs must not be persisted in background_jobs payload.'
      USING ERRCODE = '23514';
  END IF;

  IF TG_OP = 'UPDATE' THEN
    IF NEW.id IS DISTINCT FROM OLD.id
       OR NEW.user_id IS DISTINCT FROM OLD.user_id
       OR NEW.job_type IS DISTINCT FROM OLD.job_type
       OR NEW.idempotency_key IS DISTINCT FROM OLD.idempotency_key
       OR NEW.created_at IS DISTINCT FROM OLD.created_at
    THEN
      RAISE EXCEPTION 'Immutable background_jobs ownership or identity fields cannot be modified.'
        USING ERRCODE = '23514';
    END IF;

    IF OLD.status IN ('succeeded', 'failed', 'cancelled') THEN
      IF NEW.status IS DISTINCT FROM OLD.status
         OR NEW.error_code IS DISTINCT FROM OLD.error_code
         OR NEW.result_summary IS DISTINCT FROM OLD.result_summary
         OR NEW.completed_at IS DISTINCT FROM OLD.completed_at
      THEN
        RAISE EXCEPTION 'Terminal background job state (%) cannot be overwritten.', OLD.status
          USING ERRCODE = '55000';
      END IF;
    END IF;
  END IF;

  RETURN NEW;
END;
$$;

CREATE TRIGGER trg_background_jobs_integrity
  BEFORE INSERT OR UPDATE OR DELETE ON public.background_jobs
  FOR EACH ROW
  EXECUTE FUNCTION public.enforce_background_job_integrity();

-- ---------------------------------------------------------------------------
-- 3. Row Level Security & Least-Privilege Grants (`SELECT` own rows only)
-- ---------------------------------------------------------------------------
ALTER TABLE public.background_jobs ENABLE ROW LEVEL SECURITY;

REVOKE ALL ON TABLE public.background_jobs FROM PUBLIC, anon, authenticated;
GRANT SELECT ON TABLE public.background_jobs TO authenticated;

CREATE POLICY background_jobs_select_own
  ON public.background_jobs
  FOR SELECT
  TO authenticated
  USING ((SELECT auth.uid()) = user_id);

-- ---------------------------------------------------------------------------
-- 4. Helper: Serialize safe client representation without payloads or lease tokens
-- ---------------------------------------------------------------------------
CREATE OR REPLACE FUNCTION public._serialize_background_job_row(p_row public.background_jobs)
RETURNS JSONB
LANGUAGE sql
IMMUTABLE
SET search_path = ''
AS $$
  SELECT jsonb_build_object(
    'id', p_row.id,
    'user_id', p_row.user_id,
    'project_id', p_row.project_id,
    'room_id', p_row.room_id,
    'job_type', p_row.job_type,
    'status', p_row.status,
    'progress', p_row.progress,
    'attempt_count', p_row.attempt_count,
    'max_retries', p_row.max_retries,
    'cancel_requested', p_row.cancel_requested,
    'error_code', p_row.error_code,
    'enqueue_state', p_row.enqueue_state,
    'created_at', p_row.created_at,
    'updated_at', p_row.updated_at,
    'started_at', p_row.started_at,
    'completed_at', p_row.completed_at
  );
$$;

-- ---------------------------------------------------------------------------
-- 5. Atomic Trusted `service_role` Submission, Claiming, Progress & Recovery RPCs
-- ---------------------------------------------------------------------------
CREATE OR REPLACE FUNCTION public.create_or_get_background_job(
  p_user_id UUID,
  p_job_type TEXT,
  p_project_id UUID DEFAULT NULL,
  p_room_id UUID DEFAULT NULL,
  p_max_retries INTEGER DEFAULT 3,
  p_idempotency_key TEXT DEFAULT NULL,
  p_request_fingerprint TEXT DEFAULT NULL,
  p_payload JSONB DEFAULT '{}'::jsonb,
  p_max_pending_per_user INTEGER DEFAULT 5
)
RETURNS JSONB
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = ''
AS $$
DECLARE
  v_existing public.background_jobs;
  v_created public.background_jobs;
  v_pending_count INTEGER;
  v_project_status TEXT;
BEGIN
  IF p_user_id IS NULL OR p_job_type IS NULL THEN
    RETURN jsonb_build_object('outcome', 'invalid_argument', 'job', NULL);
  END IF;

  -- Serialize simultaneous submissions per (user_id, job_type) to avoid idempotency & quota races.
  PERFORM pg_catalog.pg_advisory_xact_lock(
    pg_catalog.hashtext(p_user_id::text || ':' || p_job_type)
  );

  IF p_project_id IS NOT NULL THEN
    SELECT p.status
      INTO v_project_status
    FROM public.projects AS p
    WHERE p.id = p_project_id
      AND p.user_id = p_user_id;

    IF NOT FOUND THEN
      RETURN jsonb_build_object('outcome', 'project_not_found', 'job', NULL);
    END IF;
    IF v_project_status = 'archived' THEN
      RETURN jsonb_build_object('outcome', 'project_archived', 'job', NULL);
    END IF;

    IF p_room_id IS NOT NULL THEN
      PERFORM 1
      FROM public.rooms AS r
      WHERE r.id = p_room_id
        AND r.project_id = p_project_id;
      IF NOT FOUND THEN
        RETURN jsonb_build_object('outcome', 'room_not_found', 'job', NULL);
      END IF;
    END IF;
  ELSIF p_room_id IS NOT NULL THEN
    RETURN jsonb_build_object('outcome', 'invalid_argument', 'job', NULL);
  END IF;

  IF p_idempotency_key IS NOT NULL THEN
    SELECT *
      INTO v_existing
    FROM public.background_jobs AS bj
    WHERE bj.user_id = p_user_id
      AND bj.job_type = p_job_type
      AND bj.idempotency_key = p_idempotency_key;

    IF FOUND THEN
      IF v_existing.request_fingerprint IS DISTINCT FROM p_request_fingerprint THEN
        RETURN jsonb_build_object('outcome', 'idempotency_conflict', 'job', NULL);
      END IF;
      RETURN jsonb_build_object(
        'outcome', 'existing',
        'job', public._serialize_background_job_row(v_existing)
      );
    END IF;
  END IF;

  SELECT pg_catalog.count(*)::integer
    INTO v_pending_count
  FROM public.background_jobs AS bj
  WHERE bj.user_id = p_user_id
    AND bj.status IN ('queued', 'running', 'retrying');

  IF v_pending_count >= COALESCE(p_max_pending_per_user, 5) THEN
    RETURN jsonb_build_object('outcome', 'limit_exceeded', 'job', NULL);
  END IF;

  INSERT INTO public.background_jobs (
    user_id,
    project_id,
    room_id,
    job_type,
    status,
    max_retries,
    idempotency_key,
    request_fingerprint,
    payload,
    enqueue_state
  )
  VALUES (
    p_user_id,
    p_project_id,
    p_room_id,
    p_job_type,
    'queued',
    p_max_retries,
    p_idempotency_key,
    p_request_fingerprint,
    COALESCE(p_payload, '{}'::jsonb),
    'pending_enqueue'
  )
  RETURNING * INTO v_created;

  RETURN jsonb_build_object(
    'outcome', 'created',
    'job', public._serialize_background_job_row(v_created)
  );
END;
$$;

CREATE OR REPLACE FUNCTION public.mark_background_job_dispatched(p_job_id UUID)
RETURNS JSONB
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = ''
AS $$
DECLARE
  v_row public.background_jobs;
BEGIN
  UPDATE public.background_jobs
  SET enqueue_state = 'enqueued'
  WHERE id = p_job_id
    AND enqueue_state IN ('pending_enqueue', 'dispatch_failed')
  RETURNING * INTO v_row;

  IF NOT FOUND THEN
    SELECT * INTO v_row FROM public.background_jobs WHERE id = p_job_id;
    IF NOT FOUND THEN
      RETURN jsonb_build_object('outcome', 'not_found', 'job', NULL);
    END IF;
  END IF;

  RETURN jsonb_build_object(
    'outcome', 'ok',
    'job', public._serialize_background_job_row(v_row)
  );
END;
$$;

CREATE OR REPLACE FUNCTION public.mark_background_job_dispatch_failed(
  p_job_id UUID,
  p_error_code TEXT DEFAULT 'queue_dispatch_failed'
)
RETURNS JSONB
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = ''
AS $$
DECLARE
  v_row public.background_jobs;
BEGIN
  UPDATE public.background_jobs
  SET status = 'failed',
      enqueue_state = 'dispatch_failed',
      error_code = COALESCE(p_error_code, 'queue_dispatch_failed'),
      completed_at = pg_catalog.now()
  WHERE id = p_job_id
    AND status = 'queued'
    AND attempt_count = 0
  RETURNING * INTO v_row;

  IF NOT FOUND THEN
    RETURN jsonb_build_object('outcome', 'not_modified', 'job', NULL);
  END IF;

  RETURN jsonb_build_object(
    'outcome', 'marked_failed',
    'job', public._serialize_background_job_row(v_row)
  );
END;
$$;

CREATE OR REPLACE FUNCTION public.request_cancel_background_job(
  p_user_id UUID,
  p_job_id UUID
)
RETURNS JSONB
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = ''
AS $$
DECLARE
  v_row public.background_jobs;
BEGIN
  SELECT *
    INTO v_row
  FROM public.background_jobs AS bj
  WHERE bj.id = p_job_id
    AND bj.user_id = p_user_id
  FOR UPDATE;

  IF NOT FOUND THEN
    RETURN jsonb_build_object('outcome', 'not_found', 'job', NULL);
  END IF;

  IF v_row.status = 'cancelled' THEN
    RETURN jsonb_build_object('outcome', 'already_cancelled', 'job', public._serialize_background_job_row(v_row));
  END IF;

  IF v_row.status IN ('succeeded', 'failed') THEN
    RETURN jsonb_build_object('outcome', 'terminal_conflict', 'job', public._serialize_background_job_row(v_row));
  END IF;

  IF v_row.status IN ('queued', 'retrying') THEN
    UPDATE public.background_jobs
    SET status = 'cancelled',
        cancel_requested = true,
        cancel_requested_at = COALESCE(cancel_requested_at, pg_catalog.now()),
        completed_at = pg_catalog.now(),
        lease_token = NULL,
        lease_expires_at = NULL,
        next_retry_at = NULL
    WHERE id = p_job_id
    RETURNING * INTO v_row;

    RETURN jsonb_build_object('outcome', 'cancelled', 'job', public._serialize_background_job_row(v_row));
  END IF;

  -- Status is `running`: record cancellation request without faking completion prematurely.
  UPDATE public.background_jobs
  SET cancel_requested = true,
      cancel_requested_at = COALESCE(cancel_requested_at, pg_catalog.now())
  WHERE id = p_job_id
  RETURNING * INTO v_row;

  RETURN jsonb_build_object('outcome', 'cancel_requested', 'job', public._serialize_background_job_row(v_row));
END;
$$;

CREATE OR REPLACE FUNCTION public.claim_background_job_attempt(
  p_job_id UUID,
  p_lease_seconds INTEGER DEFAULT 360
)
RETURNS JSONB
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = ''
AS $$
DECLARE
  v_row public.background_jobs;
  v_lease_token UUID;
  v_proj_status TEXT;
BEGIN
  SELECT *
    INTO v_row
  FROM public.background_jobs AS bj
  WHERE bj.id = p_job_id
  FOR UPDATE;

  IF NOT FOUND THEN
    RETURN jsonb_build_object('outcome', 'not_found', 'lease_token', NULL, 'job', NULL, 'payload', NULL);
  END IF;

  IF v_row.status IN ('succeeded', 'failed', 'cancelled') THEN
    RETURN jsonb_build_object('outcome', 'skipped_terminal', 'lease_token', NULL, 'job', public._serialize_background_job_row(v_row), 'payload', NULL);
  END IF;

  IF v_row.cancel_requested THEN
    UPDATE public.background_jobs
    SET status = 'cancelled',
        completed_at = pg_catalog.now(),
        lease_token = NULL,
        lease_expires_at = NULL,
        next_retry_at = NULL
    WHERE id = p_job_id
    RETURNING * INTO v_row;
    RETURN jsonb_build_object('outcome', 'skipped_cancelled', 'lease_token', NULL, 'job', public._serialize_background_job_row(v_row), 'payload', NULL);
  END IF;

  IF v_row.status = 'running' AND v_row.lease_expires_at IS NOT NULL AND v_row.lease_expires_at > pg_catalog.now() THEN
    RETURN jsonb_build_object('outcome', 'skipped_already_running', 'lease_token', NULL, 'job', public._serialize_background_job_row(v_row), 'payload', NULL);
  END IF;

  IF v_row.project_id IS NOT NULL THEN
    SELECT p.status
      INTO v_proj_status
    FROM public.projects AS p
    WHERE p.id = v_row.project_id
      AND p.user_id = v_row.user_id;

    IF NOT FOUND OR v_proj_status = 'archived' THEN
      UPDATE public.background_jobs
      SET status = 'failed',
          error_code = 'resource_unavailable',
          completed_at = pg_catalog.now(),
          lease_token = NULL,
          lease_expires_at = NULL
      WHERE id = p_job_id
      RETURNING * INTO v_row;
      RETURN jsonb_build_object('outcome', 'resource_invalid', 'lease_token', NULL, 'job', public._serialize_background_job_row(v_row), 'payload', NULL);
    END IF;

    IF v_row.room_id IS NOT NULL THEN
      PERFORM 1 FROM public.rooms AS r WHERE r.id = v_row.room_id AND r.project_id = v_row.project_id;
      IF NOT FOUND THEN
        UPDATE public.background_jobs
        SET status = 'failed',
            error_code = 'resource_unavailable',
            completed_at = pg_catalog.now(),
            lease_token = NULL,
            lease_expires_at = NULL
        WHERE id = p_job_id
        RETURNING * INTO v_row;
        RETURN jsonb_build_object('outcome', 'resource_invalid', 'lease_token', NULL, 'job', public._serialize_background_job_row(v_row), 'payload', NULL);
      END IF;
    END IF;
  END IF;

  v_lease_token := gen_random_uuid();
  UPDATE public.background_jobs
  SET status = 'running',
      attempt_count = attempt_count + 1,
      enqueue_state = 'enqueued',
      started_at = COALESCE(started_at, pg_catalog.now()),
      lease_token = v_lease_token,
      lease_expires_at = pg_catalog.now() + pg_catalog.make_interval(secs => GREATEST(COALESCE(p_lease_seconds, 360), 15)),
      next_retry_at = NULL
  WHERE id = p_job_id
  RETURNING * INTO v_row;

  RETURN jsonb_build_object(
    'outcome', 'claimed',
    'lease_token', v_lease_token,
    'job', public._serialize_background_job_row(v_row),
    'payload', v_row.payload
  );
END;
$$;

CREATE OR REPLACE FUNCTION public.update_background_job_progress(
  p_job_id UUID,
  p_lease_token UUID,
  p_progress INTEGER DEFAULT NULL,
  p_extend_lease_seconds INTEGER DEFAULT 360
)
RETURNS JSONB
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = ''
AS $$
DECLARE
  v_row public.background_jobs;
BEGIN
  IF p_progress IS NOT NULL AND (p_progress < 0 OR p_progress > 100) THEN
    RETURN jsonb_build_object('outcome', 'invalid_progress', 'cancel_requested', false);
  END IF;

  UPDATE public.background_jobs
  SET progress = COALESCE(p_progress, progress),
      lease_expires_at = pg_catalog.now() + pg_catalog.make_interval(secs => GREATEST(COALESCE(p_extend_lease_seconds, 360), 15))
  WHERE id = p_job_id
    AND status = 'running'
    AND lease_token = p_lease_token
  RETURNING * INTO v_row;

  IF NOT FOUND THEN
    RETURN jsonb_build_object('outcome', 'stale_lease', 'cancel_requested', false);
  END IF;

  RETURN jsonb_build_object(
    'outcome', 'updated',
    'cancel_requested', v_row.cancel_requested
  );
END;
$$;

CREATE OR REPLACE FUNCTION public.complete_background_job_attempt(
  p_job_id UUID,
  p_lease_token UUID,
  p_result_summary JSONB DEFAULT NULL
)
RETURNS JSONB
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = ''
AS $$
DECLARE
  v_row public.background_jobs;
BEGIN
  UPDATE public.background_jobs
  SET status = 'succeeded',
      progress = 100,
      error_code = NULL,
      result_summary = p_result_summary,
      lease_token = NULL,
      lease_expires_at = NULL,
      next_retry_at = NULL,
      completed_at = pg_catalog.now()
  WHERE id = p_job_id
    AND status = 'running'
    AND lease_token = p_lease_token
  RETURNING * INTO v_row;

  IF NOT FOUND THEN
    RETURN jsonb_build_object('outcome', 'stale_lease', 'job', NULL);
  END IF;

  RETURN jsonb_build_object(
    'outcome', 'succeeded',
    'job', public._serialize_background_job_row(v_row)
  );
END;
$$;

CREATE OR REPLACE FUNCTION public.acknowledge_background_job_cancelled(
  p_job_id UUID,
  p_lease_token UUID
)
RETURNS JSONB
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = ''
AS $$
DECLARE
  v_row public.background_jobs;
BEGIN
  UPDATE public.background_jobs
  SET status = 'cancelled',
      cancel_requested = true,
      cancel_requested_at = COALESCE(cancel_requested_at, pg_catalog.now()),
      lease_token = NULL,
      lease_expires_at = NULL,
      next_retry_at = NULL,
      completed_at = pg_catalog.now()
  WHERE id = p_job_id
    AND status = 'running'
    AND lease_token = p_lease_token
  RETURNING * INTO v_row;

  IF NOT FOUND THEN
    RETURN jsonb_build_object('outcome', 'stale_lease', 'job', NULL);
  END IF;

  RETURN jsonb_build_object(
    'outcome', 'cancelled',
    'job', public._serialize_background_job_row(v_row)
  );
END;
$$;

CREATE OR REPLACE FUNCTION public.fail_or_retry_background_job(
  p_job_id UUID,
  p_lease_token UUID,
  p_retryable BOOLEAN,
  p_error_code TEXT,
  p_next_retry_at TIMESTAMPTZ DEFAULT NULL
)
RETURNS JSONB
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = ''
AS $$
DECLARE
  v_row public.background_jobs;
  v_can_retry BOOLEAN;
BEGIN
  SELECT *
    INTO v_row
  FROM public.background_jobs AS bj
  WHERE bj.id = p_job_id
    AND bj.status = 'running'
    AND bj.lease_token = p_lease_token
  FOR UPDATE;

  IF NOT FOUND THEN
    RETURN jsonb_build_object('outcome', 'stale_lease', 'job', NULL);
  END IF;

  IF v_row.cancel_requested THEN
    UPDATE public.background_jobs
    SET status = 'cancelled',
        lease_token = NULL,
        lease_expires_at = NULL,
        next_retry_at = NULL,
        completed_at = pg_catalog.now()
    WHERE id = p_job_id
    RETURNING * INTO v_row;
    RETURN jsonb_build_object('outcome', 'cancelled', 'job', public._serialize_background_job_row(v_row));
  END IF;

  -- attempt_count = 1 is initial execution; <= max_retries allows max_retries retries cleanly.
  v_can_retry := COALESCE(p_retryable, false) AND (v_row.attempt_count <= v_row.max_retries);

  IF v_can_retry THEN
    UPDATE public.background_jobs
    SET status = 'retrying',
        error_code = COALESCE(p_error_code, 'transient_worker_error'),
        lease_token = NULL,
        lease_expires_at = NULL,
        next_retry_at = COALESCE(p_next_retry_at, pg_catalog.now() + interval '5 seconds')
    WHERE id = p_job_id
    RETURNING * INTO v_row;
    RETURN jsonb_build_object('outcome', 'retrying', 'job', public._serialize_background_job_row(v_row));
  END IF;

  UPDATE public.background_jobs
  SET status = 'failed',
      error_code = COALESCE(p_error_code, 'job_execution_failed'),
      lease_token = NULL,
      lease_expires_at = NULL,
      next_retry_at = NULL,
      completed_at = pg_catalog.now()
  WHERE id = p_job_id
  RETURNING * INTO v_row;
  RETURN jsonb_build_object('outcome', 'failed', 'job', public._serialize_background_job_row(v_row));
END;
$$;

CREATE OR REPLACE FUNCTION public.recover_stale_background_jobs(
  p_limit INTEGER DEFAULT 50,
  p_dispatch_grace_seconds INTEGER DEFAULT 30
)
RETURNS JSONB
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = ''
AS $$
DECLARE
  v_job public.background_jobs;
  v_requeue_ids UUID[] := ARRAY[]::UUID[];
  v_failed_ids UUID[] := ARRAY[]::UUID[];
  v_cancelled_ids UUID[] := ARRAY[]::UUID[];
BEGIN
  -- 1. Reclaim expired running worker leases atomically.
  FOR v_job IN
    SELECT *
    FROM public.background_jobs
    WHERE status = 'running'
      AND lease_expires_at IS NOT NULL
      AND lease_expires_at < pg_catalog.now()
    ORDER BY lease_expires_at ASC
    LIMIT GREATEST(COALESCE(p_limit, 50), 1)
    FOR UPDATE SKIP LOCKED
  LOOP
    IF v_job.cancel_requested THEN
      UPDATE public.background_jobs
      SET status = 'cancelled',
          lease_token = NULL,
          lease_expires_at = NULL,
          next_retry_at = NULL,
          completed_at = pg_catalog.now()
      WHERE id = v_job.id;
      v_cancelled_ids := pg_catalog.array_append(v_cancelled_ids, v_job.id);
    ELSIF v_job.attempt_count <= v_job.max_retries THEN
      UPDATE public.background_jobs
      SET status = 'retrying',
          error_code = 'worker_lease_expired',
          lease_token = NULL,
          lease_expires_at = NULL,
          next_retry_at = pg_catalog.now()
      WHERE id = v_job.id;
      v_requeue_ids := pg_catalog.array_append(v_requeue_ids, v_job.id);
    ELSE
      UPDATE public.background_jobs
      SET status = 'failed',
          error_code = 'worker_lease_expired',
          lease_token = NULL,
          lease_expires_at = NULL,
          next_retry_at = NULL,
          completed_at = pg_catalog.now()
      WHERE id = v_job.id;
      v_failed_ids := pg_catalog.array_append(v_failed_ids, v_job.id);
    END IF;
  END LOOP;

  -- 2. Reconcile orphaned `pending_enqueue` outbox records older than grace window.
  FOR v_job IN
    SELECT *
    FROM public.background_jobs
    WHERE status = 'queued'
      AND enqueue_state = 'pending_enqueue'
      AND attempt_count = 0
      AND created_at < pg_catalog.now() - pg_catalog.make_interval(secs => GREATEST(COALESCE(p_dispatch_grace_seconds, 30), 5))
    ORDER BY created_at ASC
    LIMIT GREATEST(COALESCE(p_limit, 50), 1)
    FOR UPDATE SKIP LOCKED
  LOOP
    v_requeue_ids := pg_catalog.array_append(v_requeue_ids, v_job.id);
  END LOOP;

  RETURN jsonb_build_object(
    'requeue_ids', to_jsonb(v_requeue_ids),
    'failed_ids', to_jsonb(v_failed_ids),
    'cancelled_ids', to_jsonb(v_cancelled_ids)
  );
END;
$$;

REVOKE ALL ON FUNCTION public._serialize_background_job_row(public.background_jobs)
  FROM PUBLIC, anon, authenticated;
REVOKE ALL ON FUNCTION public.create_or_get_background_job(UUID, TEXT, UUID, UUID, INTEGER, TEXT, TEXT, JSONB, INTEGER)
  FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.create_or_get_background_job(UUID, TEXT, UUID, UUID, INTEGER, TEXT, TEXT, JSONB, INTEGER)
  TO service_role;

REVOKE ALL ON FUNCTION public.mark_background_job_dispatched(UUID)
  FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.mark_background_job_dispatched(UUID)
  TO service_role;

REVOKE ALL ON FUNCTION public.mark_background_job_dispatch_failed(UUID, TEXT)
  FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.mark_background_job_dispatch_failed(UUID, TEXT)
  TO service_role;

REVOKE ALL ON FUNCTION public.request_cancel_background_job(UUID, UUID)
  FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.request_cancel_background_job(UUID, UUID)
  TO service_role;

REVOKE ALL ON FUNCTION public.claim_background_job_attempt(UUID, INTEGER)
  FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.claim_background_job_attempt(UUID, INTEGER)
  TO service_role;

REVOKE ALL ON FUNCTION public.update_background_job_progress(UUID, UUID, INTEGER, INTEGER)
  FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.update_background_job_progress(UUID, UUID, INTEGER, INTEGER)
  TO service_role;

REVOKE ALL ON FUNCTION public.complete_background_job_attempt(UUID, UUID, JSONB)
  FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.complete_background_job_attempt(UUID, UUID, JSONB)
  TO service_role;

REVOKE ALL ON FUNCTION public.acknowledge_background_job_cancelled(UUID, UUID)
  FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.acknowledge_background_job_cancelled(UUID, UUID)
  TO service_role;

REVOKE ALL ON FUNCTION public.fail_or_retry_background_job(UUID, UUID, BOOLEAN, TEXT, TIMESTAMPTZ)
  FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.fail_or_retry_background_job(UUID, UUID, BOOLEAN, TEXT, TIMESTAMPTZ)
  TO service_role;

REVOKE ALL ON FUNCTION public.recover_stale_background_jobs(INTEGER, INTEGER)
  FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.recover_stale_background_jobs(INTEGER, INTEGER)
  TO service_role;
