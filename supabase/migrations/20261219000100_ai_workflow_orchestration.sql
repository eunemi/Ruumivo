-- Ruumivo Asynchronous AI Generation Workflow & Durable Spending Guard Migration (PART 12.8)
-- Scope:
--   1. Allow `generate_room_design` in `public.background_jobs.job_type` CHECK constraint.
--   2. Add `public.design_generation_workflows`: 1:1 stage/progress/availability companion
--      table without duplicating authoritative `public.background_jobs` lifecycle or leases.
--   3. Add `public.ai_spending_ceilings`: fail-closed durable authorization ledger (missing
--      or emergency-disabled row rejects live billable provider operations).
--   4. Add `public.ai_provider_operations`: durable billable operation intent, submission
--      state, provider_request_id, and uncertainty tracking before external AI execution.
--   5. Provide atomic `service_role`-only SECURITY DEFINER RPCs with locked search_path
--      for submission, stage advancement, spending reservation, finalization, and recovery.
--   6. Enforce RLS (`SELECT`-only own rows for workflows/operations; zero client access to
--      spending ceilings; zero `anon` access across all new tables).

-- ---------------------------------------------------------------------------
-- 1. Extend public.background_jobs allowed job types
-- ---------------------------------------------------------------------------
ALTER TABLE public.background_jobs
  DROP CONSTRAINT IF EXISTS background_jobs_job_type_valid;

ALTER TABLE public.background_jobs
  ADD CONSTRAINT background_jobs_job_type_valid CHECK (
    job_type IN ('diagnostic_echo', 'generate_room_design')
  );

-- ---------------------------------------------------------------------------
-- 2. Table: public.design_generation_workflows (1:1 with generation request & job)
-- ---------------------------------------------------------------------------
CREATE TABLE public.design_generation_workflows (
  generation_request_id UUID PRIMARY KEY REFERENCES public.design_generation_requests(id) ON DELETE CASCADE,
  background_job_id UUID NOT NULL UNIQUE REFERENCES public.background_jobs(id) ON DELETE CASCADE,
  user_id UUID NOT NULL REFERENCES auth.users(id) ON DELETE CASCADE,
  current_stage TEXT NOT NULL DEFAULT 'awaiting_worker',
  progress_type TEXT NOT NULL DEFAULT 'application_stage_estimate',
  stage_started_at TIMESTAMPTZ NULL,
  stage_completed_at TIMESTAMPTZ NULL,
  stage_history JSONB NOT NULL DEFAULT '[]'::jsonb,
  design_availability TEXT NOT NULL DEFAULT 'none',
  available_design_ids UUID[] NOT NULL DEFAULT ARRAY[]::UUID[],
  outcome_uncertain BOOLEAN NOT NULL DEFAULT false,
  normalized_error_code TEXT NULL,
  user_safe_error_message TEXT NULL,
  compatible_room_analysis_id UUID NULL REFERENCES public.room_analyses(id) ON DELETE SET NULL,
  consent_policy_version TEXT NULL,
  created_at TIMESTAMPTZ NOT NULL DEFAULT pg_catalog.now(),
  updated_at TIMESTAMPTZ NOT NULL DEFAULT pg_catalog.now(),

  CONSTRAINT gen_wf_stage_valid CHECK (
    current_stage IN (
      'awaiting_worker',
      'validating_source',
      'analyzing_room',
      'constructing_prompt',
      'generating_image',
      'validating_image',
      'evaluating_geometry',
      'persisting_design',
      'finalizing',
      'completed'
    )
  ),
  CONSTRAINT gen_wf_progress_type_valid CHECK (
    progress_type IN ('application_stage_estimate', 'indeterminate')
  ),
  CONSTRAINT gen_wf_availability_valid CHECK (
    design_availability IN ('none', 'pending', 'available', 'review_required', 'rejected', 'unavailable')
  ),
  CONSTRAINT gen_wf_error_code_len CHECK (
    normalized_error_code IS NULL
    OR pg_catalog.char_length(pg_catalog.btrim(normalized_error_code)) BETWEEN 1 AND 80
  ),
  CONSTRAINT gen_wf_error_msg_len CHECK (
    user_safe_error_message IS NULL
    OR pg_catalog.char_length(pg_catalog.btrim(user_safe_error_message)) BETWEEN 1 AND 400
  ),
  CONSTRAINT gen_wf_consent_ver_len CHECK (
    consent_policy_version IS NULL
    OR pg_catalog.char_length(pg_catalog.btrim(consent_policy_version)) BETWEEN 1 AND 64
  ),
  CONSTRAINT gen_wf_stage_history_safe CHECK (
    pg_catalog.jsonb_typeof(stage_history) = 'array'
    AND pg_catalog.pg_column_size(stage_history) <= 16384
    AND NOT public.jsonb_has_disallowed_persistence_content(stage_history)
  ),
  CONSTRAINT gen_wf_available_ids_consistency CHECK (
    design_availability <> 'available' OR pg_catalog.cardinality(available_design_ids) >= 1
  )
);

