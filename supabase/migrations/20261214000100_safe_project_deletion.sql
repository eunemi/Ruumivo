-- Ruumivo Safe Empty-Project Deletion RPC Migration
-- Scope: Adds an atomic SECURITY INVOKER function preventing concurrent room inserts
-- from silently cascade-deleting or orphaning storage references during DELETE /api/v1/projects/{id}.

CREATE OR REPLACE FUNCTION public.delete_empty_project(p_project_id UUID)
RETURNS TEXT
LANGUAGE plpgsql
SECURITY INVOKER
SET search_path = ''
AS $$
DECLARE
  v_project_id UUID;
BEGIN
  IF p_project_id IS NULL THEN
    RETURN 'not_found';
  END IF;

  -- Exclusive FOR UPDATE row lock serializes against concurrent rooms(project_id) FK inserts
  -- (which require FOR KEY SHARE on the parent project row) inside the same transaction.
  SELECT id
    INTO v_project_id
  FROM public.projects
  WHERE id = p_project_id
    AND user_id = (SELECT auth.uid())
  FOR UPDATE;

  IF NOT FOUND THEN
    RETURN 'not_found';
  END IF;

  IF EXISTS (
    SELECT 1
    FROM public.rooms
    WHERE project_id = p_project_id
  ) THEN
    RETURN 'has_dependencies';
  END IF;

  DELETE FROM public.projects
  WHERE id = p_project_id
    AND user_id = (SELECT auth.uid());

  RETURN 'deleted';
END;
$$;

COMMENT ON FUNCTION public.delete_empty_project(UUID) IS
  'Atomically deletes a user-owned empty project inside one locked transaction; returns deleted, has_dependencies, or not_found.';

REVOKE ALL ON FUNCTION public.delete_empty_project(UUID) FROM PUBLIC, anon;
GRANT EXECUTE ON FUNCTION public.delete_empty_project(UUID) TO authenticated;
