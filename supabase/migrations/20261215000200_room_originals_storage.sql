-- Ruumivo Private Room Originals Storage Bucket, Policies & DB Trust-Boundary Hardening
-- Scope:
--   1. Create/align private `room-originals` bucket (15 MB cap, JPEG normalized uploads).
--   2. Restrict direct storage.objects access so anonymous users have no access,
--      authenticated users cannot bypass FastAPI image normalization via direct uploads/overwrites/deletes,
--      and authenticated SELECT (if ever queried) binds all 4 UUID segments + live room linkage.
--   3. Revoke direct UPDATE(original_image_path) on public.rooms from authenticated users
--      and prevent authenticated INSERTs from injecting arbitrary original_image_path values.
--   4. Provide atomic service_role-only CAS RPCs (`set_room_original_image_path`,
--      `clear_room_original_image_path`) used exclusively by verified FastAPI endpoints.

-- ---------------------------------------------------------------------------
-- 1. Create / Align Private `room-originals` Storage Bucket
-- ---------------------------------------------------------------------------
INSERT INTO storage.buckets (
  id,
  name,
  public,
  file_size_limit,
  allowed_mime_types
)
VALUES (
  'room-originals',
  'room-originals',
  false,
  15728640,
  ARRAY['image/jpeg']
)
ON CONFLICT (id) DO UPDATE SET
  public = EXCLUDED.public,
  file_size_limit = EXCLUDED.file_size_limit,
  allowed_mime_types = EXCLUDED.allowed_mime_types;

COMMENT ON COLUMN public.rooms.original_image_path IS
  'Private Supabase Storage object key inside room-originals ({user_id}/{project_id}/{room_id}/{uuid}.jpg); never an unrestricted public URL.';

-- ---------------------------------------------------------------------------
-- 2. Storage Object Policies (`storage.objects` for `room-originals`)
-- ---------------------------------------------------------------------------
-- Existing `avatars_*` policies on `storage.objects` remain completely untouched.
-- No INSERT, UPDATE, or DELETE policy is granted to `authenticated` or `anon` on
-- `room-originals` so direct client uploads cannot bypass EXIF stripping, decoding,
-- or concurrent replacement guards in FastAPI.

DROP POLICY IF EXISTS room_originals_select_own ON storage.objects;
DROP POLICY IF EXISTS room_originals_insert_own ON storage.objects;
DROP POLICY IF EXISTS room_originals_update_own ON storage.objects;
DROP POLICY IF EXISTS room_originals_delete_own ON storage.objects;

CREATE POLICY room_originals_select_own
  ON storage.objects
  FOR SELECT
  TO authenticated
  USING (
    bucket_id = 'room-originals'
    AND pg_catalog.strpos(name, '..') = 0
    AND name ~* '^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}/[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}/[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}/[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\.jpg$'
    AND (storage.foldername(name))[1] = (SELECT auth.uid())::text
    AND EXISTS (
      SELECT 1
      FROM public.projects AS p
      INNER JOIN public.rooms AS r ON r.project_id = p.id
      WHERE p.user_id = (SELECT auth.uid())
        AND p.id::text = (storage.foldername(name))[2]
        AND r.id::text = (storage.foldername(name))[3]
        AND r.original_image_path = name
    )
  );

-- ---------------------------------------------------------------------------
-- 3. Close Direct Data API `original_image_path` Tampering on `public.rooms`
-- ---------------------------------------------------------------------------
REVOKE UPDATE ON TABLE public.rooms FROM authenticated;
GRANT UPDATE (
  project_id,
  name,
  room_type,
  preferred_style_id,
  budget_min,
  budget_max,
  currency,
  design_notes
) ON TABLE public.rooms TO authenticated;

CREATE OR REPLACE FUNCTION public.enforce_room_image_path_trust_boundary()
RETURNS TRIGGER
LANGUAGE plpgsql
SET search_path = ''
AS $$
BEGIN
  -- Ordinary client roles cannot supply original_image_path on insert or mutate it directly;
  -- updates must flow exclusively through FastAPI -> service_role CAS RPCs.
  IF current_user IN ('anon', 'authenticated') THEN
    IF TG_OP = 'INSERT' AND NEW.original_image_path IS NOT NULL THEN
      RAISE EXCEPTION 'original_image_path cannot be set directly via client API.'
        USING ERRCODE = '42501';
    END IF;
    IF TG_OP = 'UPDATE' AND NEW.original_image_path IS DISTINCT FROM OLD.original_image_path THEN
      RAISE EXCEPTION 'original_image_path cannot be modified directly via client API.'
        USING ERRCODE = '42501';
    END IF;
  END IF;

  IF NEW.original_image_path IS NOT NULL
    AND NEW.original_image_path !~* '^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}/[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}/[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}/[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\.jpg$'
  THEN
    RAISE EXCEPTION 'original_image_path does not match required private room object format.'
      USING ERRCODE = '23514';
  END IF;

  RETURN NEW;
END;
$$;

CREATE TRIGGER trg_rooms_image_path_trust_boundary
  BEFORE INSERT OR UPDATE ON public.rooms
  FOR EACH ROW
  EXECUTE FUNCTION public.enforce_room_image_path_trust_boundary();

COMMENT ON FUNCTION public.enforce_room_image_path_trust_boundary() IS
  'Blocks ordinary client roles from forging original_image_path and validates canonical object key structure.';