COMMENT ON TABLE public.design_generation_workflows IS
  'Tracks AI workflow stages, stage history, design availability, and uncertainty without duplicating background_jobs leases/status.';

CREATE INDEX idx_design_gen_wf_user_created
  ON public.design_generation_workflows (user_id, created_at DESC);

CREATE INDEX idx_design_gen_wf_stage
  ON public.design_generation_workflows (current_stage, updated_at)
  WHERE current_stage <> 'completed';

CREATE TRIGGER trg_design_gen_wf_set_updated_at
  BEFORE UPDATE ON public.design_generation_workflows
  FOR EACH ROW
  EXECUTE FUNCTION public.set_updated_at();

-- ---------------------------------------------------------------------------
-- 3. Table: public.ai_spending_ceilings (fail-closed durable spending guard)
-- ---------------------------------------------------------------------------
CREATE TABLE public.ai_spending_ceilings (
  scope_key TEXT PRIMARY KEY,
  user_id UUID NULL REFERENCES auth.users(id) ON DELETE CASCADE,
  max_operations INTEGER NOT NULL,
  used_operations INTEGER NOT NULL DEFAULT 0,
  max_concurrent_jobs INTEGER NOT NULL,
  max_total_cost_usd NUMERIC(12, 6) NOT NULL,
  reserved_cost_usd NUMERIC(12, 6) NOT NULL DEFAULT 0,
  spent_cost_usd NUMERIC(12, 6) NOT NULL DEFAULT 0,
  emergency_disabled BOOLEAN NOT NULL DEFAULT true,
  approved_by TEXT NOT NULL,
  authorization_reference TEXT NOT NULL,
  expires_at TIMESTAMPTZ NULL,
  created_at TIMESTAMPTZ NOT NULL DEFAULT pg_catalog.now(),
  updated_at TIMESTAMPTZ NOT NULL DEFAULT pg_catalog.now(),

  CONSTRAINT ai_ceiling_scope_key_valid CHECK (
    scope_key = 'global'
    OR (user_id IS NOT NULL AND scope_key = 'user:' || user_id::text)
  ),
  CONSTRAINT ai_ceiling_ops_non_neg CHECK (
    max_operations >= 0 AND used_operations >= 0 AND used_operations <= max_operations
  ),
  CONSTRAINT ai_ceiling_conc_non_neg CHECK (max_concurrent_jobs >= 0),
  CONSTRAINT ai_ceiling_cost_non_neg CHECK (
    max_total_cost_usd >= 0
    AND reserved_cost_usd >= 0
    AND spent_cost_usd >= 0
    AND (reserved_cost_usd + spent_cost_usd) <= max_total_cost_usd
  ),
  CONSTRAINT ai_ceiling_approver_len CHECK (pg_catalog.char_length(pg_catalog.btrim(approved_by)) BETWEEN 2 AND 120),
  CONSTRAINT ai_ceiling_ref_len CHECK (pg_catalog.char_length(pg_catalog.btrim(authorization_reference)) BETWEEN 3 AND 160)
);

COMMENT ON TABLE public.ai_spending_ceilings IS
  'Fail-closed durable AI spending & operation ceiling ledger; missing, expired, or emergency_disabled rows deny live AI calls.';

CREATE TRIGGER trg_ai_spending_ceilings_set_updated_at
  BEFORE UPDATE ON public.ai_spending_ceilings
  FOR EACH ROW
  EXECUTE FUNCTION public.set_updated_at();

