-- Ruumivo Generated Design Persistence & Private Storage Security Verification Script
-- Run manually against an authorized local or development Supabase PostgreSQL database
-- after applying all migrations through 20261218000200_generated_designs_storage.sql.
-- Wrapped in BEGIN ... ROLLBACK so test users, rows, and objects never persist.

BEGIN;

DO $$
DECLARE
  v_user_a UUID := '11111111-1111-4111-8111-111111111111';
  v_user_b UUID := '22222222-2222-4222-8222-222222222222';
  v_project_a UUID := '33333333-3333-4333-8333-333333333333';
  v_room_a UUID := '44444444-4444-4444-8444-444444444444';
  v_room_b UUID := '55555555-5555-4555-8555-555555555555';
  v_img_a1 TEXT := v_user_a::text || '/' || v_project_a::text || '/' || v_room_a::text || '/aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaa1.jpg';
  v_img_a2 TEXT := v_user_a::text || '/' || v_project_a::text || '/' || v_room_a::text || '/aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaa2.jpg';
  v_res JSONB;
  v_ver_a1 UUID;
  v_ver_a2 UUID;
  v_analysis_id UUID;
  v_req_id UUID;
  v_design_id UUID := '66666666-6666-4666-8666-666666666666';
  v_design_path TEXT := v_user_a::text || '/' || v_project_a::text || '/' || v_room_a::text || '/REQ_PLACEHOLDER/' || v_design_id::text || '.png';
  v_op_id UUID := '77777777-7777-4777-8777-777777777777';
  v_sha TEXT := repeat('a', 64);
  v_fp1 TEXT := repeat('b', 64);
  v_fp2 TEXT := repeat('c', 64);
  v_count INTEGER;
  v_bucket RECORD;
