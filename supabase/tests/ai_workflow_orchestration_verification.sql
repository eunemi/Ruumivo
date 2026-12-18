-- Ruumivo Asynchronous AI Generation Workflow & Spending Guard Verification Script
-- Run manually against an authorized local or development Supabase PostgreSQL database
-- after applying all migrations through 20261219000100_ai_workflow_orchestration.sql.
-- Wrapped in BEGIN ... ROLLBACK so test users, ceilings, jobs, and workflows never persist.

BEGIN;

DO $$
DECLARE
  v_user_a UUID := '11111111-1111-4111-8111-111111111111';
  v_user_b UUID := '22222222-2222-4222-8222-222222222222';
  v_project_a UUID := '33333333-3333-4333-8333-333333333333';
  v_room_a UUID := '44444444-4444-4444-8444-444444444444';
  v_img_a1 TEXT := v_user_a::text || '/' || v_project_a::text || '/' || v_room_a::text || '/aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaa1.jpg';
  v_sha TEXT := repeat('a', 64);
  v_fp1 TEXT := repeat('b', 64);
  v_fp2 TEXT := repeat('c', 64);
  v_res JSONB;
  v_ver_id UUID;
  v_gen_id UUID;
  v_job_id UUID;
  v_claim JSONB;
  v_lease UUID;
  v_op_id UUID := '77777777-7777-4777-8777-777777777777';
  v_op_id_2 UUID := '88888888-8888-4888-8888-888888888888';
  v_count INTEGER;
