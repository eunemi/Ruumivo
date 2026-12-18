-- Ruumivo Generated Designs Private Storage Bucket & Access-Control Migration (PART 12.7)
-- Scope:
--   1. Create/ensure private `generated-designs` bucket (`public = false`, 20 MB, image/jpeg|png|webp).
--   2. Enforce strict least-privilege RLS on `storage.objects` binding every object path
--      to `{user_id}/{project_id}/{room_id}/{generation_request_id}/{generated_design_id}.{ext}`,
--      authenticated ownership, non-deleted verified state, and publishable status.
--   3. Deny client INSERT/UPDATE/DELETE directly against `generated-designs`.
--   4. Protect Storage consistency on room deletion via `delete_eligible_room` & trigger guard.

-- ---------------------------------------------------------------------------
-- 1. Provision Private `generated-designs` Storage Bucket
-- ---------------------------------------------------------------------------
INSERT INTO storage.buckets (
  id,
  name,
  public,
  file_size_limit,
  allowed_mime_types
)
VALUES (
  'generated-designs',
  'generated-designs',
  false,
  20971520,
  ARRAY['image/jpeg', 'image/png', 'image/webp']
)
ON CONFLICT (id) DO UPDATE
SET public = false,
    file_size_limit = EXCLUDED.file_size_limit,
    allowed_mime_types = EXCLUDED.allowed_mime_types;

-- ---------------------------------------------------------------------------
-- 2. Strict Storage Object RLS (`SELECT`-only for Verified Owner Designs)
-- ---------------------------------------------------------------------------
-- No INSERT, UPDATE, or DELETE policy is created for `anon` or `authenticated` on
-- `generated-designs`. All generated image uploads and removals execute solely
-- via verified backend services using `service_role`.
DROP POLICY IF EXISTS generated_designs_storage_select_own ON storage.objects;

CREATE POLICY generated_designs_storage_select_own
  ON storage.objects
  FOR SELECT
  TO authenticated
  USING (
    bucket_id = 'generated-designs'
    AND pg_catalog.strpos(name, '..') = 0
    AND name ~* '^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}/[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}/[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}/[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}/[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\.(jpg|jpeg|png|webp)$'
    AND (storage.foldername(name))[1] = (SELECT auth.uid())::text
    AND EXISTS (
      SELECT 1
      FROM public.generated_designs AS gd
      JOIN public.design_generation_requests AS req
        ON req.id = gd.generation_request_id
      JOIN public.rooms AS r
        ON r.id = gd.room_id
      JOIN public.projects AS p
        ON p.id = gd.project_id
      WHERE gd.storage_path = name
        AND gd.user_id = (SELECT auth.uid())
        AND p.user_id = (SELECT auth.uid())
        AND r.project_id = p.id
        AND req.room_id = r.id
        AND gd.publication_status IN ('available', 'private_review')
        AND gd.deleted_at IS NULL
        AND gd.storage_verified_at IS NOT NULL
    )
  );

-- ---------------------------------------------------------------------------
-- 3. Protect Generated Storage Objects During Room Deletion
-- ---------------------------------------------------------------------------
CREATE OR REPLACE FUNCTION public.enforce_room_no_active_generated_storage_on_client_delete()
RETURNS TRIGGER
LANGUAGE plpgsql
SET search_path = ''
AS $$
BEGIN
  IF current_user IN ('anon', 'authenticated') THEN
    IF EXISTS (
      SELECT 1
      FROM public.generated_designs AS gd
      WHERE gd.room_id = OLD.id
        AND gd.deleted_at IS NULL
    ) OR EXISTS (
      SELECT 1
      FROM public.room_image_versions AS riv
      WHERE riv.room_id = OLD.id
        AND riv.deleted_at IS NULL
    ) THEN
      RAISE EXCEPTION 'Cannot delete room directly while private room or generated design objects remain active.'
        USING ERRCODE = '23514';
    END IF;
  END IF;
  RETURN OLD;
END;
$$;

CREATE TRIGGER trg_rooms_guard_active_ai_storage_delete
  BEFORE DELETE ON public.rooms
  FOR EACH ROW
  EXECUTE FUNCTION public.enforce_room_no_active_generated_storage_on_client_delete();

CREATE OR REPLACE FUNCTION public.delete_eligible_room(
  p_project_id UUID,
  p_room_id UUID
)
RETURNS TEXT
LANGUAGE plpgsql
SECURITY INVOKER
SET search_path = ''
AS $$
DECLARE
  v_project_status TEXT;
  v_original_image_path TEXT;
BEGIN
  IF p_project_id IS NULL OR p_room_id IS NULL THEN
    RETURN 'not_found';
  END IF;

  SELECT status
    INTO v_project_status
  FROM public.projects
  WHERE id = p_project_id
    AND user_id = (SELECT auth.uid())
  FOR SHARE;

  IF NOT FOUND THEN
    RETURN 'not_found';
  END IF;

  IF v_project_status = 'archived' THEN
    RETURN 'project_archived';
  END IF;

  SELECT r.original_image_path
    INTO v_original_image_path
  FROM public.rooms AS r
  WHERE r.id = p_room_id
    AND r.project_id = p_project_id
  FOR UPDATE;

  IF NOT FOUND THEN
    RETURN 'not_found';
  END IF;

  IF v_original_image_path IS NOT NULL
     OR EXISTS (
       SELECT 1
       FROM public.room_image_versions AS riv
       WHERE riv.room_id = p_room_id
         AND riv.deleted_at IS NULL
     )
     OR EXISTS (
       SELECT 1
       FROM public.generated_designs AS gd
       WHERE gd.room_id = p_room_id
         AND gd.deleted_at IS NULL
     )
  THEN
    RETURN 'has_dependencies';
  END IF;

  DELETE FROM public.rooms
  WHERE id = p_room_id
    AND project_id = p_project_id;

  RETURN 'deleted';
END;
$$;

COMMENT ON FUNCTION public.delete_eligible_room(UUID, UUID) IS
  'Atomically deletes a room without active uploaded photos or undeleted generated designs inside an owned non-archived project.';