-- ---------------------------------------------------------------------------
-- 4. Table: public.ai_provider_operations (durable billable operation ledger)
-- ---------------------------------------------------------------------------
CREATE TABLE public.ai_provider_operations (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  operation_id UUID NOT NULL,
  attempt_number INTEGER NOT NULL DEFAULT 1,
  generation_request_id UUID NOT NULL REFERENCES public.design_generation_requests(id) ON DELETE CASCADE,
  user_id UUID NOT NULL REFERENCES auth.users(id) ON DELETE CASCADE,
  operation_type TEXT NOT NULL,
  provider TEXT NOT NULL,
  model TEXT NOT NULL,
  submission_state TEXT NOT NULL DEFAULT 'reserved',
  provider_request_id TEXT NULL,
  authorized_max_cost_usd NUMERIC(12, 6) NOT NULL,
  estimated_cost_usd NUMERIC(12, 6) NULL,
  actual_cost_usd NUMERIC(12, 6) NULL,
  outcome_certainty TEXT NOT NULL DEFAULT 'certain',
  error_code TEXT NULL,
  is_simulated BOOLEAN NOT NULL DEFAULT false,
  submitted_at TIMESTAMPTZ NULL,
  completed_at TIMESTAMPTZ NULL,
  created_at TIMESTAMPTZ NOT NULL DEFAULT pg_catalog.now(),
  updated_at TIMESTAMPTZ NOT NULL DEFAULT pg_catalog.now(),

  CONSTRAINT ai_prov_op_attempt_pos CHECK (attempt_number >= 1),
  CONSTRAINT ai_prov_op_type_valid CHECK (
    operation_type IN ('room_analysis', 'image_generation', 'geometry_evaluation')
  ),
  CONSTRAINT ai_prov_op_state_valid CHECK (
    submission_state IN (
      'reserved',
      'submitted',
      'succeeded',
      'failed_definitive',
      'outcome_uncertain',
      'cancelled_before_submit'
    )
  ),
  CONSTRAINT ai_prov_op_certainty_valid CHECK (outcome_certainty IN ('certain', 'uncertain')),
  CONSTRAINT ai_prov_op_provider_len CHECK (pg_catalog.char_length(pg_catalog.btrim(provider)) BETWEEN 2 AND 80),
  CONSTRAINT ai_prov_op_model_len CHECK (pg_catalog.char_length(pg_catalog.btrim(model)) BETWEEN 2 AND 80),
  CONSTRAINT ai_prov_op_cost_non_neg CHECK (
    authorized_max_cost_usd >= 0
    AND (estimated_cost_usd IS NULL OR estimated_cost_usd >= 0)
    AND (actual_cost_usd IS NULL OR actual_cost_usd >= 0)
  ),
  CONSTRAINT ai_prov_op_error_len CHECK (
    error_code IS NULL OR pg_catalog.char_length(pg_catalog.btrim(error_code)) BETWEEN 1 AND 80
  ),
  CONSTRAINT ai_prov_op_uncertain_consistency CHECK (
    submission_state <> 'outcome_uncertain' OR outcome_certainty = 'uncertain'
  ),
  CONSTRAINT uq_ai_provider_ops_op_attempt UNIQUE (operation_id, attempt_number)
);

COMMENT ON TABLE public.ai_provider_operations IS
  'Durable per-operation intent and submission tracker preventing unsafe duplicate billable AI execution.';

-- Prevent duplicate non-cancelled operations of the same type for one generation request.
CREATE UNIQUE INDEX uq_ai_provider_ops_one_active_per_request_type
  ON public.ai_provider_operations (generation_request_id, operation_type)
  WHERE submission_state IN ('reserved', 'submitted', 'succeeded', 'outcome_uncertain');

CREATE INDEX idx_ai_provider_ops_request
  ON public.ai_provider_operations (generation_request_id, created_at ASC);

CREATE INDEX idx_ai_provider_ops_uncertain
  ON public.ai_provider_operations (submission_state, updated_at)
  WHERE submission_state IN ('reserved', 'submitted', 'outcome_uncertain');

CREATE TRIGGER trg_ai_provider_ops_set_updated_at
  BEFORE UPDATE ON public.ai_provider_operations
  FOR EACH ROW
  EXECUTE FUNCTION public.set_updated_at();

-- ---------------------------------------------------------------------------
-- 5. Row Level Security & Least-Privilege Grants
-- ---------------------------------------------------------------------------
ALTER TABLE public.design_generation_workflows ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.ai_spending_ceilings ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.ai_provider_operations ENABLE ROW LEVEL SECURITY;

REVOKE ALL ON TABLE public.design_generation_workflows FROM PUBLIC, anon, authenticated;
REVOKE ALL ON TABLE public.ai_spending_ceilings FROM PUBLIC, anon, authenticated;
REVOKE ALL ON TABLE public.ai_provider_operations FROM PUBLIC, anon, authenticated;

GRANT SELECT ON TABLE public.design_generation_workflows TO authenticated;
GRANT SELECT ON TABLE public.ai_provider_operations TO authenticated;

CREATE POLICY design_gen_wf_select_own
  ON public.design_generation_workflows
  FOR SELECT
  TO authenticated
  USING ((SELECT auth.uid()) = user_id);

CREATE POLICY ai_provider_ops_select_own
  ON public.ai_provider_operations
  FOR SELECT
  TO authenticated
  USING ((SELECT auth.uid()) = user_id);

-- ---------------------------------------------------------------------------
-- 6. Service-Role Atomic Orchestration RPCs
-- ---------------------------------------------------------------------------

