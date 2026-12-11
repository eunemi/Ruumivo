-- Ruumivo Private Avatar Storage Bucket & RLS Policies Migration
-- Scope: Provision a private `avatars` bucket restricted to JPEG, PNG, and WebP
-- images up to 5 MB, and enforce per-user path ownership via storage.objects RLS.
--
-- Object path contract:
--   {authenticated_user_id}/{uuid}.{jpg|png|webp}

-- ---------------------------------------------------------------------------
-- 1. Create or Align Private `avatars` Storage Bucket
-- ---------------------------------------------------------------------------
INSERT INTO storage.buckets (
  id,
  name,
  public,
  file_size_limit,
  allowed_mime_types
)
VALUES (
  'avatars',
  'avatars',
  false,
  5242880,
  ARRAY['image/jpeg', 'image/png', 'image/webp']
)
ON CONFLICT (id) DO UPDATE SET
  public = EXCLUDED.public,
  file_size_limit = EXCLUDED.file_size_limit,
  allowed_mime_types = EXCLUDED.allowed_mime_types;

-- ---------------------------------------------------------------------------
-- 2. Storage Object Ownership Policies (`storage.objects`)
-- ---------------------------------------------------------------------------
-- Note: Supabase manages RLS on `storage.objects`; policies below restrict all
-- reads, uploads, and deletions on `avatars` to authenticated owners only.
-- No UPDATE policy is granted because replacements write fresh collision-resistant
-- UUID object keys and clean up previous keys after database update succeeds.

DROP POLICY IF EXISTS avatars_select_own ON storage.objects;
DROP POLICY IF EXISTS avatars_insert_own ON storage.objects;
DROP POLICY IF EXISTS avatars_delete_own ON storage.objects;

CREATE POLICY avatars_select_own
  ON storage.objects
  FOR SELECT
  TO authenticated
  USING (
    bucket_id = 'avatars'
    AND (storage.foldername(name))[1] = (SELECT auth.uid())::text
    AND pg_catalog.strpos(name, '..') = 0
    AND name ~* '^[0-9a-f-]{36}/[0-9a-f-]{36}\.(jpg|png|webp)$'
  );

CREATE POLICY avatars_insert_own
  ON storage.objects
  FOR INSERT
  TO authenticated
  WITH CHECK (
    bucket_id = 'avatars'
    AND (storage.foldername(name))[1] = (SELECT auth.uid())::text
    AND pg_catalog.strpos(name, '..') = 0
    AND name ~* '^[0-9a-f-]{36}/[0-9a-f-]{36}\.(jpg|png|webp)$'
  );

CREATE POLICY avatars_delete_own
  ON storage.objects
  FOR DELETE
  TO authenticated
  USING (
    bucket_id = 'avatars'
    AND (storage.foldername(name))[1] = (SELECT auth.uid())::text
    AND pg_catalog.strpos(name, '..') = 0
    AND name ~* '^[0-9a-f-]{36}/[0-9a-f-]{36}\.(jpg|png|webp)$'
  );
