-- Ruumivo PART 14.6 — Revision History, Undo/Redo, Branching & Restoration
-- Forward-only, minimal migration extending existing PART 14.1 tables cleanly.
-- Zero duplicate revision records or destructive deletes introduced.

-- 1. Extend revision navigation event types cleanly.
ALTER TABLE public.design_revision_events
  DROP CONSTRAINT IF EXISTS dre_event_type_valid,
  ADD CONSTRAINT dre_event_type_valid CHECK (
    event_type IN (
      'session_created',
      'edit_requested',
      'revision_created',
      'revision_selected',
      'revision_undone',
      'revision_redone',
      'revision_restored',
      'session_archived'
    )
  );

-- 2. Track active navigation path (parent_revision_id -> last_selected_child_revision_id)
--    for unambiguous Redo without creating duplicate revision rows.
ALTER TABLE public.customization_sessions
  ADD COLUMN IF NOT EXISTS last_navigation_child_map JSONB NOT NULL DEFAULT '{}'::jsonb;

ALTER TABLE public.customization_sessions
  DROP CONSTRAINT IF EXISTS cs_nav_child_map_object,
  ADD CONSTRAINT cs_nav_child_map_object CHECK (
    pg_catalog.jsonb_typeof(last_navigation_child_map) = 'object'
  );

-- 3. Transactional, OCC-guarded navigation RPC (`service_role` only).
CREATE OR REPLACE FUNCTION public.navigate_customization_session_revision(
  p_session_id UUID,
  p_actor_user_id UUID,
  p_target_revision_id UUID,
  p_expected_version INTEGER,
  p_event_type TEXT,
  p_nav_parent_id UUID DEFAULT NULL,
  p_nav_child_id UUID DEFAULT NULL
)
RETURNS TABLE (
  session_id UUID,
  current_revision_id UUID,
  version INTEGER,
  updated_at TIMESTAMPTZ
)
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = ''
AS $$
DECLARE
  v_session public.customization_sessions%ROWTYPE;
  v_rev public.design_revisions%ROWTYPE;
  v_nav_map JSONB;
BEGIN
  IF p_event_type NOT IN ('revision_undone', 'revision_redone', 'revision_restored', 'revision_selected') THEN
    RAISE EXCEPTION 'INVALID_NAVIGATION_EVENT_TYPE';
  END IF;

  SELECT * INTO v_session
  FROM public.customization_sessions
  WHERE id = p_session_id AND user_id = p_actor_user_id
  FOR UPDATE;

  IF NOT FOUND THEN
    RAISE EXCEPTION 'SESSION_NOT_FOUND';
  END IF;

  IF v_session.status <> 'active' THEN
    RAISE EXCEPTION 'SESSION_ARCHIVED';
  END IF;

  IF v_session.version <> p_expected_version THEN
    RAISE EXCEPTION 'SESSION_VERSION_CONFLICT';
  END IF;

  SELECT * INTO v_rev
  FROM public.design_revisions
  WHERE id = p_target_revision_id
    AND customization_session_id = p_session_id;

  IF NOT FOUND THEN
    RAISE EXCEPTION 'REVISION_NOT_FOUND';
  END IF;

  IF v_rev.revision_status <> 'available' THEN
    RAISE EXCEPTION 'REVISION_NOT_AVAILABLE';
  END IF;

  v_nav_map := COALESCE(v_session.last_navigation_child_map, '{}'::jsonb);
  IF p_nav_parent_id IS NOT NULL AND p_nav_child_id IS NOT NULL THEN
    v_nav_map := pg_catalog.jsonb_set(
      v_nav_map,
      ARRAY[p_nav_parent_id::text],
      pg_catalog.to_jsonb(p_nav_child_id::text),
      true
    );
  END IF;

  UPDATE public.customization_sessions
  SET current_revision_id = p_target_revision_id,
      last_navigation_child_map = v_nav_map,
      version = v_session.version + 1,
      updated_at = pg_catalog.now()
  WHERE id = p_session_id
  RETURNING id, customization_sessions.current_revision_id, customization_sessions.version, customization_sessions.updated_at
  INTO session_id, current_revision_id, version, updated_at;

  INSERT INTO public.design_revision_events (
    customization_session_id,
    revision_id,
    actor_user_id,
    event_type,
    metadata
  ) VALUES (
    p_session_id,
    p_target_revision_id,
    p_actor_user_id,
    p_event_type,
    pg_catalog.jsonb_build_object(
      'previous_revision_id', v_session.current_revision_id,
      'expected_version', p_expected_version
    )
  );

  RETURN NEXT;
END;
$$;

REVOKE ALL ON FUNCTION public.navigate_customization_session_revision(UUID, UUID, UUID, INTEGER, TEXT, UUID, UUID) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.navigate_customization_session_revision(UUID, UUID, UUID, INTEGER, TEXT, UUID, UUID) TO service_role;