-- 6a. Atomic generation request + background job + workflow creation (single DB transaction)
CREATE OR REPLACE FUNCTION public.create_generation_submission_atomic(
  p_user_id UUID,
  p_project_id UUID,
  p_room_id UUID,
  p_room_image_version_id UUID,
  p_interior_style_id UUID,
  p_provider TEXT,
  p_model TEXT,
  p_preference_snapshot JSONB,
  p_design_plan_snapshot JSONB,
  p_prompt_template_version TEXT,
  p_style_definition_version TEXT,
  p_prompt_package_schema_version TEXT,
  p_generation_policy_version TEXT,
  p_prompt_fingerprint TEXT,
  p_idempotency_key TEXT,
  p_request_fingerprint TEXT,
  p_consent_policy_version TEXT,
  p_max_pending_per_user INTEGER,
  p_enforce_spending_ceiling BOOLEAN DEFAULT true,
  p_estimated_total_cost_usd NUMERIC DEFAULT 0.06,
  p_is_simulated BOOLEAN DEFAULT false
)
RETURNS JSONB
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = ''
AS $$
DECLARE
  v_project_status TEXT;
  v_riv_deleted_at TIMESTAMPTZ;
  v_existing_req public.design_generation_requests%ROWTYPE;
  v_existing_job public.background_jobs%ROWTYPE;
  v_existing_wf public.design_generation_workflows%ROWTYPE;
  v_active_count INTEGER;
  v_ceiling public.ai_spending_ceilings%ROWTYPE;
  v_created_job public.background_jobs%ROWTYPE;
  v_created_req public.design_generation_requests%ROWTYPE;
  v_created_wf public.design_generation_workflows%ROWTYPE;
  v_generation_id UUID := gen_random_uuid();
  v_job_payload JSONB;
BEGIN
  IF p_user_id IS NULL OR p_project_id IS NULL OR p_room_id IS NULL
     OR p_room_image_version_id IS NULL OR p_idempotency_key IS NULL
     OR pg_catalog.char_length(pg_catalog.btrim(p_idempotency_key)) < 4
  THEN
    RETURN jsonb_build_object('outcome', 'invalid_argument');
  END IF;

  -- Serialize concurrent submissions on (user_id, idempotency_key) and (user_id, generate_room_design).
  PERFORM pg_catalog.pg_advisory_xact_lock(
    pg_catalog.hashtext('design_gen_idem'),
    pg_catalog.hashtext(p_user_id::text || ':' || p_idempotency_key)
  );
  PERFORM pg_catalog.pg_advisory_xact_lock(
    pg_catalog.hashtext('ruumivo_job_submit'),
    pg_catalog.hashtext(p_user_id::text || ':generate_room_design')
  );

  SELECT *
    INTO v_existing_req
  FROM public.design_generation_requests
  WHERE user_id = p_user_id
    AND idempotency_key = p_idempotency_key
  LIMIT 1;

  IF FOUND THEN
    IF v_existing_req.request_fingerprint = p_request_fingerprint THEN
      SELECT * INTO v_existing_job FROM public.background_jobs WHERE id = v_existing_req.background_job_id;
      SELECT * INTO v_existing_wf FROM public.design_generation_workflows WHERE generation_request_id = v_existing_req.id;
      RETURN jsonb_build_object(
        'outcome', 'idempotent_hit',
        'request', pg_catalog.to_jsonb(v_existing_req),
        'job', public._serialize_background_job_row(v_existing_job),
        'workflow', pg_catalog.to_jsonb(v_existing_wf)
      );
    ELSE
      RETURN jsonb_build_object('outcome', 'idempotency_conflict');
    END IF;
  END IF;

  SELECT p.status
    INTO v_project_status
  FROM public.projects AS p
  WHERE p.id = p_project_id
    AND p.user_id = p_user_id
  FOR SHARE;

  IF NOT FOUND THEN
    RETURN jsonb_build_object('outcome', 'not_found');
  END IF;

  IF v_project_status = 'archived' THEN
    RETURN jsonb_build_object('outcome', 'project_archived');
  END IF;

  SELECT riv.deleted_at
    INTO v_riv_deleted_at
  FROM public.room_image_versions AS riv
  WHERE riv.id = p_room_image_version_id
    AND riv.room_id = p_room_id
    AND riv.project_id = p_project_id
    AND riv.user_id = p_user_id;

  IF NOT FOUND THEN
    RETURN jsonb_build_object('outcome', 'not_found');
  END IF;

  IF v_riv_deleted_at IS NOT NULL THEN
    RETURN jsonb_build_object('outcome', 'version_deleted');
  END IF;

  SELECT COUNT(*)
    INTO v_active_count
  FROM public.background_jobs
  WHERE user_id = p_user_id
    AND job_type = 'generate_room_design'
    AND status IN ('queued', 'running', 'retrying');

  IF v_active_count >= GREATEST(COALESCE(p_max_pending_per_user, 1), 1) THEN
    RETURN jsonb_build_object('outcome', 'limit_exceeded');
  END IF;

  -- Fail-closed spending ceiling precheck (mandatory for non-simulated runs).
  IF p_enforce_spending_ceiling THEN
    SELECT *
      INTO v_ceiling
    FROM public.ai_spending_ceilings
    WHERE scope_key = 'user:' || p_user_id::text
    FOR SHARE;

    IF NOT FOUND THEN
      SELECT *
        INTO v_ceiling
      FROM public.ai_spending_ceilings
      WHERE scope_key = 'global'
      FOR SHARE;
    END IF;

    IF NOT FOUND
       OR v_ceiling.emergency_disabled
       OR (v_ceiling.expires_at IS NOT NULL AND v_ceiling.expires_at <= pg_catalog.now())
       OR v_ceiling.used_operations >= v_ceiling.max_operations
       OR (v_ceiling.reserved_cost_usd + v_ceiling.spent_cost_usd + GREATEST(COALESCE(p_estimated_total_cost_usd, 0), 0)) > v_ceiling.max_total_cost_usd
    THEN
      RETURN jsonb_build_object('outcome', 'budget_exceeded');
    END IF;

    IF v_active_count >= v_ceiling.max_concurrent_jobs THEN
      RETURN jsonb_build_object('outcome', 'limit_exceeded');
    END IF;
  END IF;

  -- Minimal queue payload: strictly identifiers, never photos, tokens, prompts, or URLs.
  v_job_payload := jsonb_build_object(
    'generation_id', v_generation_id::text,
    'room_image_version_id', p_room_image_version_id::text
  );

  INSERT INTO public.background_jobs (
    user_id,
    project_id,
    room_id,
    job_type,
    status,
    progress,
    attempt_count,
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
    'generate_room_design',
    'queued',
    NULL,
    0,
    0,
    p_idempotency_key,
    p_request_fingerprint,
    v_job_payload,
    'pending_enqueue'
  )
  RETURNING * INTO v_created_job;

  INSERT INTO public.design_generation_requests (
    id,
    user_id,
    project_id,
    room_id,
    room_image_version_id,
    room_analysis_id,
    background_job_id,
    interior_style_id,
    provider,
    model,
    preference_snapshot,
    design_plan_snapshot,
    prompt_template_version,
    style_definition_version,
    prompt_package_schema_version,
    generation_policy_version,
    prompt_fingerprint,
    requested_output_count,
    idempotency_key,
    request_fingerprint,
    request_status,
    is_simulated
  )
  VALUES (
    v_generation_id,
    p_user_id,
    p_project_id,
    p_room_id,
    p_room_image_version_id,
    NULL,
    v_created_job.id,
    p_interior_style_id,
    p_provider,
    p_model,
    p_preference_snapshot,
    p_design_plan_snapshot,
    p_prompt_template_version,
    p_style_definition_version,
    p_prompt_package_schema_version,
    p_generation_policy_version,
    p_prompt_fingerprint,
    1,
    p_idempotency_key,
    p_request_fingerprint,
    'created',
    p_is_simulated
  )
  RETURNING * INTO v_created_req;

  INSERT INTO public.design_generation_workflows (
    generation_request_id,
    background_job_id,
    user_id,
    current_stage,
    progress_type,
    design_availability,
    consent_policy_version
  )
  VALUES (
    v_created_req.id,
    v_created_job.id,
    p_user_id,
    'awaiting_worker',
    'application_stage_estimate',
    'pending',
    p_consent_policy_version
  )
  RETURNING * INTO v_created_wf;

  RETURN jsonb_build_object(
    'outcome', 'created',
    'request', pg_catalog.to_jsonb(v_created_req),
    'job', public._serialize_background_job_row(v_created_job),
    'workflow', pg_catalog.to_jsonb(v_created_wf)
  );
