-- Ruumivo Room Integrity Trigger, RLS Cross-User Isolation & Safe Deletion Verification
-- Run ONLY against a local or isolated development Supabase PostgreSQL DB after applying all migrations:
--   psql "$SUPABASE_DB_URL" -v ON_ERROR_STOP=1 -f supabase/tests/room_integrity_verification.sql

BEGIN;

DO $$
DECLARE
  v_user_a UUID := '11111111-1111-4111-8111-111111111111';
  v_user_b UUID := '22222222-2222-4222-8222-222222222222';
  v_proj_a UUID;
  v_proj_a_arch UUID;
  v_proj_b UUID;
  v_room_empty UUID;
  v_room_photo UUID;
  v_room_arch UUID;
  v_res TEXT;
  v_count INTEGER;
BEGIN
  INSERT INTO auth.users (id, instance_id, aud, role, email)
  VALUES
    (v_user_a, '00000000-0000-0000-0000-000000000000', 'authenticated', 'authenticated', 'room-user-a@example.invalid'),
    (v_user_b, '00000000-0000-0000-0000-000000000000', 'authenticated', 'authenticated', 'room-user-b@example.invalid')
  ON CONFLICT (id) DO NOTHING;

  PERFORM set_config('request.jwt.claims', json_build_object('sub', v_user_a::text, 'role', 'authenticated')::text, true);
  PERFORM set_config('request.jwt.claim.sub', v_user_a::text, true);
  EXECUTE 'SET LOCAL ROLE authenticated';

  INSERT INTO public.projects (user_id, title, status)
  VALUES (v_user_a, 'Active Home A', 'active')
  RETURNING id INTO v_proj_a;

  INSERT INTO public.projects (user_id, title, status)
  VALUES (v_user_a, 'Archived Home A', 'active')
  RETURNING id INTO v_proj_a_arch;

  INSERT INTO public.rooms (project_id, name, room_type)
  VALUES (v_proj_a, 'Empty Room', 'living_room')
  RETURNING id INTO v_room_empty;

  INSERT INTO public.rooms (project_id, name, room_type)
  VALUES (v_proj_a, 'Photo Room', 'bedroom')
  RETURNING id INTO v_room_photo;

  -- Simulate FastAPI trusted image reference attachment via service_role RPC contract
  RESET ROLE;
  PERFORM set_config('request.jwt.claims', json_build_object('sub', v_user_a::text, 'role', 'service_role')::text, true);
  PERFORM public.set_room_original_image_path(
    v_user_a,
    v_proj_a,
    v_room_photo,
    v_user_a::text || '/' || v_proj_a::text || '/' || v_room_photo::text || '/aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa.jpg',
    NULL
  );
  PERFORM set_config('request.jwt.claims', json_build_object('sub', v_user_a::text, 'role', 'authenticated')::text, true);
  PERFORM set_config('request.jwt.claim.sub', v_user_a::text, true);
  EXECUTE 'SET LOCAL ROLE authenticated';

  INSERT INTO public.rooms (project_id, name, room_type)
  VALUES (v_proj_a_arch, 'Frozen Room', 'kitchen')
  RETURNING id INTO v_room_arch;

  -- Archive second project
  UPDATE public.projects SET status = 'archived' WHERE id = v_proj_a_arch;

  -- Archived project blocks direct SQL INSERT / UPDATE / DELETE on rooms
  BEGIN
    INSERT INTO public.rooms (project_id, name, room_type)
    VALUES (v_proj_a_arch, 'Blocked Room', 'home_office');
    RAISE EXCEPTION 'Should not insert into archived project';
  EXCEPTION
    WHEN object_not_in_prerequisite_state THEN NULL;
  END;

  BEGIN
    UPDATE public.rooms SET name = 'Tampered' WHERE id = v_room_arch;
    RAISE EXCEPTION 'Should not update room inside archived project';
  EXCEPTION
    WHEN object_not_in_prerequisite_state THEN NULL;
  END;

  SELECT public.delete_eligible_room(v_proj_a_arch, v_room_arch) INTO v_res;
  ASSERT v_res = 'project_archived', 'Archived project must return project_archived';

  -- Room with uploaded image path returns has_dependencies
  SELECT public.delete_eligible_room(v_proj_a, v_room_photo) INTO v_res;
  ASSERT v_res = 'has_dependencies', 'Room with uploaded photo must return has_dependencies';

  -- Cross-project room mismatch rejected safely
  SELECT public.delete_eligible_room(v_proj_a_arch, v_room_empty) INTO v_res;
  ASSERT v_res IN ('not_found', 'project_archived'), 'Mismatched project/room IDs must fail';

  -- Empty room inside active project deletes cleanly
  SELECT public.delete_eligible_room(v_proj_a, v_room_empty) INTO v_res;
  ASSERT v_res = 'deleted', 'Empty room should delete cleanly';

  SELECT count(*) INTO v_count FROM public.rooms WHERE id = v_room_empty;
  ASSERT v_count = 0, 'Deleted room should be removed';

  -- User B cannot delete User A room
  RESET ROLE;
  PERFORM set_config('request.jwt.claims', json_build_object('sub', v_user_b::text, 'role', 'authenticated')::text, true);
  PERFORM set_config('request.jwt.claim.sub', v_user_b::text, true);
  EXECUTE 'SET LOCAL ROLE authenticated';

  INSERT INTO public.projects (user_id, title, status)
  VALUES (v_user_b, 'User B Project', 'active')
  RETURNING id INTO v_proj_b;

  SELECT public.delete_eligible_room(v_proj_a, v_room_photo) INTO v_res;
  ASSERT v_res = 'not_found', 'User B must receive not_found for User A room';

  RESET ROLE;
END $$;

ROLLBACK;