BEGIN
  INSERT INTO auth.users (id, email)
  VALUES
    (v_user_a, 'ruumivo-wf-a@example.com'),
    (v_user_b, 'ruumivo-wf-b@example.com');

  INSERT INTO public.projects (id, user_id, title, status)
  VALUES (v_project_a, v_user_a, 'Workflow Test Project', 'active');

  INSERT INTO public.rooms (id, project_id, name, room_type, currency)
  VALUES (v_room_a, v_project_a, 'Living Room A', 'living_room', 'INR');

  v_res := public.record_room_image_version_and_set_current(
    v_user_a, v_project_a, v_room_a, v_img_a1, NULL,
    'image/jpeg', 1200, 900, 123456, v_sha, false
  );
  v_ver_id := (v_res ->> 'version_id')::uuid;

  -- 1. Without a spending ceiling row, live submission MUST fail closed (`budget_exceeded`).
  v_res := public.create_generation_submission_atomic(
    v_user_a, v_project_a, v_room_a, v_ver_id, NULL,
    'google_imagen', 'imagen-3', '{"style":"modern-indian"}'::jsonb, '{"pending":true}'::jsonb,
    'interior-v1.0.0', '2026-12-17.1', '1.0.0', '1.0.0', v_sha,
    'wf-idem-001', v_fp1, 'dpdp-v1', 2, true, 0.05, false
  );
  ASSERT (v_res ->> 'outcome') = 'budget_exceeded', 'Missing spending ceiling must fail closed.';

  -- 2. Provision bounded test ceiling for User A (`emergency_disabled = false`).
  INSERT INTO public.ai_spending_ceilings (
    scope_key, user_id, max_operations, max_concurrent_jobs, max_total_cost_usd,
    emergency_disabled, approved_by, authorization_reference
  )
  VALUES (
    'user:' || v_user_a::text, v_user_a, 2, 1, 0.10, false, 'sql-verify', 'SQL-TEST-CEILING-001'
  );

  v_res := public.create_generation_submission_atomic(
    v_user_a, v_project_a, v_room_a, v_ver_id, NULL,
    'google_imagen', 'imagen-3', '{"style":"modern-indian"}'::jsonb, '{"pending":true}'::jsonb,
    'interior-v1.0.0', '2026-12-17.1', '1.0.0', '1.0.0', v_sha,
    'wf-idem-001', v_fp1, 'dpdp-v1', 2, true, 0.05, false
  );
  ASSERT (v_res ->> 'outcome') = 'created', 'Authorized generation submission should create atomically.';
  v_gen_id := ((v_res -> 'request') ->> 'id')::uuid;
  v_job_id := ((v_res -> 'job') ->> 'id')::uuid;

  -- Idempotent replay & conflict check
  v_res := public.create_generation_submission_atomic(
    v_user_a, v_project_a, v_room_a, v_ver_id, NULL,
    'google_imagen', 'imagen-3', '{"style":"modern-indian"}'::jsonb, '{"pending":true}'::jsonb,
    'interior-v1.0.0', '2026-12-17.1', '1.0.0', '1.0.0', v_sha,
    'wf-idem-001', v_fp1, 'dpdp-v1', 2, true, 0.05, false
  );
  ASSERT (v_res ->> 'outcome') = 'idempotent_hit', 'Repeated identical key must return idempotent_hit.';

  v_res := public.create_generation_submission_atomic(
    v_user_a, v_project_a, v_room_a, v_ver_id, NULL,
    'google_imagen', 'imagen-3', '{"style":"japandi"}'::jsonb, '{"pending":true}'::jsonb,
    'interior-v1.0.0', '2026-12-17.1', '1.0.0', '1.0.0', v_sha,
    'wf-idem-001', v_fp2, 'dpdp-v1', 2, true, 0.05, false
  );
  ASSERT (v_res ->> 'outcome') = 'idempotency_conflict', 'Changed fingerprint with same key must conflict.';

  -- 3. Claim lease & advance stage monotonically
  v_claim := public.claim_background_job_attempt(v_job_id, 300);
  ASSERT (v_claim ->> 'outcome') = 'claimed', 'Job should be claimed cleanly.';
  v_lease := (v_claim ->> 'lease_token')::uuid;

  v_res := public.advance_generation_workflow_stage(v_job_id, v_lease, v_gen_id, 'validating_source', 10, 300, NULL);
  ASSERT (v_res ->> 'outcome') = 'updated', 'Stage advancement should succeed under active lease.';

  -- 4. Duplicate billable operation prevention & uncertain reservation lock
  v_res := public.reserve_ai_provider_operation(
    v_user_a, v_gen_id, v_op_id, 1, 'image_generation', 'google_imagen', 'imagen-3', 0.04, true, false
  );
  ASSERT (v_res ->> 'outcome') = 'reserved', 'First billable operation reservation should succeed.';

  v_res := public.reserve_ai_provider_operation(
    v_user_a, v_gen_id, v_op_id_2, 2, 'image_generation', 'google_imagen', 'imagen-3', 0.04, true, false
  );
  ASSERT (v_res ->> 'outcome') = 'duplicate_blocked', 'Duplicate billable op for same request+type must be blocked.';

  PERFORM public.mark_ai_provider_operation_submitted(v_op_id, 1);
  v_res := public.finalize_ai_provider_operation(v_op_id, 1, 'outcome_uncertain', 'prov-timeout-1', 0.04, NULL, 'AI_OUTCOME_UNKNOWN', false);
  ASSERT (v_res ->> 'outcome') = 'finalized', 'Uncertain outcome finalization should succeed.';

  -- Verify reserved_cost_usd stays locked after outcome_uncertain
  PERFORM 1 FROM public.ai_spending_ceilings
    WHERE scope_key = 'user:' || v_user_a::text AND reserved_cost_usd = 0.04;
  ASSERT FOUND, 'Uncertain operation must keep reserved_cost_usd locked.';

  -- 5. Cross-user RLS and zero client access to spending ceilings
  SET LOCAL ROLE authenticated;
  PERFORM set_config('request.jwt.claims', json_build_object('sub', v_user_b::text, 'role', 'authenticated')::text, true);
  SELECT COUNT(*) INTO v_count FROM public.design_generation_workflows WHERE generation_request_id = v_gen_id;
  ASSERT v_count = 0, 'User B must NOT see User A generation workflow.';

  BEGIN
    PERFORM * FROM public.ai_spending_ceilings;
    RAISE EXCEPTION 'Authenticated users must NOT read ai_spending_ceilings.';
  EXCEPTION
    WHEN insufficient_privilege THEN
      NULL;
  END;

  BEGIN
    PERFORM public.create_generation_submission_atomic(
      v_user_a, v_project_a, v_room_a, v_ver_id, NULL,
      'google_imagen', 'imagen-3', '{}'::jsonb, '{}'::jsonb,
      'v1', 'v1', '1.0.0', '1.0.0', v_sha,
      'wf-idem-hack', v_fp1, 'dpdp-v1', 2, true, 0.05, false
    );
    RAISE EXCEPTION 'Authenticated user must NOT execute create_generation_submission_atomic.';
  EXCEPTION
    WHEN insufficient_privilege THEN
      NULL;
  END;
  RESET ROLE;
END;
$$;

ROLLBACK;