END;
$$;

-- 6b. Lease-fenced workflow stage transition & monotonic progress update
CREATE OR REPLACE FUNCTION public.advance_generation_workflow_stage(
  p_job_id UUID,
  p_lease_token UUID,
  p_generation_id UUID,
  p_stage TEXT,
  p_progress INTEGER DEFAULT NULL,
  p_extend_lease_seconds INTEGER DEFAULT 360,
  p_compatible_analysis_id UUID DEFAULT NULL
)
RETURNS JSONB
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = ''
AS $$
DECLARE
  v_job public.background_jobs%ROWTYPE;
  v_wf public.design_generation_workflows%ROWTYPE;
  v_now TIMESTAMPTZ := pg_catalog.now();
  v_next_progress INTEGER;
  v_history JSONB;
BEGIN
  SELECT *
    INTO v_job
  FROM public.background_jobs
  WHERE id = p_job_id
    AND status = 'running'
    AND lease_token = p_lease_token
    AND lease_expires_at > v_now
  FOR UPDATE;

  IF NOT FOUND THEN
    RETURN jsonb_build_object('outcome', 'stale_lease', 'cancel_requested', false);
  END IF;

  SELECT *
    INTO v_wf
  FROM public.design_generation_workflows
  WHERE generation_request_id = p_generation_id
    AND background_job_id = p_job_id
  FOR UPDATE;

  IF NOT FOUND THEN
    RETURN jsonb_build_object('outcome', 'not_found', 'cancel_requested', v_job.cancel_requested);
  END IF;

  v_next_progress := v_job.progress;
  IF p_progress IS NOT NULL THEN
    IF v_next_progress IS NULL OR p_progress > v_next_progress THEN
      v_next_progress := LEAST(GREATEST(p_progress, 0), 99);
    END IF;
  END IF;

  UPDATE public.background_jobs
  SET progress = v_next_progress,
      lease_expires_at = v_now + pg_catalog.make_interval(secs => GREATEST(COALESCE(p_extend_lease_seconds, 360), 30))
  WHERE id = p_job_id;

  v_history := v_wf.stage_history;
  IF pg_catalog.jsonb_array_length(v_history) < 32 THEN
    v_history := v_history || jsonb_build_array(
      jsonb_build_object('stage', p_stage, 'started_at', v_now)
    );
  END IF;

  UPDATE public.design_generation_workflows
  SET current_stage = p_stage,
      stage_started_at = v_now,
      stage_history = v_history,
      compatible_room_analysis_id = COALESCE(p_compatible_analysis_id, compatible_room_analysis_id)
  WHERE generation_request_id = p_generation_id
  RETURNING * INTO v_wf;

  RETURN jsonb_build_object(
    'outcome', 'updated',
    'cancel_requested', v_job.cancel_requested,
    'workflow', pg_catalog.to_jsonb(v_wf)
  );
