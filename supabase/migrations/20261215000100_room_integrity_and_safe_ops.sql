-- Ruumivo Room Lifecycle Integrity, Project-Lock Trigger & Safe Room Deletion Migration
-- Scope:
--   1. Enforce at the PostgreSQL layer that rooms cannot be reassigned across projects or
--      inserted/updated/deleted while the parent project is archived (including direct Supabase queries).
--   2. Provide atomic SECURITY INVOKER RPC `public.delete_eligible_room(UUID, UUID)` preventing
--      concurrent photo uploads or project archival during permanent room deletion.

CREATE OR REPLACE FUNCTION public.enforce_room_project_lifecycle()
RETURNS TRIGGER
LANGUAGE plpgsql
SET search_path = ''
AS $$
DECLARE
  v_project_id UUID;
  v_project_status TEXT;
BEGIN
  IF TG_OP = 'UPDATE' AND NEW.project_id IS DISTINCT FROM OLD.project_id THEN
    RAISE EXCEPTION 'Room parent project_id cannot be reassigned.'
      USING ERRCODE = '23514';
  END IF;

  v_project_id := CASE WHEN TG_OP = 'DELETE' THEN OLD.project_id ELSE NEW.project_id END;

  -- FOR SHARE serializes room mutations against concurrent project archival / restore updates.
  SELECT status
    INTO v_project_status
  FROM public.projects
  WHERE id = v_project_id
  FOR SHARE;

  IF FOUND AND v_project_status = 'archived' THEN
    RAISE EXCEPTION 'Archived project rooms cannot be modified until restored.'
      USING ERRCODE = '55000';
  END IF;

  RETURN CASE WHEN TG_OP = 'DELETE' THEN OLD ELSE NEW END;
END;
$$;

CREATE TRIGGER trg_rooms_enforce_project_lifecycle
  BEFORE INSERT OR UPDATE OR DELETE ON public.rooms
  FOR EACH ROW
  EXECUTE FUNCTION public.enforce_room_project_lifecycle();

COMMENT ON FUNCTION public.enforce_room_project_lifecycle() IS
  'Prevents cross-project room moves and blocks room writes while parent project status is archived.';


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

  -- Lock parent project FOR SHARE under caller RLS ownership first.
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

  -- Lock room row exclusively inside same transaction to serialize concurrent uploads/updates.
  SELECT r.original_image_path
    INTO v_original_image_path
  FROM public.rooms AS r
  WHERE r.id = p_room_id
    AND r.project_id = p_project_id
  FOR UPDATE;

  IF NOT FOUND THEN
    RETURN 'not_found';
  END IF;

  IF v_original_image_path IS NOT NULL THEN
    RETURN 'has_dependencies';
  END IF;

  DELETE FROM public.rooms
  WHERE id = p_room_id
    AND project_id = p_project_id;

  RETURN 'deleted';
END;
$$;

COMMENT ON FUNCTION public.delete_eligible_room(UUID, UUID) IS
  'Atomically deletes a room without uploaded images inside an active/draft owned project; returns deleted, has_dependencies, project_archived, or not_found.';

REVOKE ALL ON FUNCTION public.delete_eligible_room(UUID, UUID) FROM PUBLIC, anon;
GRANT EXECUTE ON FUNCTION public.delete_eligible_room(UUID, UUID) TO authenticated;
