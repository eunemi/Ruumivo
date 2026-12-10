-- Ruumivo Database Security & Constraint Verification Script
-- Run ONLY against a local or isolated development Supabase PostgreSQL database
-- after applying `supabase/migrations/*.sql` and `supabase/seed.sql`:
--
--   psql "$SUPABASE_DB_URL" -v ON_ERROR_STOP=1 -f supabase/tests/rls_verification.sql
--
-- Everything runs inside a transaction that rolls back cleanly so no test users or data remain.

BEGIN;

DO $$
DECLARE
  v_user_a UUID := '11111111-1111-4111-8111-111111111111';
  v_user_b UUID := '22222222-2222-4222-8222-222222222222';
  v_proj_a UUID;
  v_proj_b UUID;
  v_room_a UUID;
  v_style_id UUID;
  v_count INTEGER;
  v_affected INTEGER;
BEGIN
  -- -------------------------------------------------------------------------
  -- Setup isolated test auth users (superuser/test harness setup only)
  -- -------------------------------------------------------------------------
  INSERT INTO auth.users (id, instance_id, aud, role, email)
  VALUES
    (v_user_a, '00000000-0000-0000-0000-000000000000', 'authenticated', 'authenticated', 'test-user-a@example.invalid'),
    (v_user_b, '00000000-0000-0000-0000-000000000000', 'authenticated', 'authenticated', 'test-user-b@example.invalid')
  ON CONFLICT (id) DO NOTHING;

  -- Verify signup trigger automatically created profiles for both users
  SELECT count(*) INTO v_count
  FROM public.profiles
  WHERE id IN (v_user_a, v_user_b);
  ASSERT v_count = 2, 'Expected automatic trigger to create 2 profiles';

  -- Insert one inactive style to verify anon/authenticated users cannot read inactive rows
  INSERT INTO public.interior_styles (slug, name, description, category, is_active, sort_order)
  VALUES ('hidden-test-style', 'Hidden Test Style', 'Inactive test style record for RLS check.', 'Aesthetic', false, 999);

  SELECT id INTO v_style_id
  FROM public.interior_styles
  WHERE is_active = true
  LIMIT 1;
  ASSERT v_style_id IS NOT NULL, 'Expected at least 1 active seeded interior style';

  -- -------------------------------------------------------------------------
  -- 1. Anonymous user checks (`ROLE anon`)
  -- -------------------------------------------------------------------------
  PERFORM set_config('request.jwt.claims', '{}', true);
  PERFORM set_config('request.jwt.claim.sub', '', true);
  EXECUTE 'SET LOCAL ROLE anon';

  SELECT count(*) INTO v_count FROM public.interior_styles;
  ASSERT v_count >= 24, 'Anonymous user should read active interior styles';

  SELECT count(*) INTO v_count FROM public.interior_styles WHERE is_active = false;
  ASSERT v_count = 0, 'Anonymous user must NOT read inactive interior styles';

  BEGIN
    PERFORM count(*) FROM public.profiles;
    RAISE EXCEPTION 'Anonymous user should not have SELECT privilege on profiles';
  EXCEPTION
    WHEN insufficient_privilege THEN NULL;
  END;

  BEGIN
    PERFORM count(*) FROM public.projects;
    RAISE EXCEPTION 'Anonymous user should not have SELECT privilege on projects';
  EXCEPTION
    WHEN insufficient_privilege THEN NULL;
  END;

  BEGIN
    PERFORM count(*) FROM public.rooms;
    RAISE EXCEPTION 'Anonymous user should not have SELECT privilege on rooms';
  EXCEPTION
    WHEN insufficient_privilege THEN NULL;
  END;

  RESET ROLE;

  -- -------------------------------------------------------------------------
  -- 2. Authenticated User A checks (`ROLE authenticated`)
  -- -------------------------------------------------------------------------
  PERFORM set_config('request.jwt.claims', json_build_object('sub', v_user_a::text, 'role', 'authenticated')::text, true);
  PERFORM set_config('request.jwt.claim.sub', v_user_a::text, true);
  EXECUTE 'SET LOCAL ROLE authenticated';

  -- Can read/update own profile
  UPDATE public.profiles SET full_name = 'Aarav Mehta' WHERE id = v_user_a;
  GET DIAGNOSTICS v_affected = ROW_COUNT;
  ASSERT v_affected = 1, 'User A should update own profile';

  -- Cannot read User B profile
  SELECT count(*) INTO v_count FROM public.profiles WHERE id = v_user_b;
  ASSERT v_count = 0, 'User A must NOT read User B profile';

  -- Cannot modify User B profile
  UPDATE public.profiles SET full_name = 'Tampered' WHERE id = v_user_b;
  GET DIAGNOSTICS v_affected = ROW_COUNT;
  ASSERT v_affected = 0, 'User A must NOT update User B profile';

  -- Cannot modify interior_styles
  BEGIN
    INSERT INTO public.interior_styles (slug, name, description, category)
    VALUES ('rogue-style', 'Rogue Style', 'Unauthorized style creation attempt.', 'Aesthetic');
    RAISE EXCEPTION 'Ordinary user must NOT insert interior styles';
  EXCEPTION
    WHEN insufficient_privilege THEN NULL;
  END;

  -- Can create own project & room
  INSERT INTO public.projects (user_id, title, status)
  VALUES (v_user_a, 'Mumbai Living Refresh', 'active')
  RETURNING id INTO v_proj_a;

  INSERT INTO public.rooms (project_id, name, room_type, preferred_style_id, budget_min, budget_max, currency)
  VALUES (v_proj_a, 'Main Living Room', 'living_room', v_style_id, 50000.00, 150000.00, 'INR')
  RETURNING id INTO v_room_a;

  -- Invalid negative budget must fail
  BEGIN
    INSERT INTO public.rooms (project_id, name, room_type, budget_min)
    VALUES (v_proj_a, 'Bad Budget Room', 'bedroom', -100.00);
    RAISE EXCEPTION 'Negative budget_min must be rejected';
  EXCEPTION
    WHEN check_violation THEN NULL;
  END;

  -- budget_max < budget_min must fail
  BEGIN
    INSERT INTO public.rooms (project_id, name, room_type, budget_min, budget_max)
    VALUES (v_proj_a, 'Inverted Budget Room', 'bedroom', 90000.00, 50000.00);
    RAISE EXCEPTION 'budget_max < budget_min must be rejected';
  EXCEPTION
    WHEN check_violation THEN NULL;
  END;

  -- Invalid foreign key must fail
  BEGIN
    INSERT INTO public.rooms (project_id, name, room_type)
    VALUES ('99999999-9999-4999-8999-999999999999', 'Orphan Room', 'bedroom');
    RAISE EXCEPTION 'Unknown project_id FK must be rejected';
  EXCEPTION
    WHEN foreign_key_violation THEN NULL;
  END;

  RESET ROLE;

  -- -------------------------------------------------------------------------
  -- 3. Authenticated User B cross-tenant isolation checks
  -- -------------------------------------------------------------------------
  PERFORM set_config('request.jwt.claims', json_build_object('sub', v_user_b::text, 'role', 'authenticated')::text, true);
  PERFORM set_config('request.jwt.claim.sub', v_user_b::text, true);
  EXECUTE 'SET LOCAL ROLE authenticated';

  -- Cannot read User A's project or room
  SELECT count(*) INTO v_count FROM public.projects WHERE id = v_proj_a;
  ASSERT v_count = 0, 'User B must NOT see User A projects';

  SELECT count(*) INTO v_count FROM public.rooms WHERE id = v_room_a;
  ASSERT v_count = 0, 'User B must NOT see User A rooms';

  -- Cannot create a room inside User A's project
  BEGIN
    INSERT INTO public.rooms (project_id, name, room_type)
    VALUES (v_proj_a, 'Injected Room', 'bedroom');
    RAISE EXCEPTION 'User B must NOT insert room into User A project';
  EXCEPTION
    WHEN insufficient_privilege THEN NULL;
  END;

  -- Create User B project, then verify User A cannot steal/move rooms across projects
  INSERT INTO public.projects (user_id, title, status)
  VALUES (v_user_b, 'Bengaluru Study', 'draft')
  RETURNING id INTO v_proj_b;

  RESET ROLE;

  -- Switch back to User A and attempt to move User A's room into User B's project or reassign project user_id
  PERFORM set_config('request.jwt.claims', json_build_object('sub', v_user_a::text, 'role', 'authenticated')::text, true);
  PERFORM set_config('request.jwt.claim.sub', v_user_a::text, true);
  EXECUTE 'SET LOCAL ROLE authenticated';

  BEGIN
    UPDATE public.projects SET user_id = v_user_b WHERE id = v_proj_a;
    RAISE EXCEPTION 'User A must NOT reassign project ownership';
  EXCEPTION
    WHEN insufficient_privilege THEN NULL;
  END;

  BEGIN
    UPDATE public.rooms SET project_id = v_proj_b WHERE id = v_room_a;
    RAISE EXCEPTION 'User A must NOT move room into User B project';
  EXCEPTION
    WHEN insufficient_privilege THEN NULL;
  END;

  RESET ROLE;
END $$;

ROLLBACK;