END;
$$;

-- 6c. Lease-fenced final workflow outcome sync
CREATE OR REPLACE FUNCTION public.finalize_generation_workflow(
  p_job_id UUID,
  p_lease_token UUID,
  p_generation_id UUID,
  p_current_stage TEXT,
  p_design_availability TEXT,
  p_available_design_ids UUID[] DEFAULT ARRAY[]::UUID[],
  p_outcome_uncertain BOOLEAN DEFAULT false,
  p_normalized_error_code TEXT DEFAULT NULL,
  p_user_safe_error_message TEXT DEFAULT NULL
)
RETURNS JSONB
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = ''
AS $$
DECLARE
  v_job public.background_jobs%ROWTYPE;
  v_wf public.design_generation_workflows%ROWTYPE;
  v_now TIMESTAMPTZ := pg_catalog.now();
BEGIN
  SELECT *
    INTO v_job
  FROM public.background_jobs
  WHERE id = p_job_id
    AND lease_token = p_lease_token
    AND status = 'running'
    AND lease_expires_at > v_now
  FOR UPDATE;

  IF NOT FOUND THEN
    RETURN jsonb_build_object('outcome', 'stale_lease');
  END IF;

  UPDATE public.design_generation_workflows
  SET current_stage = p_current_stage,
      stage_completed_at = v_now,
      design_availability = p_design_availability,
      available_design_ids = COALESCE(p_available_design_ids, ARRAY[]::UUID[]),
      outcome_uncertain = p_outcome_uncertain,
      normalized_error_code = p_normalized_error_code,
      user_safe_error_message = p_user_safe_error_message
  WHERE generation_request_id = p_generation_id
    AND background_job_id = p_job_id
  RETURNING * INTO v_wf;

  IF NOT FOUND THEN
    RETURN jsonb_build_object('outcome', 'not_found');
  END IF;

  RETURN jsonb_build_object('outcome', 'finalized', 'workflow', pg_catalog.to_jsonb(v_wf));
END;
$$;

-- 6d. Atomic spending reservation & duplicate-billing protection before external AI call
CREATE OR REPLACE FUNCTION public.reserve_ai_provider_operation(
  p_user_id UUID,
  p_generation_request_id UUID,
  p_operation_id UUID,
  p_attempt_number INTEGER,
  p_operation_type TEXT,
  p_provider TEXT,
  p_model TEXT,
  p_authorized_max_cost_usd NUMERIC,
  p_enforce_ceiling BOOLEAN DEFAULT true,
  p_is_simulated BOOLEAN DEFAULT false
)
RETURNS JSONB
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = ''
AS $$
DECLARE
  v_existing public.ai_provider_operations%ROWTYPE;
  v_ceiling public.ai_spending_ceilings%ROWTYPE;
  v_scope_key TEXT;
  v_op public.ai_provider_operations%ROWTYPE;
