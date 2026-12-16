-- Ruumivo Background Jobs Schema, Lease Fencing, RLS & Idempotency Verification
-- Run ONLY against a local or isolated development Supabase PostgreSQL DB after applying all migrations:
--   psql "$SUPABASE_DB_URL" -v ON_ERROR_STOP=1 -f supabase/tests/background_jobs_verification.sql

BEGIN;

DO $$
DECLARE
  v_user_a UUID := '11111111-1111-4111-8111-111111111111';
  v_user_b UUID := '22222222-2222-4222-8222-222222222222';
  v_fp TEXT := repeat('a', 64);
  v_fp_other TEXT := repeat('b', 64);
  v_res JSONB;
  v_job_id UUID;
  v_room_job_id UUID;
  v_proj_id UUID;
  v_room_id UUID;
  v_lease UUID;
  v_lease_stale UUID := 'cccccccc-cccc-4ccc-8ccc-cccccccccccc';
  v_count INTEGER;
BEGIN
  INSERT INTO auth.users (id, instance_id, aud, role, email)
  VALUES
    (v_user_a, '00000000-0000-0000-0000-000000000000', 'authenticated', 'authenticated', 'jobs-a@example.invalid'),
    (v_user_b, '00000000-0000-0000-0000-000000000000', 'authenticated', 'authenticated', 'jobs-b@example.invalid')
  ON CONFLICT (id) DO NOTHING;

  -- Authenticated users cannot insert/update/delete background_jobs or call service_role RPCs directly
  PERFORM set_config('request.jwt.claims', json_build_object('sub', v_user_a::text, 'role', 'authenticated')::text, true);
  PERFORM set_config('request.jwt.claim.sub', v_user_a::text, true);
  EXECUTE 'SET LOCAL ROLE authenticated';

  BEGIN
    INSERT INTO public.background_jobs (user_id, job_type) VALUES (v_user_a, 'diagnostic_echo');
    RAISE EXCEPTION 'Authenticated INSERT into background_jobs must fail';
  EXCEPTION
    WHEN insufficient_privilege THEN NULL;
  END;

  BEGIN
    PERFORM public.create_or_get_background_job(v_user_a, 'diagnostic_echo', NULL, NULL, 3, 'k1', v_fp, '{}'::jsonb, 5);
    RAISE EXCEPTION 'Authenticated call to service_role RPC must fail';
  EXCEPTION
    WHEN insufficient_privilege THEN NULL;
  END;

  -- Create job under service_role / owner context
  RESET ROLE;
  v_res := public.create_or_get_background_job(
    v_user_a,
    'diagnostic_echo',
    NULL,
    NULL,
    3,
    'idem-key-1',
    v_fp,
    '{"message": "hello"}'::jsonb,
    5
  );
  ASSERT v_res ->> 'outcome' = 'created', 'Expected job creation to succeed';
  v_job_id := (v_res -> 'job' ->> 'id')::uuid;

  -- Equivalent repeated idempotency key returns existing job
  v_res := public.create_or_get_background_job(
    v_user_a, 'diagnostic_echo', NULL, NULL, 3, 'idem-key-1', v_fp, '{"message": "hello"}'::jsonb, 5
  );
  ASSERT v_res ->> 'outcome' = 'existing', 'Equivalent idempotency key must reuse existing job';

  -- Conflicting fingerprint with same idempotency key returns conflict
  v_res := public.create_or_get_background_job(
    v_user_a, 'diagnostic_echo', NULL, NULL, 3, 'idem-key-1', v_fp_other, '{"message": "changed"}'::jsonb, 5
  );
  ASSERT v_res ->> 'outcome' = 'idempotency_conflict', 'Conflicting reuse must return conflict';

  -- RLS check: User A reads own job, User B sees zero rows
  PERFORM set_config('request.jwt.claims', json_build_object('sub', v_user_a::text, 'role', 'authenticated')::text, true);
  PERFORM set_config('request.jwt.claim.sub', v_user_a::text, true);
  EXECUTE 'SET LOCAL ROLE authenticated';
  SELECT count(*) INTO v_count FROM public.background_jobs WHERE id = v_job_id;
  ASSERT v_count = 1, 'User A must see own background job';

  RESET ROLE;
  PERFORM set_config('request.jwt.claims', json_build_object('sub', v_user_b::text, 'role', 'authenticated')::text, true);
  PERFORM set_config('request.jwt.claim.sub', v_user_b::text, true);
  EXECUTE 'SET LOCAL ROLE authenticated';
  SELECT count(*) INTO v_count FROM public.background_jobs WHERE id = v_job_id;
  ASSERT v_count = 0, 'User B must NOT see User A background job';

  -- Claim job atomically, reject duplicate claim while active lease valid, reject stale lease progress
  RESET ROLE;
  v_res := public.claim_background_job_attempt(v_job_id, 300);
  ASSERT v_res ->> 'outcome' = 'claimed', 'Claim must succeed';
  v_lease := (v_res ->> 'lease_token')::uuid;

  v_res := public.claim_background_job_attempt(v_job_id, 300);
  ASSERT v_res ->> 'outcome' = 'skipped_already_running', 'Duplicate claim while leased must be skipped';

  v_res := public.update_background_job_progress(v_job_id, v_lease_stale, 50, 300);
  ASSERT v_res ->> 'outcome' = 'stale_lease', 'Stale worker lease must be rejected';

  v_res := public.complete_background_job_attempt(v_job_id, v_lease, '{"digest": "abc"}'::jsonb);
  ASSERT v_res ->> 'outcome' = 'succeeded', 'Valid lease must complete job';

  -- Failing or mutating a terminal succeeded job must be rejected
  v_res := public.fail_or_retry_background_job(v_job_id, v_lease, true, 'late_fail', NULL);
  ASSERT v_res ->> 'outcome' = 'stale_lease', 'Late failure must not overwrite terminal succeeded job';

  -- Audit remediation check: project deletion clears BOTH project_id and room_id without CHECK violation
  INSERT INTO public.projects (user_id, title, status)
  VALUES (v_user_a, 'Cascade Audit Project', 'active')
  RETURNING id INTO v_proj_id;

  INSERT INTO public.rooms (project_id, name, room_type)
  VALUES (v_proj_id, 'Audit Room', 'living_room')
  RETURNING id INTO v_room_id;

  v_res := public.create_or_get_background_job(
    v_user_a, 'diagnostic_echo', v_proj_id, v_room_id, 1, 'cascade-key-1', v_fp, '{"message": "cascade"}'::jsonb, 5
  );
  ASSERT v_res ->> 'outcome' = 'created', 'Room-scoped job creation must succeed';
  v_room_job_id := (v_res -> 'job' ->> 'id')::uuid;

  DELETE FROM public.projects WHERE id = v_proj_id;
  SELECT count(*) INTO v_count
  FROM public.background_jobs
  WHERE id = v_room_job_id AND project_id IS NULL AND room_id IS NULL;
  ASSERT v_count = 1, 'Project cascade must null both project_id and room_id cleanly';
END $$;

ROLLBACK;