BEGIN
  -- 1. Verify private bucket configuration
  SELECT id, public, file_size_limit, allowed_mime_types
    INTO v_bucket
  FROM storage.buckets
  WHERE id = 'generated-designs';

  ASSERT FOUND, 'generated-designs bucket must exist.';
  ASSERT v_bucket.public = false, 'generated-designs bucket must be private (public=false).';
  ASSERT v_bucket.file_size_limit = 20971520, 'generated-designs file_size_limit must be 20971520 bytes.';
  ASSERT 'image/jpeg' = ANY(v_bucket.allowed_mime_types)
     AND 'image/png' = ANY(v_bucket.allowed_mime_types)
     AND 'image/webp' = ANY(v_bucket.allowed_mime_types),
     'generated-designs bucket must permit image/jpeg, image/png, and image/webp.';

  -- 2. Seed synthetic auth users, project, and two rooms in project A
  INSERT INTO auth.users (id, email)
  VALUES
    (v_user_a, 'ruumivo-persist-a@example.com'),
    (v_user_b, 'ruumivo-persist-b@example.com');

  INSERT INTO public.projects (id, user_id, title, status)
  VALUES (v_project_a, v_user_a, 'Persistence Test Project', 'active');

  INSERT INTO public.rooms (id, project_id, name, room_type, currency)
  VALUES
    (v_room_a, v_project_a, 'Living Room A', 'living_room', 'INR'),
    (v_room_b, v_project_a, 'Bedroom B', 'bedroom', 'INR');

  -- 3. Room image versioning: record v1, replace with v2 cleanly, verify single current version
  v_res := public.record_room_image_version_and_set_current(
    v_user_a, v_project_a, v_room_a, v_img_a1, NULL,
    'image/jpeg', 1200, 900, 123456, v_sha, false
  );
  ASSERT (v_res ->> 'outcome') = 'updated', 'v1 room image version insert failed.';
  ASSERT (v_res ->> 'version_number')::integer = 1, 'First room image version must be version_number 1.';
  v_ver_a1 := (v_res ->> 'version_id')::uuid;

  v_res := public.record_room_image_version_and_set_current(
    v_user_a, v_project_a, v_room_a, v_img_a2, v_img_a1,
    'image/jpeg', 1280, 960, 223456, v_fp1, false
  );
  ASSERT (v_res ->> 'outcome') = 'updated', 'v2 room image version replacement failed.';
  ASSERT (v_res ->> 'version_number')::integer = 2, 'Replaced room image version must be version_number 2.';
  v_ver_a2 := (v_res ->> 'version_id')::uuid;

  SELECT COUNT(*) INTO v_count
  FROM public.room_image_versions
  WHERE room_id = v_room_a AND is_current = true AND deleted_at IS NULL;
  ASSERT v_count = 1, 'Exactly one room_image_versions row may remain current per room.';

  -- 4. Room analysis bound strictly to room_image_version_id + secret key blocking
  v_res := public.record_room_analysis(
    v_user_a, v_room_a, v_ver_a2, 'google_gemini', 'gemini-2.5-flash',
    '1.0.0', '1.0.0', 'req-vis-1',
    jsonb_build_object('schema_version', '1.0.0', 'room_type', 'living_room'),
    'suitable', 'succeeded', NULL, 250, true
  );
  ASSERT (v_res ->> 'outcome') = 'recorded', 'Expected room_analysis recording to succeed.';
  v_analysis_id := ((v_res -> 'analysis') ->> 'id')::uuid;

  BEGIN
    PERFORM public.record_room_analysis(
      v_user_a, v_room_a, v_ver_a2, 'google_gemini', 'gemini-2.5-flash',
      '1.0.0', '1.0.0', NULL,
      jsonb_build_object('signed_url', 'https://secret.example/x?token=abc'),
      'suitable', 'succeeded', NULL, 100, true
    );
    RAISE EXCEPTION 'Forbidden signed_url key inside analysis_data should fail CHECK constraint.';
  EXCEPTION
    WHEN check_violation THEN
      NULL;
  END;

  -- Cross-room mismatch rejected
  BEGIN
    INSERT INTO public.room_analyses (
      room_image_version_id, room_id, user_id, provider, model, schema_version,
      instruction_version, analysis_data, image_suitability, analysis_status, processing_duration_ms
    )
    VALUES (
      v_ver_a2, v_room_b, v_user_a, 'google_gemini', 'gemini-2.5-flash', '1.0.0',
      '1.0.0', '{"room_type":"living_room"}'::jsonb, 'suitable', 'succeeded', 100
    );
    RAISE EXCEPTION 'Mismatched room_id against room_image_version_id must be rejected.';
  EXCEPTION
    WHEN foreign_key_violation THEN
      NULL;
  END;

  -- 5. Generation request idempotency & cross-version validation
  v_res := public.create_design_generation_request(
    v_user_a, v_project_a, v_room_a, v_ver_a2, v_analysis_id, NULL, NULL,
    'google_imagen', 'imagen-3', '{"style":"japandi"}'::jsonb, '{"objective":"calm"}'::jsonb,
    '1.0.0', '1.0.0', '1.0.0', '1.0.0', v_sha, 2, 'idem-key-001', v_fp1, true
  );
  ASSERT (v_res ->> 'outcome') = 'created', 'Generation request creation failed.';
  v_req_id := ((v_res -> 'request') ->> 'id')::uuid;

  v_res := public.create_design_generation_request(
    v_user_a, v_project_a, v_room_a, v_ver_a2, v_analysis_id, NULL, NULL,
    'google_imagen', 'imagen-3', '{"style":"japandi"}'::jsonb, '{"objective":"calm"}'::jsonb,
    '1.0.0', '1.0.0', '1.0.0', '1.0.0', v_sha, 2, 'idem-key-001', v_fp1, true
  );
  ASSERT (v_res ->> 'outcome') = 'idempotent_hit', 'Identical idempotency key/fingerprint must return idempotent_hit.';

  v_res := public.create_design_generation_request(
    v_user_a, v_project_a, v_room_a, v_ver_a2, v_analysis_id, NULL, NULL,
    'google_imagen', 'imagen-3', '{"style":"modern"}'::jsonb, '{"objective":"different"}'::jsonb,
    '1.0.0', '1.0.0', '1.0.0', '1.0.0', v_sha, 2, 'idem-key-001', v_fp2, true
  );
  ASSERT (v_res ->> 'outcome') = 'idempotency_conflict', 'Changed fingerprint with same idempotency key must return idempotency_conflict.';

  -- 6. Generated design reservation -> finalize -> storage RLS visibility -> geometry rejection sync
  v_design_path := pg_catalog.replace(v_design_path, 'REQ_PLACEHOLDER', v_req_id::text);
  v_res := public.reserve_generated_design_record(
    v_design_id, v_user_a, v_req_id, 0, v_design_path, 'image/png',
    1024, 768, 500000, v_fp1, 'provider-out-1', 'passed', true
  );
  ASSERT (v_res ->> 'outcome') = 'reserved', 'Expected generated design pending_storage reservation.';

  -- Direct insert into storage.objects for test verification
  INSERT INTO storage.objects (bucket_id, name, owner)
  VALUES ('generated-designs', v_design_path, v_user_a);

  -- While pending_storage, User A must NOT see object via authenticated Storage SELECT policy
  SET LOCAL ROLE authenticated;
  PERFORM set_config('request.jwt.claims', json_build_object('sub', v_user_a::text, 'role', 'authenticated')::text, true);
  SELECT COUNT(*) INTO v_count
  FROM storage.objects
  WHERE bucket_id = 'generated-designs' AND name = v_design_path;
  ASSERT v_count = 0, 'pending_storage generated design must NOT be visible through authenticated storage SELECT RLS.';
  RESET ROLE;

  -- Finalize -> available
  v_res := public.finalize_generated_design_storage(v_user_a, v_design_id, 'available');
  ASSERT (v_res ->> 'outcome') = 'finalized', 'Finalize generated design failed.';

  -- Delete eligible room must return has_dependencies
  SET LOCAL ROLE authenticated;
  PERFORM set_config('request.jwt.claims', json_build_object('sub', v_user_a::text, 'role', 'authenticated')::text, true);
  ASSERT public.delete_eligible_room(v_project_a, v_room_a) = 'has_dependencies',
    'Room with active generated_designs and room_image_versions cannot be deleted.';

  -- User A now sees own available generated design in Storage & tables, User B does not
  SELECT COUNT(*) INTO v_count
  FROM storage.objects
  WHERE bucket_id = 'generated-designs' AND name = v_design_path;
  ASSERT v_count = 1, 'User A must see own verified available object via Storage RLS.';

  PERFORM set_config('request.jwt.claims', json_build_object('sub', v_user_b::text, 'role', 'authenticated')::text, true);
  SELECT COUNT(*) INTO v_count FROM public.generated_designs WHERE id = v_design_id;
  ASSERT v_count = 0, 'User B must NOT read User A generated_designs.';
  SELECT COUNT(*) INTO v_count FROM storage.objects WHERE bucket_id = 'generated-designs' AND name = v_design_path;
  ASSERT v_count = 0, 'User B must NOT read User A Storage objects.';

  -- Ordinary user cannot execute service_role RPC or mutate generated_designs
  BEGIN
    PERFORM public.record_geometry_evaluation(
      v_user_a, v_design_id, '1.0.0', '1.0.0', 'synthetic_fixture', 'accepted'
    );
    RAISE EXCEPTION 'Authenticated user must NOT have EXECUTE privilege on record_geometry_evaluation.';
  EXCEPTION
    WHEN insufficient_privilege THEN
      NULL;
  END;

  BEGIN
    UPDATE public.rooms SET current_image_version_id = NULL WHERE id = v_room_a;
    RAISE EXCEPTION 'Authenticated user must NOT mutate rooms.current_image_version_id.';
  EXCEPTION
    WHEN insufficient_privilege OR SQLSTATE '42501' THEN
      NULL;
  END;

  RESET ROLE;

  -- Geometry rejection syncs authoritative_geometry_evaluation_id AND downgrades publication_status
  v_res := public.record_geometry_evaluation(
    v_user_a, v_design_id, '1.0.0', '1.0.0', 'multimodal_paired_comparison', 'rejected',
    'google_gemini', 'gemini-2.5-flash', 'req-geo-1',
    jsonb_build_object('acceptance_status', 'rejected', 'reason', 'major_wall_shift'),
    410, true
  );
  ASSERT (v_res ->> 'outcome') = 'recorded', 'Expected geometry evaluation to record cleanly.';
  ASSERT ((v_res -> 'design') ->> 'geometry_validation_status') = 'rejected',
    'generated_designs.geometry_validation_status must sync to rejected.';
  ASSERT ((v_res -> 'design') ->> 'publication_status') = 'rejected',
    'Rejected geometry evaluation must downgrade generated_designs.publication_status to rejected.';

  -- 7. Usage accounting deduplication & NULL counter preservation
  v_res := public.record_ai_usage(
    v_user_a, v_op_id, 1, 'image_generation', 'google_imagen', 'imagen-3', 'uncertain',
    '{"usage_status":"unknown","input_tokens":null,"output_tokens":null}'::jsonb,
    v_req_id, NULL, NULL, NULL, NULL, NULL, 'USD', 'v1', 120000, true
  );
  ASSERT (v_res ->> 'outcome') = 'recorded', 'Usage record insert failed.';

  v_res := public.record_ai_usage(
    v_user_a, v_op_id, 1, 'image_generation', 'google_imagen', 'imagen-3', 'uncertain',
    '{}'::jsonb, v_req_id, NULL, NULL, NULL, NULL, NULL, 'USD', 'v1', 120000, true
  );
  ASSERT (v_res ->> 'outcome') = 'duplicate_ignored', 'Duplicate (operation_id, attempt_number) must be deduplicated.';

  -- 8. Two-phase deletion hides Storage object immediately and transitions cleanly to deleted
  v_res := public.begin_generated_design_deletion(v_user_a, v_design_id);
  ASSERT (v_res ->> 'outcome') = 'deletion_pending', 'Expected deletion_pending transition.';

  SET LOCAL ROLE authenticated;
  PERFORM set_config('request.jwt.claims', json_build_object('sub', v_user_a::text, 'role', 'authenticated')::text, true);
  SELECT COUNT(*) INTO v_count FROM storage.objects WHERE bucket_id = 'generated-designs' AND name = v_design_path;
  ASSERT v_count = 0, 'deletion_pending object must be hidden immediately from authenticated Storage SELECT RLS.';
  RESET ROLE;

  DELETE FROM storage.objects WHERE bucket_id = 'generated-designs' AND name = v_design_path;
  v_res := public.complete_generated_design_deletion(v_user_a, v_design_id);
  ASSERT (v_res ->> 'outcome') = 'deleted', 'Expected clean transition from deletion_pending to deleted.';

  -- Clear room image and delete room via delete_eligible_room
  PERFORM public.clear_room_original_image_path(v_user_a, v_project_a, v_room_a, v_img_a2);
  SET LOCAL ROLE authenticated;
  PERFORM set_config('request.jwt.claims', json_build_object('sub', v_user_a::text, 'role', 'authenticated')::text, true);
  ASSERT public.delete_eligible_room(v_project_a, v_room_a) = 'deleted',
    'Room should delete cleanly once room_image_versions and generated_designs are cleared/deleted.';
  RESET ROLE;
END;
$$;

ROLLBACK;