BEGIN
  PERFORM pg_catalog.pg_advisory_xact_lock(
    pg_catalog.hashtext('ai_prov_op_reserve'),
    pg_catalog.hashtext(p_generation_request_id::text || ':' || p_operation_type)
  );

  SELECT *
    INTO v_existing
  FROM public.ai_provider_operations
  WHERE generation_request_id = p_generation_request_id
    AND operation_type = p_operation_type
    AND submission_state IN ('reserved', 'submitted', 'succeeded', 'outcome_uncertain')
  LIMIT 1;

  IF FOUND THEN
    RETURN jsonb_build_object(
      'outcome', 'duplicate_blocked',
      'operation', pg_catalog.to_jsonb(v_existing)
    );
  END IF;

  IF p_enforce_ceiling THEN
    v_scope_key := 'user:' || p_user_id::text;
    SELECT *
      INTO v_ceiling
    FROM public.ai_spending_ceilings
    WHERE scope_key = v_scope_key
    FOR UPDATE;

    IF NOT FOUND THEN
      v_scope_key := 'global';
      SELECT *
        INTO v_ceiling
      FROM public.ai_spending_ceilings
      WHERE scope_key = v_scope_key
      FOR UPDATE;
    END IF;

    IF NOT FOUND
       OR v_ceiling.emergency_disabled
       OR (v_ceiling.expires_at IS NOT NULL AND v_ceiling.expires_at <= pg_catalog.now())
       OR v_ceiling.used_operations >= v_ceiling.max_operations
       OR (v_ceiling.reserved_cost_usd + v_ceiling.spent_cost_usd + p_authorized_max_cost_usd) > v_ceiling.max_total_cost_usd
    THEN
      RETURN jsonb_build_object('outcome', 'budget_exceeded', 'operation', NULL);
    END IF;

    UPDATE public.ai_spending_ceilings
    SET used_operations = used_operations + 1,
        reserved_cost_usd = reserved_cost_usd + p_authorized_max_cost_usd
    WHERE scope_key = v_scope_key;
  END IF;

  INSERT INTO public.ai_provider_operations (
    operation_id,
    attempt_number,
    generation_request_id,
    user_id,
    operation_type,
    provider,
    model,
    submission_state,
    authorized_max_cost_usd,
    outcome_certainty,
    is_simulated
  )
  VALUES (
    p_operation_id,
    p_attempt_number,
    p_generation_request_id,
    p_user_id,
    p_operation_type,
    p_provider,
    p_model,
    'reserved',
    p_authorized_max_cost_usd,
    'certain',
    p_is_simulated
  )
  RETURNING * INTO v_op;

  RETURN jsonb_build_object('outcome', 'reserved', 'operation', pg_catalog.to_jsonb(v_op));
END;
$$;

CREATE OR REPLACE FUNCTION public.mark_ai_provider_operation_submitted(
  p_operation_id UUID,
  p_attempt_number INTEGER
)
RETURNS JSONB
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = ''
AS $$
DECLARE
  v_op public.ai_provider_operations%ROWTYPE;
BEGIN
  UPDATE public.ai_provider_operations
  SET submission_state = 'submitted',
      submitted_at = COALESCE(submitted_at, pg_catalog.now())
  WHERE operation_id = p_operation_id
    AND attempt_number = p_attempt_number
    AND submission_state = 'reserved'
  RETURNING * INTO v_op;

  IF NOT FOUND THEN
    RETURN jsonb_build_object('outcome', 'not_found', 'operation', NULL);
  END IF;

  RETURN jsonb_build_object('outcome', 'submitted', 'operation', pg_catalog.to_jsonb(v_op));
END;
$$;

CREATE OR REPLACE FUNCTION public.finalize_ai_provider_operation(
  p_operation_id UUID,
  p_attempt_number INTEGER,
  p_submission_state TEXT,
  p_provider_request_id TEXT DEFAULT NULL,
  p_estimated_cost_usd NUMERIC DEFAULT NULL,
  p_actual_cost_usd NUMERIC DEFAULT NULL,
  p_error_code TEXT DEFAULT NULL,
  p_release_ceiling_on_cancel_or_fail BOOLEAN DEFAULT false
)
RETURNS JSONB
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = ''
AS $$
DECLARE
  v_op public.ai_provider_operations%ROWTYPE;
  v_certainty TEXT;
  v_scope_key TEXT;
  v_final_cost NUMERIC(12, 6);
BEGIN
  IF p_submission_state NOT IN ('succeeded', 'failed_definitive', 'outcome_uncertain', 'cancelled_before_submit') THEN
    RETURN jsonb_build_object('outcome', 'invalid_state');
  END IF;

  SELECT *
    INTO v_op
  FROM public.ai_provider_operations
  WHERE operation_id = p_operation_id
    AND attempt_number = p_attempt_number
  FOR UPDATE;

  IF NOT FOUND THEN
    RETURN jsonb_build_object('outcome', 'not_found');
  END IF;

  v_certainty := CASE WHEN p_submission_state = 'outcome_uncertain' THEN 'uncertain' ELSE 'certain' END;

  UPDATE public.ai_provider_operations
  SET submission_state = p_submission_state,
      provider_request_id = COALESCE(p_provider_request_id, provider_request_id),
      estimated_cost_usd = COALESCE(p_estimated_cost_usd, estimated_cost_usd),
      actual_cost_usd = COALESCE(p_actual_cost_usd, actual_cost_usd),
      outcome_certainty = v_certainty,
      error_code = p_error_code,
      completed_at = pg_catalog.now()
  WHERE id = v_op.id
  RETURNING * INTO v_op;

  -- Keep reserved_cost_usd locked when outcome_uncertain so uncertain calls never unlock duplicate budget.
  IF p_submission_state <> 'outcome_uncertain' AND NOT v_op.is_simulated THEN
    v_scope_key := 'user:' || v_op.user_id::text;
    IF NOT EXISTS (SELECT 1 FROM public.ai_spending_ceilings WHERE scope_key = v_scope_key) THEN
      v_scope_key := 'global';
    END IF;

    IF p_submission_state IN ('cancelled_before_submit', 'failed_definitive') AND p_release_ceiling_on_cancel_or_fail THEN
      UPDATE public.ai_spending_ceilings
      SET used_operations = GREATEST(used_operations - 1, 0),
          reserved_cost_usd = GREATEST(reserved_cost_usd - v_op.authorized_max_cost_usd, 0)
      WHERE scope_key = v_scope_key;
    ELSIF p_submission_state = 'succeeded' THEN
      v_final_cost := COALESCE(p_actual_cost_usd, p_estimated_cost_usd, v_op.authorized_max_cost_usd);
      UPDATE public.ai_spending_ceilings
      SET reserved_cost_usd = GREATEST(reserved_cost_usd - v_op.authorized_max_cost_usd, 0),
          spent_cost_usd = spent_cost_usd + GREATEST(v_final_cost, 0)
      WHERE scope_key = v_scope_key;
    END IF;
  END IF;

  RETURN jsonb_build_object('outcome', 'finalized', 'operation', pg_catalog.to_jsonb(v_op));