-- ---------------------------------------------------------------------------
-- 4. Atomic Compare-and-Set Room Image Reference RPCs (`service_role` only)
-- ---------------------------------------------------------------------------
CREATE OR REPLACE FUNCTION public.set_room_original_image_path(
  p_user_id UUID,
  p_project_id UUID,
  p_room_id UUID,
  p_new_path TEXT,
  p_expected_old_path TEXT DEFAULT NULL
)
RETURNS JSONB
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = ''
AS $$
DECLARE
  v_project_status TEXT;
  v_current_path TEXT;
  v_updated_at TIMESTAMPTZ;
  v_expected_prefix TEXT;
BEGIN
  IF p_user_id IS NULL OR p_project_id IS NULL OR p_room_id IS NULL OR p_new_path IS NULL THEN
    RETURN jsonb_build_object('outcome', 'invalid_argument', 'previous_path', NULL, 'updated_at', NULL);
  END IF;

  v_expected_prefix := p_user_id::text || '/' || p_project_id::text || '/' || p_room_id::text || '/';
  IF pg_catalog.left(p_new_path, pg_catalog.char_length(v_expected_prefix)) <> v_expected_prefix
     OR pg_catalog.strpos(p_new_path, '..') > 0
     OR p_new_path !~* '^[0-9a-f-]{36}/[0-9a-f-]{36}/[0-9a-f-]{36}/[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\.jpg$'
  THEN
    RETURN jsonb_build_object('outcome', 'invalid_path', 'previous_path', NULL, 'updated_at', NULL);
  END IF;

  SELECT p.status
    INTO v_project_status
  FROM public.projects AS p
  WHERE p.id = p_project_id
    AND p.user_id = p_user_id
  FOR SHARE;

  IF NOT FOUND THEN
    RETURN jsonb_build_object('outcome', 'not_found', 'previous_path', NULL, 'updated_at', NULL);
  END IF;

  IF v_project_status = 'archived' THEN
    RETURN jsonb_build_object('outcome', 'project_archived', 'previous_path', NULL, 'updated_at', NULL);
  END IF;

  SELECT r.original_image_path
    INTO v_current_path
  FROM public.rooms AS r
  WHERE r.id = p_room_id
    AND r.project_id = p_project_id
  FOR UPDATE;

  IF NOT FOUND THEN
    RETURN jsonb_build_object('outcome', 'not_found', 'previous_path', NULL, 'updated_at', NULL);
  END IF;

  IF v_current_path IS DISTINCT FROM p_expected_old_path THEN
    RETURN jsonb_build_object('outcome', 'conflict', 'previous_path', v_current_path, 'updated_at', NULL);
  END IF;

  UPDATE public.rooms
  SET original_image_path = p_new_path
  WHERE id = p_room_id
    AND project_id = p_project_id
  RETURNING updated_at INTO v_updated_at;

  RETURN jsonb_build_object(
    'outcome', 'updated',
    'previous_path', v_current_path,
    'updated_at', v_updated_at
  );
END;
$$;

CREATE OR REPLACE FUNCTION public.clear_room_original_image_path(
  p_user_id UUID,
  p_project_id UUID,
  p_room_id UUID,
  p_expected_path TEXT DEFAULT NULL
)
RETURNS JSONB
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = ''
AS $$
DECLARE
  v_project_status TEXT;
  v_current_path TEXT;
  v_updated_at TIMESTAMPTZ;
BEGIN
  IF p_user_id IS NULL OR p_project_id IS NULL OR p_room_id IS NULL THEN
    RETURN jsonb_build_object('outcome', 'not_found', 'cleared_path', NULL, 'updated_at', NULL);
  END IF;

  SELECT p.status
    INTO v_project_status
  FROM public.projects AS p
  WHERE p.id = p_project_id
    AND p.user_id = p_user_id
  FOR SHARE;

  IF NOT FOUND THEN
    RETURN jsonb_build_object('outcome', 'not_found', 'cleared_path', NULL, 'updated_at', NULL);
  END IF;

  IF v_project_status = 'archived' THEN
    RETURN jsonb_build_object('outcome', 'project_archived', 'cleared_path', NULL, 'updated_at', NULL);
  END IF;

  SELECT r.original_image_path
    INTO v_current_path
  FROM public.rooms AS r
  WHERE r.id = p_room_id
    AND r.project_id = p_project_id
  FOR UPDATE;

  IF NOT FOUND THEN
    RETURN jsonb_build_object('outcome', 'not_found', 'cleared_path', NULL, 'updated_at', NULL);
  END IF;

  IF v_current_path IS NULL THEN
    RETURN jsonb_build_object('outcome', 'already_empty', 'cleared_path', NULL, 'updated_at', NULL);
  END IF;

  IF p_expected_path IS NOT NULL AND v_current_path IS DISTINCT FROM p_expected_path THEN
    RETURN jsonb_build_object('outcome', 'conflict', 'cleared_path', NULL, 'updated_at', NULL);
  END IF;

  UPDATE public.rooms
  SET original_image_path = NULL
  WHERE id = p_room_id
    AND project_id = p_project_id
  RETURNING updated_at INTO v_updated_at;

  RETURN jsonb_build_object(
    'outcome', 'cleared',
    'cleared_path', v_current_path,
    'updated_at', v_updated_at
  );
END;
$$;

REVOKE ALL ON FUNCTION public.set_room_original_image_path(UUID, UUID, UUID, TEXT, TEXT)
  FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.set_room_original_image_path(UUID, UUID, UUID, TEXT, TEXT)
  TO service_role;

REVOKE ALL ON FUNCTION public.clear_room_original_image_path(UUID, UUID, UUID, TEXT)
  FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.clear_room_original_image_path(UUID, UUID, UUID, TEXT)
  TO service_role;
