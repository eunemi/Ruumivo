-- Ruumivo Multiple AI Design Variations Engine Migration (PART 12.11)
-- Scope:
--   1. Widen `design_generation_requests.requested_output_count` CHECK (1..4) and
--      `generated_designs.output_index` CHECK (0..3) while keeping single-call
--      provider limits strictly governed in application settings & capability registry.
--   2. Add `variation_mode` to `public.design_generation_requests` and `group_status`
--      to `public.design_generation_workflows` without duplicating `background_jobs`.
--   3. Create `public.design_generation_variations` tracking independent variation
--      records, deterministic directives/styles, progress, geometry status, design link,
--      and sanitized error summaries with unique index & unique design constraints.
--   4. Extend `public.ai_provider_operations` with `variation_id` and `variation_index`,
--      replacing the active uniqueness index so shared `room_analysis` stays singleton
--      (`variation_index = 0`) while `image_generation` guards each variation independently.
--   5. Provide atomic `service_role`-only SECURITY DEFINER RPCs with locked search_path.
--   6. Enforce strict RLS (SELECT-only own rows for authenticated; zero anon/write access).

-- ---------------------------------------------------------------------------
-- 1. Widen group output bounds & add variation_mode / group_status
-- ---------------------------------------------------------------------------
ALTER TABLE public.design_generation_requests
  DROP CONSTRAINT IF EXISTS gen_req_output_count;

ALTER TABLE public.design_generation_requests
  ADD CONSTRAINT gen_req_output_count CHECK (requested_output_count BETWEEN 1 AND 4);

ALTER TABLE public.design_generation_requests
  ADD COLUMN IF NOT EXISTS variation_mode TEXT NOT NULL DEFAULT 'single';

ALTER TABLE public.design_generation_requests
  DROP CONSTRAINT IF EXISTS gen_req_variation_mode_valid;

ALTER TABLE public.design_generation_requests
  ADD CONSTRAINT gen_req_variation_mode_valid CHECK (
    variation_mode IN ('single', 'same_style', 'different_styles')
  );

ALTER TABLE public.generated_designs
  DROP CONSTRAINT IF EXISTS gen_design_output_index_valid;

ALTER TABLE public.generated_designs
  ADD CONSTRAINT gen_design_output_index_valid CHECK (output_index BETWEEN 0 AND 3);

ALTER TABLE public.design_generation_workflows
  ADD COLUMN IF NOT EXISTS group_status TEXT NOT NULL DEFAULT 'queued';

ALTER TABLE public.design_generation_workflows
  DROP CONSTRAINT IF EXISTS gen_wf_group_status_valid;

ALTER TABLE public.design_generation_workflows
  ADD CONSTRAINT gen_wf_group_status_valid CHECK (
    group_status IN (
      'queued',
      'running',
      'completed',
      'partially_completed',
      'failed',
      'cancelled',
      'reconciliation_required'
    )
  );

