-- Ruumivo Safe Empty-Project Deletion Verification Script
-- Execute ONLY against a local or isolated dev Supabase database after applying all migrations:
--   psql "$SUPABASE_DB_URL" -v ON_ERROR_STOP=1 -f supabase/tests/project_deletion_verification.sql

BEGIN;

DO $$
DECLARE
  v_user_a UUID := '11111111-1111-4111-8111-111111111111';
  v_user_b UUID := '22222222-2222-4222-8222-222222222222';
  v_empty_proj_a UUID;
  v_busy_proj_a UUID;
  v_res TEXT;
  v_count INTEGER;
BEGIN
  INSERT INTO auth.users (id, instance_id, aud, role, email)
  VALUES
    (v_user_a, '00000000-0000-0000-0000-000000000000', 'authenticated', 'authenticated', 'del-user-a@example.invalid'),
    (v_user_b, '00000000-0000-0000-0000-000000000000', 'authenticated', 'authenticated', 'del-user-b@example.invalid')
  ON CONFLICT (id) DO NOTHING;

  -- Setup empty and non-empty projects for User A
  PERFORM set_config('request.jwt.claims', json_build_object('sub', v_user_a::text, 'role', 'authenticated')::text, true);
  PERFORM set_config('request.jwt.claim.sub', v_user_a::text, true);
  EXECUTE 'SET LOCAL ROLE authenticated';

  INSERT INTO public.projects (user_id, title, status)
  VALUES (v_user_a, 'Empty Project A', 'draft')
  RETURNING id INTO v_empty_proj_a;

  INSERT INTO public.projects (user_id, title, status)
  VALUES (v_user_a, 'Busy Project A', 'active')
  RETURNING id INTO v_busy_proj_a;

  INSERT INTO public.rooms (project_id, name, room_type)
  VALUES (v_busy_proj_a, 'Living Room', 'living_room');

  -- Anonymous cannot execute delete_empty_project
  RESET ROLE;
  PERFORM set_config('request.jwt.claims', '{}', true);
  PERFORM set_config('request.jwt.claim.sub', '', true);
  EXECUTE 'SET LOCAL ROLE anon';
  BEGIN
    PERFORM public.delete_empty_project(v_empty_proj_a);
    RAISE EXCEPTION 'anon must NOT be allowed to call delete_empty_project';
  EXCEPTION
    WHEN insufficient_privilege THEN NULL;
  END;

  -- User B cannot delete User A's empty or busy projects
  RESET ROLE;
  PERFORM set_config('request.jwt.claims', json_build_object('sub', v_user_b::text, 'role', 'authenticated')::text, true);
  PERFORM set_config('request.jwt.claim.sub', v_user_b::text, true);
  EXECUTE 'SET LOCAL ROLE authenticated';

  SELECT public.delete_empty_project(v_empty_proj_a) INTO v_res;
  ASSERT v_res = 'not_found', 'User B must receive not_found for User A project';

  -- User A cannot delete project with dependent rooms (neither via RPC nor direct DELETE)
  RESET ROLE;
  PERFORM set_config('request.jwt.claims', json_build_object('sub', v_user_a::text, 'role', 'authenticated')::text, true);
  PERFORM set_config('request.jwt.claim.sub', v_user_a::text, true);
  EXECUTE 'SET LOCAL ROLE authenticated';

  SELECT public.delete_empty_project(v_busy_proj_a) INTO v_res;
  ASSERT v_res = 'has_dependencies', 'Project containing rooms must return has_dependencies';

  BEGIN
    DELETE FROM public.projects WHERE id = v_busy_proj_a;
    RAISE EXCEPTION 'Direct DELETE on non-empty project must be blocked by safe-delete trigger';
  EXCEPTION
    WHEN foreign_key_violation THEN NULL;
  END;

  -- User A can delete empty project safely
  SELECT public.delete_empty_project(v_empty_proj_a) INTO v_res;
  ASSERT v_res = 'deleted', 'Empty project owned by User A should delete cleanly';

  SELECT count(*) INTO v_count FROM public.projects WHERE id = v_empty_proj_a;
  ASSERT v_count = 0, 'Deleted project should no longer exist';

  SELECT count(*) INTO v_count FROM public.projects WHERE id = v_busy_proj_a;
  ASSERT v_count = 1, 'Project with dependencies must remain intact';

  RESET ROLE;
END $$;

ROLLBACK;
