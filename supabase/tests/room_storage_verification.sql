-- Ruumivo Room Originals Bucket, Direct-Bypass Trust Boundary & CAS Storage Verification
-- Run ONLY against a local or isolated development Supabase PostgreSQL DB after applying all migrations:
--   psql "$SUPABASE_DB_URL" -v ON_ERROR_STOP=1 -f supabase/tests/room_storage_verification.sql

BEGIN;

DO $$
DECLARE
  v_user_a UUID := '11111111-1111-4111-8111-111111111111';
  v_user_b UUID := '22222222-2222-4222-8222-222222222222';
  v_proj_a UUID;
  v_proj_arch UUID;
  v_room_a UUID;
  v_room_arch UUID;
  v_path_1 TEXT;
  v_path_2 TEXT;
  v_bucket_public BOOLEAN;
  v_res JSONB;
  v_count INTEGER;
BEGIN
  SELECT public INTO v_bucket_public FROM storage.buckets WHERE id = 'room-originals';
  ASSERT v_bucket_public IS FALSE, 'room-originals bucket must exist and remain private';

  INSERT INTO auth.users (id, instance_id, aud, role, email)
  VALUES
    (v_user_a, '00000000-0000-0000-0000-000000000000', 'authenticated', 'authenticated', 'storage-a@example.invalid'),
    (v_user_b, '00000000-0000-0000-0000-000000000000', 'authenticated', 'authenticated', 'storage-b@example.invalid')
  ON CONFLICT (id) DO NOTHING;

  PERFORM set_config('request.jwt.claims', json_build_object('sub', v_user_a::text, 'role', 'authenticated')::text, true);
  PERFORM set_config('request.jwt.claim.sub', v_user_a::text, true);
  EXECUTE 'SET LOCAL ROLE authenticated';

  INSERT INTO public.projects (user_id, title, status)
  VALUES (v_user_a, 'Active Home', 'active')
  RETURNING id INTO v_proj_a;

  INSERT INTO public.projects (user_id, title, status)
  VALUES (v_user_a, 'Archived Home', 'active')
  RETURNING id INTO v_proj_arch;

  INSERT INTO public.rooms (project_id, name, room_type)
  VALUES (v_proj_a, 'Living Room', 'living_room')
  RETURNING id INTO v_room_a;

  INSERT INTO public.rooms (project_id, name, room_type)
  VALUES (v_proj_arch, 'Frozen Room', 'bedroom')
  RETURNING id INTO v_room_arch;

  UPDATE public.projects SET status = 'archived' WHERE id = v_proj_arch;

  v_path_1 := v_user_a::text || '/' || v_proj_a::text || '/' || v_room_a::text || '/aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa.jpg';
  v_path_2 := v_user_a::text || '/' || v_proj_a::text || '/' || v_room_a::text || '/bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb.jpg';

  -- Authenticated users cannot forge original_image_path directly on INSERT or UPDATE
  BEGIN
    INSERT INTO public.rooms (project_id, name, room_type, original_image_path)
    VALUES (v_proj_a, 'Bypass Attempt', 'kitchen', v_path_1);
    RAISE EXCEPTION 'Authenticated INSERT with original_image_path must be rejected';
  EXCEPTION
    WHEN insufficient_privilege THEN NULL;
  END;

  BEGIN
    UPDATE public.rooms SET original_image_path = v_path_1 WHERE id = v_room_a;
    RAISE EXCEPTION 'Authenticated UPDATE(original_image_path) must be rejected';
  EXCEPTION
    WHEN insufficient_privilege THEN NULL;
  END;

  -- Authenticated users cannot call service_role-only CAS RPCs directly
  BEGIN
    PERFORM public.set_room_original_image_path(v_user_a, v_proj_a, v_room_a, v_path_1, NULL);
    RAISE EXCEPTION 'Authenticated call to set_room_original_image_path must be rejected';
  EXCEPTION
    WHEN insufficient_privilege THEN NULL;
  END;

  -- Authenticated users cannot upload directly into storage.objects for room-originals
  BEGIN
    INSERT INTO storage.objects (bucket_id, name, owner)
    VALUES ('room-originals', v_path_1, v_user_a);
    RAISE EXCEPTION 'Direct authenticated storage.objects INSERT must be rejected';
  EXCEPTION
    WHEN insufficient_privilege THEN NULL;
  END;

  -- Verify service_role / trusted backend CAS workflow + storage object visibility isolation
  RESET ROLE;
  INSERT INTO storage.objects (bucket_id, name, owner)
  VALUES ('room-originals', v_path_1, v_user_a);

  v_res := public.set_room_original_image_path(v_user_a, v_proj_a, v_room_a, v_path_1, NULL);
  ASSERT v_res ->> 'outcome' = 'updated', 'Expected initial upload CAS update to succeed';

  -- Wrong expected_old_path returns conflict without modifying current reference
  v_res := public.set_room_original_image_path(v_user_a, v_proj_a, v_room_a, v_path_2, NULL);
  ASSERT v_res ->> 'outcome' = 'conflict', 'Stale CAS replacement must return conflict';

  -- Archived project blocks image attachment
  v_res := public.set_room_original_image_path(
    v_user_a,
    v_proj_arch,
    v_room_arch,
    v_user_a::text || '/' || v_proj_arch::text || '/' || v_room_arch::text || '/cccccccc-cccc-4ccc-8ccc-cccccccccccc.jpg',
    NULL
  );
  ASSERT v_res ->> 'outcome' = 'project_archived', 'Archived project must reject image attachment';

  -- User A can SELECT active linked storage object; User B cannot; anon cannot
  PERFORM set_config('request.jwt.claims', json_build_object('sub', v_user_a::text, 'role', 'authenticated')::text, true);
  PERFORM set_config('request.jwt.claim.sub', v_user_a::text, true);
  EXECUTE 'SET LOCAL ROLE authenticated';
  SELECT count(*) INTO v_count FROM storage.objects WHERE bucket_id = 'room-originals' AND name = v_path_1;
  ASSERT v_count = 1, 'Owner should see active room original object';

  RESET ROLE;
  PERFORM set_config('request.jwt.claims', json_build_object('sub', v_user_b::text, 'role', 'authenticated')::text, true);
  PERFORM set_config('request.jwt.claim.sub', v_user_b::text, true);
  EXECUTE 'SET LOCAL ROLE authenticated';
  SELECT count(*) INTO v_count FROM storage.objects WHERE bucket_id = 'room-originals' AND name = v_path_1;
  ASSERT v_count = 0, 'User B must NOT see User A storage object';

  RESET ROLE;
  EXECUTE 'SET LOCAL ROLE anon';
  BEGIN
    SELECT count(*) INTO v_count FROM storage.objects WHERE bucket_id = 'room-originals' AND name = v_path_1;
    ASSERT v_count = 0, 'anon must NOT see any room-originals object';
  EXCEPTION
    WHEN insufficient_privilege THEN NULL;
  END;

  -- Clear path via service_role CAS RPC
  RESET ROLE;
  v_res := public.clear_room_original_image_path(v_user_a, v_proj_a, v_room_a, v_path_1);
  ASSERT v_res ->> 'outcome' = 'cleared', 'Expected CAS clear to succeed';
  ASSERT v_res ->> 'cleared_path' = v_path_1, 'Expected cleared_path to match removed path';

  v_res := public.clear_room_original_image_path(v_user_a, v_proj_a, v_room_a, NULL);
  ASSERT v_res ->> 'outcome' = 'already_empty', 'Repeated clear should return already_empty';
END $$;

ROLLBACK;