END;
$$;

-- 6e. Bounded recovery inspection for undispatched / stale generation workflows
CREATE OR REPLACE FUNCTION public.find_undispatched_generation_jobs(
  p_older_than_seconds INTEGER DEFAULT 30,
  p_limit INTEGER DEFAULT 50
)
RETURNS JSONB
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = ''
AS $$
DECLARE
  v_jobs JSONB;
  v_clamped_limit INTEGER := LEAST(GREATEST(COALESCE(p_limit, 50), 1), 200);
  v_cutoff TIMESTAMPTZ := pg_catalog.now() - pg_catalog.make_interval(secs => GREATEST(COALESCE(p_older_than_seconds, 30), 5));
BEGIN
  SELECT COALESCE(pg_catalog.jsonb_agg(pg_catalog.to_jsonb(sub)), '[]'::jsonb)
    INTO v_jobs
  FROM (
    SELECT bj.id AS job_id, bj.user_id, bj.project_id, bj.room_id, bj.enqueue_state, bj.created_at
    FROM public.background_jobs AS bj
    WHERE bj.job_type = 'generate_room_design'
      AND bj.status = 'queued'
      AND bj.attempt_count = 0
      AND bj.enqueue_state IN ('pending_enqueue', 'dispatch_failed')
      AND bj.created_at <= v_cutoff
    ORDER BY bj.created_at ASC
    LIMIT v_clamped_limit
  ) AS sub;

  RETURN jsonb_build_object('jobs', v_jobs);
END;
$$;

-- Restrict ALL service_role RPCs strictly from PUBLIC, anon, and authenticated.
REVOKE ALL ON FUNCTION public.create_generation_submission_atomic(UUID, UUID, UUID, UUID, UUID, TEXT, TEXT, JSONB, JSONB, TEXT, TEXT, TEXT, TEXT, TEXT, TEXT, TEXT, TEXT, INTEGER, BOOLEAN, NUMERIC, BOOLEAN) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.create_generation_submission_atomic(UUID, UUID, UUID, UUID, UUID, TEXT, TEXT, JSONB, JSONB, TEXT, TEXT, TEXT, TEXT, TEXT, TEXT, TEXT, TEXT, INTEGER, BOOLEAN, NUMERIC, BOOLEAN) TO service_role;

REVOKE ALL ON FUNCTION public.advance_generation_workflow_stage(UUID, UUID, UUID, TEXT, INTEGER, INTEGER, UUID) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.advance_generation_workflow_stage(UUID, UUID, UUID, TEXT, INTEGER, INTEGER, UUID) TO service_role;

REVOKE ALL ON FUNCTION public.finalize_generation_workflow(UUID, UUID, UUID, TEXT, TEXT, UUID[], BOOLEAN, TEXT, TEXT) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.finalize_generation_workflow(UUID, UUID, UUID, TEXT, TEXT, UUID[], BOOLEAN, TEXT, TEXT) TO service_role;

REVOKE ALL ON FUNCTION public.reserve_ai_provider_operation(UUID, UUID, UUID, INTEGER, TEXT, TEXT, TEXT, NUMERIC, BOOLEAN, BOOLEAN) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.reserve_ai_provider_operation(UUID, UUID, UUID, INTEGER, TEXT, TEXT, TEXT, NUMERIC, BOOLEAN, BOOLEAN) TO service_role;

REVOKE ALL ON FUNCTION public.mark_ai_provider_operation_submitted(UUID, INTEGER) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.mark_ai_provider_operation_submitted(UUID, INTEGER) TO service_role;

REVOKE ALL ON FUNCTION public.finalize_ai_provider_operation(UUID, INTEGER, TEXT, TEXT, NUMERIC, NUMERIC, TEXT, BOOLEAN) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.finalize_ai_provider_operation(UUID, INTEGER, TEXT, TEXT, NUMERIC, NUMERIC, TEXT, BOOLEAN) TO service_role;

REVOKE ALL ON FUNCTION public.find_undispatched_generation_jobs(INTEGER, INTEGER) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.find_undispatched_generation_jobs(INTEGER, INTEGER) TO service_role;
