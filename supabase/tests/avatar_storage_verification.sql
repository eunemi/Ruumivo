-- Ruumivo Avatar Storage Bucket & RLS Isolation Verification Script
-- Run ONLY against a local or isolated development Supabase PostgreSQL database
-- after applying `supabase/migrations/*.sql`:
--
--   psql "$SUPABASE_DB_URL" -v ON_ERROR_STOP=1 -f supabase/tests/avatar_storage_verification.sql
--
-- Everything runs inside a transaction that rolls back cleanly so no test data persists.

BEGIN;

DO $$
DECLARE
  v_user_a UUID := '11111111-1111-4111-8111-111111111111';
  v_user_b UUID := '22222222-2222-4222-8222-222222222222';
  v_bucket_public BOOLEAN;
  v_size_limit BIGINT;
  v_count INTEGER;
  v_affected INTEGER;
BEGIN
  -- Verify private bucket configuration
  SELECT public, file_size_limit
  INTO v_bucket_public, v_size_limit
  FROM storage.buckets
  WHERE id = 'avatars';

  ASSERT FOUND, 'Expected private avatars bucket to exist';
  ASSERT v_bucket_public = false, 'avatars bucket must NOT be public';
  ASSERT v_size_limit = 5242880, 'avatars bucket file_size_limit must equal 5 MB (5242880 bytes)';

  -- Seed two test users and an owned avatar object for User A
  INSERT INTO auth.users (id, instance_id, aud, role, email)
  VALUES
    (v_user_a, '00000000-0000-0000-0000-000000000000', 'authenticated', 'authenticated', 'avatar-a@example.invalid'),
    (v_user_b, '00000000-0000-0000-0000-000000000000', 'authenticated', 'authenticated', 'avatar-b@example.invalid')
  ON CONFLICT (id) DO NOTHING;

  INSERT INTO storage.objects (bucket_id, name, owner, metadata)
  VALUES (
    'avatars',
    v_user_a::text || '/aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa.webp',
    v_user_a,
    '{"mimetype":"image/webp"}'::jsonb
  );

  -- 1. Anonymous visitor must see zero avatar objects
  PERFORM set_config('request.jwt.claims', '{}', true);
  PERFORM set_config('request.jwt.claim.sub', '', true);
  EXECUTE 'SET LOCAL ROLE anon';

  SELECT count(*) INTO v_count FROM storage.objects WHERE bucket_id = 'avatars';
  ASSERT v_count = 0, 'Anonymous role must NOT read private avatars';

  RESET ROLE;

  -- 2. Authenticated User B cannot read, delete, or upload inside User A folder
  PERFORM set_config('request.jwt.claims', json_build_object('sub', v_user_b::text, 'role', 'authenticated')::text, true);
  PERFORM set_config('request.jwt.claim.sub', v_user_b::text, true);
  EXECUTE 'SET LOCAL ROLE authenticated';

  SELECT count(*) INTO v_count
  FROM storage.objects
  WHERE bucket_id = 'avatars'
    AND name = v_user_a::text || '/aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa.webp';
  ASSERT v_count = 0, 'User B must NOT read User A avatar object';

  DELETE FROM storage.objects
  WHERE bucket_id = 'avatars'
    AND name = v_user_a::text || '/aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa.webp';
  GET DIAGNOSTICS v_affected = ROW_COUNT;
  ASSERT v_affected = 0, 'User B must NOT delete User A avatar object';

  BEGIN
    INSERT INTO storage.objects (bucket_id, name)
    VALUES ('avatars', v_user_a::text || '/bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb.png');
    RAISE EXCEPTION 'User B should not insert into User A avatar namespace';
  EXCEPTION
    WHEN insufficient_privilege THEN NULL;
  END;

  BEGIN
    INSERT INTO storage.objects (bucket_id, name)
    VALUES ('avatars', v_user_b::text || '/cccccccc-cccc-4ccc-8ccc-cccccccccccc.svg');
    RAISE EXCEPTION 'SVG extension should be rejected by avatars storage policy';
  EXCEPTION
    WHEN insufficient_privilege THEN NULL;
  END;

  -- 3. Authenticated User A can read & insert within own namespace
  RESET ROLE;
  PERFORM set_config('request.jwt.claims', json_build_object('sub', v_user_a::text, 'role', 'authenticated')::text, true);
  PERFORM set_config('request.jwt.claim.sub', v_user_a::text, true);
  EXECUTE 'SET LOCAL ROLE authenticated';

  SELECT count(*) INTO v_count
  FROM storage.objects
  WHERE bucket_id = 'avatars'
    AND name = v_user_a::text || '/aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa.webp';
  ASSERT v_count = 1, 'User A should read own avatar object';

  RESET ROLE;
END $$;

ROLLBACK;