-- ---------------------------------------------------------------------------
-- 2. Table: public.design_generation_variations
-- ---------------------------------------------------------------------------
CREATE TABLE public.design_generation_variations (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  generation_request_id UUID NOT NULL REFERENCES public.design_generation_requests(id) ON DELETE CASCADE,
  user_id UUID NOT NULL REFERENCES auth.users(id) ON DELETE CASCADE,
  project_id UUID NOT NULL REFERENCES public.projects(id) ON DELETE CASCADE,
  room_id UUID NOT NULL REFERENCES public.rooms(id) ON DELETE CASCADE,
  room_image_version_id UUID NOT NULL REFERENCES public.room_image_versions(id) ON DELETE RESTRICT,
  variation_index INTEGER NOT NULL,
  variation_directive_key TEXT NULL,
  interior_style_id UUID NULL REFERENCES public.interior_styles(id) ON DELETE SET NULL,
  preference_snapshot JSONB NOT NULL,
  design_plan_snapshot JSONB NOT NULL DEFAULT '{}'::jsonb,
  prompt_template_version TEXT NOT NULL,
  prompt_fingerprint TEXT NULL,
  provider_operation_id UUID NULL,
  execution_status TEXT NOT NULL DEFAULT 'queued',
  current_stage TEXT NOT NULL DEFAULT 'awaiting_worker',
  progress INTEGER NULL,
  geometry_validation_status TEXT NOT NULL DEFAULT 'not_evaluated',
  design_availability TEXT NOT NULL DEFAULT 'pending',
  design_id UUID NULL REFERENCES public.generated_designs(id) ON DELETE SET NULL,
  outcome_uncertain BOOLEAN NOT NULL DEFAULT false,
  error_code TEXT NULL,
  user_safe_error_message TEXT NULL,
  started_at TIMESTAMPTZ NULL,
  completed_at TIMESTAMPTZ NULL,
  created_at TIMESTAMPTZ NOT NULL DEFAULT pg_catalog.now(),
  updated_at TIMESTAMPTZ NOT NULL DEFAULT pg_catalog.now(),

  CONSTRAINT gen_var_index_valid CHECK (variation_index BETWEEN 0 AND 3),
  CONSTRAINT gen_var_directive_len CHECK (
    variation_directive_key IS NULL
    OR pg_catalog.char_length(pg_catalog.btrim(variation_directive_key)) BETWEEN 2 AND 80
  ),
  CONSTRAINT gen_var_prompt_ver_len CHECK (
    pg_catalog.char_length(pg_catalog.btrim(prompt_template_version)) BETWEEN 2 AND 64
  ),
  CONSTRAINT gen_var_exec_status_valid CHECK (
    execution_status IN ('queued', 'running', 'succeeded', 'failed', 'cancelled')
  ),
  CONSTRAINT gen_var_stage_valid CHECK (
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
  CONSTRAINT gen_var_progress_valid CHECK (
    progress IS NULL OR progress BETWEEN 0 AND 100
  ),
  CONSTRAINT gen_var_geometry_status_valid CHECK (
    geometry_validation_status IN ('not_evaluated', 'accepted', 'review_required', 'rejected')
  ),
  CONSTRAINT gen_var_availability_valid CHECK (
    design_availability IN ('none', 'pending', 'available', 'review_required', 'rejected', 'unavailable')
  ),
  CONSTRAINT gen_var_available_design_required CHECK (
    design_availability <> 'available' OR design_id IS NOT NULL
  ),
  CONSTRAINT gen_var_error_code_len CHECK (
    error_code IS NULL
    OR pg_catalog.char_length(pg_catalog.btrim(error_code)) BETWEEN 1 AND 80
  ),
  CONSTRAINT gen_var_error_msg_len CHECK (
    user_safe_error_message IS NULL
    OR pg_catalog.char_length(pg_catalog.btrim(user_safe_error_message)) BETWEEN 1 AND 400
  ),
  CONSTRAINT gen_var_pref_snapshot_safe CHECK (
    pg_catalog.jsonb_typeof(preference_snapshot) = 'object'
    AND pg_catalog.pg_column_size(preference_snapshot) <= 32768
    AND NOT public.jsonb_has_disallowed_persistence_content(preference_snapshot)
  ),
  CONSTRAINT gen_var_plan_snapshot_safe CHECK (
    pg_catalog.jsonb_typeof(design_plan_snapshot) = 'object'
    AND pg_catalog.pg_column_size(design_plan_snapshot) <= 65536
    AND NOT public.jsonb_has_disallowed_persistence_content(design_plan_snapshot)
  ),
  CONSTRAINT uq_design_gen_variations_req_index UNIQUE (generation_request_id, variation_index),
  CONSTRAINT uq_design_gen_variations_design UNIQUE (design_id)
);

COMMENT ON TABLE public.design_generation_variations IS
  'Tracks individual variations within a durable design_generation_requests group with unique index and design links.';

CREATE INDEX idx_design_gen_variations_user_req
  ON public.design_generation_variations (user_id, generation_request_id, variation_index ASC);

CREATE INDEX idx_design_gen_variations_status
  ON public.design_generation_variations (generation_request_id, execution_status);

CREATE TRIGGER trg_design_gen_variations_set_updated_at
  BEFORE UPDATE ON public.design_generation_variations
  FOR EACH ROW
  EXECUTE FUNCTION public.set_updated_at();

-- ---------------------------------------------------------------------------
-- 3. Extend public.ai_provider_operations for per-variation billing guards
-- ---------------------------------------------------------------------------
ALTER TABLE public.ai_provider_operations
  ADD COLUMN IF NOT EXISTS variation_id UUID NULL REFERENCES public.design_generation_variations(id) ON DELETE SET NULL;

ALTER TABLE public.ai_provider_operations
  ADD COLUMN IF NOT EXISTS variation_index INTEGER NOT NULL DEFAULT 0;

ALTER TABLE public.ai_provider_operations
  DROP CONSTRAINT IF EXISTS ai_prov_op_var_index_valid;

ALTER TABLE public.ai_provider_operations
  ADD CONSTRAINT ai_prov_op_var_index_valid CHECK (variation_index BETWEEN 0 AND 3);

DROP INDEX IF EXISTS public.uq_ai_provider_ops_one_active_per_request_type;

-- Shared room_analysis pins variation_index=0 (singleton per group), while image_generation
-- and geometry_evaluation guard each variation_index (0..3) independently.
CREATE UNIQUE INDEX uq_ai_provider_ops_one_active_per_request_type_var
  ON public.ai_provider_operations (generation_request_id, operation_type, variation_index)
  WHERE submission_state IN ('reserved', 'submitted', 'succeeded', 'outcome_uncertain');

-- ---------------------------------------------------------------------------
-- 4. Row Level Security & Least-Privilege Grants
-- ---------------------------------------------------------------------------
ALTER TABLE public.design_generation_variations ENABLE ROW LEVEL SECURITY;

REVOKE ALL ON TABLE public.design_generation_variations FROM PUBLIC, anon, authenticated;
GRANT SELECT ON TABLE public.design_generation_variations TO authenticated;

CREATE POLICY design_gen_variations_select_own
  ON public.design_generation_variations
  FOR SELECT
  TO authenticated
  USING ((SELECT auth.uid()) = user_id);

-- ---------------------------------------------------------------------------
-- 5. Service-Role Atomic Variation Orchestration RPCs
-- ---------------------------------------------------------------------------

-- 5a. Atomic group + background job + workflow + variation rows creation
CREATE OR REPLACE FUNCTION public.create_variation_generation_submission_atomic(
  p_user_id UUID,
  p_project_id UUID,
  p_room_id UUID,
  p_room_image_version_id UUID,
  p_interior_style_id UUID,
  p_variation_mode TEXT,
  p_requested_output_count INTEGER,
  p_variations JSONB,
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
  p_planned_billable_ops INTEGER DEFAULT 2,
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
  v_existing_vars JSONB;
  v_active_count INTEGER;
  v_ceiling public.ai_spending_ceilings%ROWTYPE;
  v_created_job public.background_jobs%ROWTYPE;
  v_created_req public.design_generation_requests%ROWTYPE;
  v_created_wf public.design_generation_workflows%ROWTYPE;
  v_created_vars JSONB := '[]'::jsonb;
  v_generation_id UUID := gen_random_uuid();
  v_job_payload JSONB;
  v_item JSONB;
  v_var_row public.design_generation_variations%ROWTYPE;
  v_var_count INTEGER;
BEGIN
  IF p_user_id IS NULL OR p_project_id IS NULL OR p_room_id IS NULL
     OR p_room_image_version_id IS NULL OR p_idempotency_key IS NULL
     OR pg_catalog.char_length(pg_catalog.btrim(p_idempotency_key)) < 4
     OR p_variation_mode NOT IN ('single', 'same_style', 'different_styles')
     OR p_requested_output_count NOT BETWEEN 1 AND 4
     OR pg_catalog.jsonb_typeof(p_variations) <> 'array'
  THEN
    RETURN jsonb_build_object('outcome', 'invalid_argument');
  END IF;

  v_var_count := pg_catalog.jsonb_array_length(p_variations);
  IF v_var_count <> p_requested_output_count THEN
    RETURN jsonb_build_object('outcome', 'invalid_argument');
  END IF;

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
      SELECT COALESCE(pg_catalog.jsonb_agg(pg_catalog.to_jsonb(v) ORDER BY v.variation_index ASC), '[]'::jsonb)
        INTO v_existing_vars
      FROM public.design_generation_variations AS v
      WHERE v.generation_request_id = v_existing_req.id;
      RETURN jsonb_build_object(
        'outcome', 'idempotent_hit',
        'request', pg_catalog.to_jsonb(v_existing_req),
        'job', public._serialize_background_job_row(v_existing_job),
        'workflow', pg_catalog.to_jsonb(v_existing_wf),
        'variations', v_existing_vars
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
       OR (v_ceiling.used_operations + GREATEST(COALESCE(p_planned_billable_ops, 1), 1)) > v_ceiling.max_operations
       OR (v_ceiling.reserved_cost_usd + v_ceiling.spent_cost_usd + GREATEST(COALESCE(p_estimated_total_cost_usd, 0), 0)) > v_ceiling.max_total_cost_usd
    THEN
      RETURN jsonb_build_object('outcome', 'budget_exceeded');
    END IF;

    IF v_active_count >= v_ceiling.max_concurrent_jobs THEN
      RETURN jsonb_build_object('outcome', 'limit_exceeded');
    END IF;
  END IF;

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
    variation_mode,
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
    p_variation_mode,
    p_provider,
    p_model,
    p_preference_snapshot,
    p_design_plan_snapshot,
    p_prompt_template_version,
    p_style_definition_version,
    p_prompt_package_schema_version,
    p_generation_policy_version,
    p_prompt_fingerprint,
    p_requested_output_count,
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
    group_status,
    progress_type,
    design_availability,
    consent_policy_version
  )
  VALUES (
    v_created_req.id,
    v_created_job.id,
    p_user_id,
    'awaiting_worker',
    'queued',
    'application_stage_estimate',
    'pending',
    p_consent_policy_version
  )
  RETURNING * INTO v_created_wf;

  FOR v_item IN SELECT * FROM pg_catalog.jsonb_array_elements(p_variations)
  LOOP
    INSERT INTO public.design_generation_variations (
      generation_request_id,
      user_id,
      project_id,
      room_id,
      room_image_version_id,
      variation_index,
      variation_directive_key,
      interior_style_id,
      preference_snapshot,
      design_plan_snapshot,
      prompt_template_version,
      prompt_fingerprint,
      execution_status,
      current_stage,
      design_availability
    )
    VALUES (
      v_created_req.id,
      p_user_id,
      p_project_id,
      p_room_id,
      p_room_image_version_id,
      (v_item->>'variation_index')::integer,
      NULLIF(v_item->>'variation_directive_key', ''),
      NULLIF(v_item->>'interior_style_id', '')::uuid,
      COALESCE(v_item->'preference_snapshot', '{}'::jsonb),
      COALESCE(v_item->'design_plan_snapshot', '{}'::jsonb),
      COALESCE(NULLIF(v_item->>'prompt_template_version', ''), p_prompt_template_version),
      NULLIF(v_item->>'prompt_fingerprint', ''),
      'queued',
      'awaiting_worker',
      'pending'
    )
    RETURNING * INTO v_var_row;
    v_created_vars := v_created_vars || jsonb_build_array(pg_catalog.to_jsonb(v_var_row));
  END LOOP;

  RETURN jsonb_build_object(
    'outcome', 'created',
    'request', pg_catalog.to_jsonb(v_created_req),
    'job', public._serialize_background_job_row(v_created_job),
    'workflow', pg_catalog.to_jsonb(v_created_wf),
    'variations', v_created_vars
  );
END;
$$;

-- 5b. Lease-fenced individual variation state update
CREATE OR REPLACE FUNCTION public.update_generation_variation_state(
  p_job_id UUID,
  p_lease_token UUID,
  p_variation_id UUID,
  p_execution_status TEXT,
  p_current_stage TEXT,
  p_progress INTEGER DEFAULT NULL,
  p_geometry_validation_status TEXT DEFAULT NULL,
  p_design_availability TEXT DEFAULT NULL,
  p_design_id UUID DEFAULT NULL,
  p_provider_operation_id UUID DEFAULT NULL,
  p_prompt_fingerprint TEXT DEFAULT NULL,
  p_design_plan_snapshot JSONB DEFAULT NULL,
  p_outcome_uncertain BOOLEAN DEFAULT NULL,
  p_error_code TEXT DEFAULT NULL,
  p_user_safe_error_message TEXT DEFAULT NULL
)
RETURNS JSONB
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = ''
AS $$
DECLARE
  v_job public.background_jobs%ROWTYPE;
  v_var public.design_generation_variations%ROWTYPE;
  v_now TIMESTAMPTZ := pg_catalog.now();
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

  UPDATE public.design_generation_variations
  SET execution_status = p_execution_status,
      current_stage = p_current_stage,
      progress = COALESCE(p_progress, progress),
      geometry_validation_status = COALESCE(p_geometry_validation_status, geometry_validation_status),
      design_availability = COALESCE(p_design_availability, design_availability),
      design_id = COALESCE(p_design_id, design_id),
      provider_operation_id = COALESCE(p_provider_operation_id, provider_operation_id),
      prompt_fingerprint = COALESCE(p_prompt_fingerprint, prompt_fingerprint),
      design_plan_snapshot = COALESCE(p_design_plan_snapshot, design_plan_snapshot),
      outcome_uncertain = COALESCE(p_outcome_uncertain, outcome_uncertain),
      error_code = p_error_code,
      user_safe_error_message = p_user_safe_error_message,
      started_at = CASE
        WHEN p_execution_status = 'running' AND started_at IS NULL THEN v_now
        ELSE started_at
      END,
      completed_at = CASE
        WHEN p_execution_status IN ('succeeded', 'failed', 'cancelled') THEN COALESCE(completed_at, v_now)
        ELSE completed_at
      END
  WHERE id = p_variation_id
  RETURNING * INTO v_var;

  IF NOT FOUND THEN
    RETURN jsonb_build_object('outcome', 'not_found', 'cancel_requested', v_job.cancel_requested);
  END IF;

  RETURN jsonb_build_object(
    'outcome', 'updated',
    'cancel_requested', v_job.cancel_requested,
    'variation', pg_catalog.to_jsonb(v_var)
  );
END;
$$;

-- 5c. Per-variation durable spending reservation & duplicate-billing guard
CREATE OR REPLACE FUNCTION public.reserve_ai_variation_provider_operation(
  p_user_id UUID,
  p_generation_request_id UUID,
  p_variation_id UUID,
  p_variation_index INTEGER,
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
  v_effective_index INTEGER := CASE WHEN p_operation_type = 'room_analysis' THEN 0 ELSE COALESCE(p_variation_index, 0) END;
BEGIN
  PERFORM pg_catalog.pg_advisory_xact_lock(
    pg_catalog.hashtext('ai_prov_op_reserve'),
    pg_catalog.hashtext(p_generation_request_id::text || ':' || p_operation_type || ':' || v_effective_index::text)
  );

  SELECT *
    INTO v_existing
  FROM public.ai_provider_operations
  WHERE generation_request_id = p_generation_request_id
    AND operation_type = p_operation_type
    AND variation_index = v_effective_index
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
    variation_id,
    variation_index,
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
    p_variation_id,
    v_effective_index,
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

-- 5d. Lease-fenced group workflow finalizer including group_status
CREATE OR REPLACE FUNCTION public.finalize_variation_group_workflow(
  p_job_id UUID,
  p_lease_token UUID,
  p_generation_id UUID,
  p_current_stage TEXT,
  p_group_status TEXT,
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
      group_status = p_group_status,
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

-- 5e. Sync queued variations to cancelled when parent background_job is cancelled
CREATE OR REPLACE FUNCTION public.sync_cancelled_generation_variations(
  p_generation_id UUID,
  p_user_id UUID
)
RETURNS JSONB
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = ''
AS $$
DECLARE
  v_job_status TEXT;
  v_now TIMESTAMPTZ := pg_catalog.now();
  v_updated INTEGER := 0;
BEGIN
  SELECT bj.status
    INTO v_job_status
  FROM public.design_generation_requests AS r
  JOIN public.background_jobs AS bj ON bj.id = r.background_job_id
  WHERE r.id = p_generation_id
    AND r.user_id = p_user_id;

  IF NOT FOUND OR v_job_status <> 'cancelled' THEN
    RETURN jsonb_build_object('outcome', 'not_cancelled', 'updated', 0);
  END IF;

  UPDATE public.design_generation_variations
  SET execution_status = 'cancelled',
      design_availability = 'none',
      error_code = 'GENERATION_CANCELLED',
      user_safe_error_message = 'Design generation was cancelled.',
      completed_at = COALESCE(completed_at, v_now)
  WHERE generation_request_id = p_generation_id
    AND user_id = p_user_id
    AND execution_status = 'queued';

  GET DIAGNOSTICS v_updated = ROW_COUNT;

  UPDATE public.design_generation_workflows
  SET group_status = 'cancelled',
      normalized_error_code = COALESCE(normalized_error_code, 'GENERATION_CANCELLED'),
      user_safe_error_message = COALESCE(user_safe_error_message, 'Design generation was cancelled.')
  WHERE generation_request_id = p_generation_id
    AND user_id = p_user_id
    AND group_status IN ('queued', 'running');

  RETURN jsonb_build_object('outcome', 'synced', 'updated', v_updated);
END;
$$;

-- Lock down ALL new service_role RPCs from PUBLIC, anon, and authenticated.
REVOKE ALL ON FUNCTION public.create_variation_generation_submission_atomic(UUID, UUID, UUID, UUID, UUID, TEXT, INTEGER, JSONB, TEXT, TEXT, JSONB, JSONB, TEXT, TEXT, TEXT, TEXT, TEXT, TEXT, TEXT, TEXT, INTEGER, BOOLEAN, NUMERIC, INTEGER, BOOLEAN) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.create_variation_generation_submission_atomic(UUID, UUID, UUID, UUID, UUID, TEXT, INTEGER, JSONB, TEXT, TEXT, JSONB, JSONB, TEXT, TEXT, TEXT, TEXT, TEXT, TEXT, TEXT, TEXT, INTEGER, BOOLEAN, NUMERIC, INTEGER, BOOLEAN) TO service_role;

REVOKE ALL ON FUNCTION public.update_generation_variation_state(UUID, UUID, UUID, TEXT, TEXT, INTEGER, TEXT, TEXT, UUID, UUID, TEXT, JSONB, BOOLEAN, TEXT, TEXT) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.update_generation_variation_state(UUID, UUID, UUID, TEXT, TEXT, INTEGER, TEXT, TEXT, UUID, UUID, TEXT, JSONB, BOOLEAN, TEXT, TEXT) TO service_role;

REVOKE ALL ON FUNCTION public.reserve_ai_variation_provider_operation(UUID, UUID, UUID, INTEGER, UUID, INTEGER, TEXT, TEXT, TEXT, NUMERIC, BOOLEAN, BOOLEAN) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.reserve_ai_variation_provider_operation(UUID, UUID, UUID, INTEGER, UUID, INTEGER, TEXT, TEXT, TEXT, NUMERIC, BOOLEAN, BOOLEAN) TO service_role;

REVOKE ALL ON FUNCTION public.finalize_variation_group_workflow(UUID, UUID, UUID, TEXT, TEXT, TEXT, UUID[], BOOLEAN, TEXT, TEXT) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.finalize_variation_group_workflow(UUID, UUID, UUID, TEXT, TEXT, TEXT, UUID[], BOOLEAN, TEXT, TEXT) TO service_role;

REVOKE ALL ON FUNCTION public.sync_cancelled_generation_variations(UUID, UUID) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.sync_cancelled_generation_variations(UUID, UUID) TO service_role;
