-- Ruumivo Room Customization Architecture & Database Foundation (PART 14.1)
-- Forward-only, non-destructive migration designed for PostgreSQL 15+ / Supabase.
--
-- Entities introduced (minimal, justified, zero duplication of AI usage / jobs / admin audit):
--   1. public.customization_sessions  (user editable workspace anchored to immutable base_design_id)
--   2. public.design_edit_requests    (validated, versioned edit instructions; execution disabled)
--   3. public.design_revisions        (immutable, branching DAG of generated design revisions)
--   4. public.design_revision_events  (append-only end-user revision lifecycle history)
--
-- Security & Integrity Guarantees:
--   - Additive composite UNIQUE targets on projects, rooms, and generated_designs.
--   - Cross-user, cross-project, cross-room, and cross-session references blocked by composite FKs + triggers.
--   - Revision cycles and destructive UPDATE/DELETE blocked by triggers.
--   - Optimistic concurrency control (`version`) on session current_revision switching & archival.
--   - Owner-scoped SELECT-only RLS for `authenticated`; zero `anon` / `PUBLIC` access.
--   - Zero public customization Storage buckets introduced (reuses private `generated-designs`).

-- ---------------------------------------------------------------------------
-- 0. Additive composite UNIQUE targets on existing tables
-- ---------------------------------------------------------------------------
ALTER TABLE public.projects
  DROP CONSTRAINT IF EXISTS uq_projects_id_user,
  ADD CONSTRAINT uq_projects_id_user UNIQUE (id, user_id);

ALTER TABLE public.rooms
  DROP CONSTRAINT IF EXISTS uq_rooms_id_project,
  ADD CONSTRAINT uq_rooms_id_project UNIQUE (id, project_id);

ALTER TABLE public.generated_designs
  DROP CONSTRAINT IF EXISTS uq_generated_designs_identity,
  ADD CONSTRAINT uq_generated_designs_identity UNIQUE (id, room_id, project_id, user_id);

-- ---------------------------------------------------------------------------
-- 1. `public.customization_sessions`
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS public.customization_sessions (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  user_id UUID NOT NULL REFERENCES auth.users(id) ON DELETE CASCADE,
  project_id UUID NOT NULL,
  room_id UUID NOT NULL,
  base_design_id UUID NOT NULL,
  current_revision_id UUID NULL,
  status TEXT NOT NULL DEFAULT 'active',
  version INTEGER NOT NULL DEFAULT 1,
  created_at TIMESTAMPTZ NOT NULL DEFAULT pg_catalog.now(),
  updated_at TIMESTAMPTZ NOT NULL DEFAULT pg_catalog.now(),
  archived_at TIMESTAMPTZ NULL,

  CONSTRAINT fk_cs_project_user
    FOREIGN KEY (project_id, user_id)
    REFERENCES public.projects (id, user_id)
    ON DELETE CASCADE,
  CONSTRAINT fk_cs_room_project
    FOREIGN KEY (room_id, project_id)
    REFERENCES public.rooms (id, project_id)
    ON DELETE CASCADE,
  CONSTRAINT fk_cs_base_design_identity
    FOREIGN KEY (base_design_id, room_id, project_id, user_id)
    REFERENCES public.generated_designs (id, room_id, project_id, user_id)
    ON DELETE RESTRICT,
  CONSTRAINT cs_status_valid CHECK (status IN ('active', 'archived')),
  CONSTRAINT cs_version_positive CHECK (version >= 1),
  CONSTRAINT cs_archived_consistency CHECK (
    (status = 'active' AND archived_at IS NULL)
    OR (status = 'archived' AND archived_at IS NOT NULL)
  ),
  CONSTRAINT uq_cs_id_user UNIQUE (id, user_id)
);

-- One active customization session per (user, base_design) for clean reuse.
CREATE UNIQUE INDEX IF NOT EXISTS uq_cs_active_user_base_design
  ON public.customization_sessions (user_id, base_design_id)
  WHERE status = 'active';

CREATE INDEX IF NOT EXISTS idx_cs_user_updated
  ON public.customization_sessions (user_id, updated_at DESC);

-- ---------------------------------------------------------------------------
-- 2. `public.design_edit_requests`
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS public.design_edit_requests (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  customization_session_id UUID NOT NULL REFERENCES public.customization_sessions(id) ON DELETE CASCADE,
  source_revision_id UUID NOT NULL,
  requested_by UUID NOT NULL REFERENCES auth.users(id) ON DELETE RESTRICT,
  operation_type TEXT NOT NULL,
  target_object_id UUID NULL REFERENCES public.recognized_furniture_objects(id) ON DELETE SET NULL,
  target_product_id UUID NULL REFERENCES public.furniture_products(id) ON DELETE SET NULL,
  target_variant_id UUID NULL,
  operation_parameters JSONB NOT NULL DEFAULT '{}'::jsonb,
  schema_version TEXT NOT NULL DEFAULT 'cust-op-v1.0.0',
  policy_version TEXT NOT NULL DEFAULT 'cust-policy-v1.0.0',
  idempotency_key TEXT NOT NULL,
  request_fingerprint TEXT NOT NULL,
  background_job_id UUID NULL REFERENCES public.background_jobs(id) ON DELETE SET NULL,
  ai_usage_record_id UUID NULL REFERENCES public.ai_usage_records(id) ON DELETE SET NULL,
  status TEXT NOT NULL DEFAULT 'pending_validation',
  created_at TIMESTAMPTZ NOT NULL DEFAULT pg_catalog.now(),
  started_at TIMESTAMPTZ NULL,
  completed_at TIMESTAMPTZ NULL,

  CONSTRAINT fk_der_variant_product
    FOREIGN KEY (target_variant_id, target_product_id)
    REFERENCES public.furniture_product_variants (id, product_id)
    ON DELETE SET NULL (target_variant_id),
  CONSTRAINT der_variant_requires_product CHECK (
    target_variant_id IS NULL OR target_product_id IS NOT NULL
  ),
  CONSTRAINT der_operation_type_valid CHECK (
    operation_type IN (
      'replace_furniture',
      'add_furniture',
      'remove_furniture',
      'change_color',
      'change_material',
      'change_finish',
      'adjust_furniture_placement',
      'adjust_decor'
    )
  ),
  CONSTRAINT der_params_object CHECK (pg_catalog.jsonb_typeof(operation_parameters) = 'object'),
  CONSTRAINT der_status_valid CHECK (
    status IN (
      'draft',
      'pending_validation',
      'queued',
      'processing',
      'succeeded',
      'failed',
      'cancelled',
      'rejected',
      'reconciliation_required'
    )
  ),
  CONSTRAINT der_idempotency_len CHECK (pg_catalog.char_length(idempotency_key) BETWEEN 8 AND 128),
  CONSTRAINT der_fingerprint_sha256 CHECK (request_fingerprint ~ '^[0-9a-f]{64}$'),
  CONSTRAINT uq_der_id_session UNIQUE (id, customization_session_id)
);

CREATE UNIQUE INDEX IF NOT EXISTS uq_der_user_idempotency
  ON public.design_edit_requests (requested_by, idempotency_key);

CREATE INDEX IF NOT EXISTS idx_der_session_created
  ON public.design_edit_requests (customization_session_id, created_at DESC);

-- ---------------------------------------------------------------------------
-- 3. `public.design_revisions` (immutable branching revision tree)
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS public.design_revisions (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  customization_session_id UUID NOT NULL REFERENCES public.customization_sessions(id) ON DELETE RESTRICT,
  parent_revision_id UUID NULL,
  generated_design_id UUID NOT NULL REFERENCES public.generated_designs(id) ON DELETE RESTRICT,
  edit_request_id UUID NULL,
  revision_number INTEGER NOT NULL,
  revision_status TEXT NOT NULL DEFAULT 'pending',
  is_initial_revision BOOLEAN NOT NULL DEFAULT false,
  recognition_state TEXT NOT NULL DEFAULT 'not_evaluated',
  created_by UUID NOT NULL REFERENCES auth.users(id) ON DELETE RESTRICT,
  created_at TIMESTAMPTZ NOT NULL DEFAULT pg_catalog.now(),

  CONSTRAINT dr_revision_number_pos CHECK (revision_number >= 1),
  CONSTRAINT dr_status_valid CHECK (
    revision_status IN ('pending', 'available', 'review_required', 'rejected', 'failed', 'archived')
  ),
  CONSTRAINT dr_recognition_state_valid CHECK (
    recognition_state IN ('not_evaluated', 'valid', 'invalidated', 'refresh_required')
  ),
  CONSTRAINT dr_initial_parent_consistency CHECK (
    (is_initial_revision = true AND parent_revision_id IS NULL AND edit_request_id IS NULL AND revision_number = 1)
    OR (is_initial_revision = false AND parent_revision_id IS NOT NULL)
  ),
  CONSTRAINT dr_no_self_parent CHECK (parent_revision_id IS NULL OR parent_revision_id <> id),
  CONSTRAINT uq_dr_id_session UNIQUE (id, customization_session_id),
  CONSTRAINT uq_dr_session_rev_num UNIQUE (customization_session_id, revision_number),
  CONSTRAINT fk_dr_parent_same_session
    FOREIGN KEY (parent_revision_id, customization_session_id)
    REFERENCES public.design_revisions (id, customization_session_id)
    ON DELETE RESTRICT,
  CONSTRAINT fk_dr_edit_same_session
    FOREIGN KEY (edit_request_id, customization_session_id)
    REFERENCES public.design_edit_requests (id, customization_session_id)
    ON DELETE RESTRICT
);

CREATE INDEX IF NOT EXISTS idx_dr_session_parent
  ON public.design_revisions (customization_session_id, parent_revision_id);

-- Link session current_revision_id strictly to a revision in the SAME session.
ALTER TABLE public.customization_sessions
  DROP CONSTRAINT IF EXISTS fk_cs_current_revision_same_session,
  ADD CONSTRAINT fk_cs_current_revision_same_session
    FOREIGN KEY (current_revision_id, id)
    REFERENCES public.design_revisions (id, customization_session_id)
    DEFERRABLE INITIALLY DEFERRED;

-- Link edit_request source_revision_id strictly to a revision in the SAME session.
ALTER TABLE public.design_edit_requests
  DROP CONSTRAINT IF EXISTS fk_der_source_revision_same_session,
  ADD CONSTRAINT fk_der_source_revision_same_session
    FOREIGN KEY (source_revision_id, customization_session_id)
    REFERENCES public.design_revisions (id, customization_session_id)
    ON DELETE RESTRICT;

-- ---------------------------------------------------------------------------
-- 4. `public.design_revision_events` (append-only user revision history)
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS public.design_revision_events (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  customization_session_id UUID NOT NULL REFERENCES public.customization_sessions(id) ON DELETE RESTRICT,
  revision_id UUID NULL,
  edit_request_id UUID NULL,
  actor_user_id UUID NOT NULL REFERENCES auth.users(id) ON DELETE RESTRICT,
  event_type TEXT NOT NULL,
  metadata JSONB NOT NULL DEFAULT '{}'::jsonb,
  created_at TIMESTAMPTZ NOT NULL DEFAULT pg_catalog.now(),

  CONSTRAINT fk_dre_rev_same_session
    FOREIGN KEY (revision_id, customization_session_id)
    REFERENCES public.design_revisions (id, customization_session_id)
    ON DELETE RESTRICT,
  CONSTRAINT fk_dre_edit_same_session
    FOREIGN KEY (edit_request_id, customization_session_id)
    REFERENCES public.design_edit_requests (id, customization_session_id)
    ON DELETE RESTRICT,
  CONSTRAINT dre_event_type_valid CHECK (
    event_type IN (
      'session_created',
      'edit_requested',
      'revision_created',
      'revision_selected',
      'session_archived'
    )
  ),
  CONSTRAINT dre_metadata_object CHECK (pg_catalog.jsonb_typeof(metadata) = 'object')
);

CREATE INDEX IF NOT EXISTS idx_dre_session_created
  ON public.design_revision_events (customization_session_id, created_at DESC);

-- ---------------------------------------------------------------------------
-- 5. Integrity, Immutability & Cycle-Prevention Triggers
-- ---------------------------------------------------------------------------
CREATE OR REPLACE FUNCTION public.guard_customization_session_immutable_fields()
RETURNS TRIGGER
LANGUAGE plpgsql
SET search_path = ''
AS $$
BEGIN
  IF TG_OP = 'UPDATE' THEN
    IF NEW.id IS DISTINCT FROM OLD.id
       OR NEW.user_id IS DISTINCT FROM OLD.user_id
       OR NEW.project_id IS DISTINCT FROM OLD.project_id
       OR NEW.room_id IS DISTINCT FROM OLD.room_id
       OR NEW.base_design_id IS DISTINCT FROM OLD.base_design_id
       OR NEW.created_at IS DISTINCT FROM OLD.created_at THEN
      RAISE EXCEPTION 'Customization session identity fields are immutable.'
        USING ERRCODE = '22023';
    END IF;
    NEW.updated_at := pg_catalog.now();
  END IF;
  RETURN NEW;
END;
$$;

DROP TRIGGER IF EXISTS trg_cs_immutable ON public.customization_sessions;
CREATE TRIGGER trg_cs_immutable
  BEFORE UPDATE ON public.customization_sessions
  FOR EACH ROW EXECUTE FUNCTION public.guard_customization_session_immutable_fields();

CREATE OR REPLACE FUNCTION public.guard_design_revision_integrity()
RETURNS TRIGGER
LANGUAGE plpgsql
SET search_path = ''
AS $$
DECLARE
  v_session_user UUID;
  v_session_proj UUID;
  v_session_room UUID;
  v_design_user UUID;
  v_design_proj UUID;
  v_design_room UUID;
  v_cursor UUID;
  v_hops INTEGER := 0;
BEGIN
  IF TG_OP = 'DELETE' THEN
    RAISE EXCEPTION 'Design revisions are immutable and cannot be deleted.'
      USING ERRCODE = '22023';
  END IF;

  IF TG_OP = 'UPDATE' THEN
    IF NEW.id IS DISTINCT FROM OLD.id
       OR NEW.customization_session_id IS DISTINCT FROM OLD.customization_session_id
       OR NEW.parent_revision_id IS DISTINCT FROM OLD.parent_revision_id
       OR NEW.generated_design_id IS DISTINCT FROM OLD.generated_design_id
       OR NEW.edit_request_id IS DISTINCT FROM OLD.edit_request_id
       OR NEW.revision_number IS DISTINCT FROM OLD.revision_number
       OR NEW.is_initial_revision IS DISTINCT FROM OLD.is_initial_revision
       OR NEW.created_by IS DISTINCT FROM OLD.created_by
       OR NEW.created_at IS DISTINCT FROM OLD.created_at THEN
      RAISE EXCEPTION 'Design revision lineage and design references are immutable.'
        USING ERRCODE = '22023';
    END IF;
    RETURN NEW;
  END IF;

  -- Verify generated_design belongs to exact same (user, project, room) as session.
  SELECT user_id, project_id, room_id
    INTO v_session_user, v_session_proj, v_session_room
    FROM public.customization_sessions
   WHERE id = NEW.customization_session_id;

  SELECT user_id, project_id, room_id
    INTO v_design_user, v_design_proj, v_design_room
    FROM public.generated_designs
   WHERE id = NEW.generated_design_id;

  IF v_design_user IS DISTINCT FROM v_session_user
     OR v_design_proj IS DISTINCT FROM v_session_proj
     OR v_design_room IS DISTINCT FROM v_session_room THEN
    RAISE EXCEPTION 'Revision generated_design must match customization session ownership and room.'
      USING ERRCODE = '23503';
  END IF;

  -- Bounded ancestor cycle detection.
  v_cursor := NEW.parent_revision_id;
  WHILE v_cursor IS NOT NULL LOOP
    IF v_cursor = NEW.id THEN
      RAISE EXCEPTION 'Cycle detected in design_revisions lineage.'
        USING ERRCODE = '22023';
    END IF;
    v_hops := v_hops + 1;
    IF v_hops > 200 THEN
      RAISE EXCEPTION 'Revision ancestry exceeds safety depth limit (200).'
        USING ERRCODE = '22023';
    END IF;
    SELECT parent_revision_id
      INTO v_cursor
      FROM public.design_revisions
     WHERE id = v_cursor
       AND customization_session_id = NEW.customization_session_id;
  END LOOP;

  RETURN NEW;
END;
$$;

DROP TRIGGER IF EXISTS trg_dr_integrity ON public.design_revisions;
CREATE TRIGGER trg_dr_integrity
  BEFORE INSERT OR UPDATE OR DELETE ON public.design_revisions
  FOR EACH ROW EXECUTE FUNCTION public.guard_design_revision_integrity();

CREATE OR REPLACE FUNCTION public.prevent_revision_event_mutation()
RETURNS TRIGGER
LANGUAGE plpgsql
SET search_path = ''
AS $$
BEGIN
  RAISE EXCEPTION 'design_revision_events is append-only.'
    USING ERRCODE = '22023';
END;
$$;

DROP TRIGGER IF EXISTS trg_dre_append_only ON public.design_revision_events;
CREATE TRIGGER trg_dre_append_only
  BEFORE UPDATE OR DELETE ON public.design_revision_events
  FOR EACH ROW EXECUTE FUNCTION public.prevent_revision_event_mutation();

-- ---------------------------------------------------------------------------
-- 6. Trusted Atomic RPCs (`service_role` only, `SET search_path = ''`)
-- ---------------------------------------------------------------------------
CREATE OR REPLACE FUNCTION public.create_customization_session_atomic(
  p_actor_user_id UUID,
  p_base_design_id UUID
)
RETURNS TABLE (session_id UUID, revision_id UUID, reused BOOLEAN)
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = ''
AS $$
DECLARE
  v_design RECORD;
  v_existing_session UUID;
  v_existing_rev UUID;
  v_new_session UUID;
  v_new_rev UUID;
BEGIN
  SELECT id, user_id, project_id, room_id, publication_status, deleted_at
    INTO v_design
    FROM public.generated_designs
   WHERE id = p_base_design_id
     AND user_id = p_actor_user_id;

  IF NOT FOUND OR v_design.deleted_at IS NOT NULL OR v_design.publication_status <> 'available' THEN
    RAISE EXCEPTION 'Base generated design is missing, unauthorized, or unavailable.'
      USING ERRCODE = '42501';
  END IF;

  PERFORM pg_catalog.pg_advisory_xact_lock(
    pg_catalog.hashtextextended(p_actor_user_id::text || ':' || p_base_design_id::text, 1401)
  );

  SELECT id, current_revision_id
    INTO v_existing_session, v_existing_rev
    FROM public.customization_sessions
   WHERE user_id = p_actor_user_id
     AND base_design_id = p_base_design_id
     AND status = 'active'
   LIMIT 1;

  IF FOUND THEN
    RETURN QUERY SELECT v_existing_session, v_existing_rev, true;
    RETURN;
  END IF;

  INSERT INTO public.customization_sessions (
    user_id, project_id, room_id, base_design_id, status, version
  ) VALUES (
    p_actor_user_id, v_design.project_id, v_design.room_id, v_design.id, 'active', 1
  ) RETURNING id INTO v_new_session;

  INSERT INTO public.design_revisions (
    customization_session_id, parent_revision_id, generated_design_id,
    edit_request_id, revision_number, revision_status, is_initial_revision,
    recognition_state, created_by
  ) VALUES (
    v_new_session, NULL, v_design.id, NULL, 1, 'available', true, 'not_evaluated', p_actor_user_id
  ) RETURNING id INTO v_new_rev;

  UPDATE public.customization_sessions
     SET current_revision_id = v_new_rev
   WHERE id = v_new_session;

  INSERT INTO public.design_revision_events (
    customization_session_id, revision_id, actor_user_id, event_type, metadata
  ) VALUES
    (v_new_session, v_new_rev, p_actor_user_id, 'session_created', jsonb_build_object('base_design_id', v_design.id)),
    (v_new_session, v_new_rev, p_actor_user_id, 'revision_created', jsonb_build_object('revision_number', 1, 'is_initial', true));

  RETURN QUERY SELECT v_new_session, v_new_rev, false;
END;
$$;

CREATE OR REPLACE FUNCTION public.select_customization_current_revision_atomic(
  p_actor_user_id UUID,
  p_session_id UUID,
  p_revision_id UUID,
  p_expected_version INTEGER
)
RETURNS INTEGER
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = ''
AS $$
DECLARE
  v_session RECORD;
  v_rev RECORD;
  v_new_version INTEGER;
BEGIN
  SELECT id, user_id, status, version
    INTO v_session
    FROM public.customization_sessions
   WHERE id = p_session_id
     AND user_id = p_actor_user_id
   FOR UPDATE;

  IF NOT FOUND THEN
    RAISE EXCEPTION 'Customization session not found.' USING ERRCODE = '42501';
  END IF;
  IF v_session.status <> 'active' THEN
    RAISE EXCEPTION 'Archived customization sessions cannot switch active revision.' USING ERRCODE = '22023';
  END IF;
  IF v_session.version <> p_expected_version THEN
    RAISE EXCEPTION 'Session version conflict; reload before switching revision.' USING ERRCODE = '40001';
  END IF;

  SELECT id, revision_status
    INTO v_rev
    FROM public.design_revisions
   WHERE id = p_revision_id
     AND customization_session_id = p_session_id;

  IF NOT FOUND THEN
    RAISE EXCEPTION 'Revision does not belong to this customization session.' USING ERRCODE = '23503';
  END IF;
  IF v_rev.revision_status <> 'available' THEN
    RAISE EXCEPTION 'Only available revisions can be selected as current.' USING ERRCODE = '22023';
  END IF;

  v_new_version := v_session.version + 1;
  UPDATE public.customization_sessions
     SET current_revision_id = p_revision_id,
         version = v_new_version
   WHERE id = p_session_id;

  INSERT INTO public.design_revision_events (
    customization_session_id, revision_id, actor_user_id, event_type, metadata
  ) VALUES (
    p_session_id, p_revision_id, p_actor_user_id, 'revision_selected',
    jsonb_build_object('previous_version', p_expected_version, 'new_version', v_new_version)
  );

  RETURN v_new_version;
END;
$$;

CREATE OR REPLACE FUNCTION public.archive_customization_session_atomic(
  p_actor_user_id UUID,
  p_session_id UUID,
  p_expected_version INTEGER
)
RETURNS INTEGER
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = ''
AS $$
DECLARE
  v_session RECORD;
  v_new_version INTEGER;
BEGIN
  SELECT id, user_id, status, version, current_revision_id
    INTO v_session
    FROM public.customization_sessions
   WHERE id = p_session_id
     AND user_id = p_actor_user_id
   FOR UPDATE;

  IF NOT FOUND THEN
    RAISE EXCEPTION 'Customization session not found.' USING ERRCODE = '42501';
  END IF;
  IF v_session.version <> p_expected_version THEN
    RAISE EXCEPTION 'Session version conflict; reload before archiving.' USING ERRCODE = '40001';
  END IF;
  IF v_session.status = 'archived' THEN
    RETURN v_session.version;
  END IF;

  v_new_version := v_session.version + 1;
  UPDATE public.customization_sessions
     SET status = 'archived',
         archived_at = pg_catalog.now(),
         version = v_new_version
   WHERE id = p_session_id;

  INSERT INTO public.design_revision_events (
    customization_session_id, revision_id, actor_user_id, event_type, metadata
  ) VALUES (
    p_session_id, v_session.current_revision_id, p_actor_user_id, 'session_archived',
    jsonb_build_object('new_version', v_new_version)
  );

  RETURN v_new_version;
END;
$$;

CREATE OR REPLACE FUNCTION public.create_design_revision_atomic(
  p_actor_user_id UUID,
  p_session_id UUID,
  p_parent_revision_id UUID,
  p_generated_design_id UUID,
  p_edit_request_id UUID,
  p_revision_status TEXT,
  p_advance_current_if_parent_matches BOOLEAN DEFAULT false
)
RETURNS TABLE (revision_id UUID, revision_number INTEGER, advanced_current BOOLEAN)
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = ''
AS $$
DECLARE
  v_session RECORD;
  v_next_num INTEGER;
  v_new_rev UUID;
  v_advanced BOOLEAN := false;
BEGIN
  PERFORM pg_catalog.pg_advisory_xact_lock(
    pg_catalog.hashtextextended(p_session_id::text, 1402)
  );

  SELECT id, user_id, current_revision_id, status, version
    INTO v_session
    FROM public.customization_sessions
   WHERE id = p_session_id
     AND user_id = p_actor_user_id
   FOR UPDATE;

  IF NOT FOUND THEN
    RAISE EXCEPTION 'Customization session not found.' USING ERRCODE = '42501';
  END IF;

  SELECT COALESCE(MAX(dr.revision_number), 0) + 1
    INTO v_next_num
    FROM public.design_revisions AS dr
   WHERE dr.customization_session_id = p_session_id;

  -- Edited revisions invalidate earlier object bounding boxes until re-analyzed.
  INSERT INTO public.design_revisions (
    customization_session_id, parent_revision_id, generated_design_id,
    edit_request_id, revision_number, revision_status, is_initial_revision,
    recognition_state, created_by
  ) VALUES (
    p_session_id, p_parent_revision_id, p_generated_design_id,
    p_edit_request_id, v_next_num, p_revision_status, false,
    'refresh_required', p_actor_user_id
  ) RETURNING id INTO v_new_rev;

  -- Preserve user's selected revision if they navigated away while an async edit ran.
  IF p_advance_current_if_parent_matches
     AND v_session.status = 'active'
     AND p_revision_status = 'available'
     AND v_session.current_revision_id = p_parent_revision_id THEN
    UPDATE public.customization_sessions
       SET current_revision_id = v_new_rev,
           version = v_session.version + 1
     WHERE id = p_session_id;
    v_advanced := true;
  END IF;

  INSERT INTO public.design_revision_events (
    customization_session_id, revision_id, edit_request_id, actor_user_id, event_type, metadata
  ) VALUES (
    p_session_id, v_new_rev, p_edit_request_id, p_actor_user_id, 'revision_created',
    jsonb_build_object('revision_number', v_next_num, 'advanced_current', v_advanced)
  );

  RETURN QUERY SELECT v_new_rev, v_next_num, v_advanced;
END;
$$;

-- ---------------------------------------------------------------------------
-- 7. Owner-Scoped Private RLS & Least-Privilege Grants
-- ---------------------------------------------------------------------------
ALTER TABLE public.customization_sessions ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.design_edit_requests ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.design_revisions ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.design_revision_events ENABLE ROW LEVEL SECURITY;

REVOKE ALL ON TABLE
  public.customization_sessions,
  public.design_edit_requests,
  public.design_revisions,
  public.design_revision_events
FROM PUBLIC, anon, authenticated;

GRANT SELECT ON TABLE
  public.customization_sessions,
  public.design_edit_requests,
  public.design_revisions,
  public.design_revision_events
TO authenticated;

GRANT ALL ON TABLE
  public.customization_sessions,
  public.design_edit_requests,
  public.design_revisions,
  public.design_revision_events
TO service_role;

REVOKE ALL ON FUNCTION public.guard_customization_session_immutable_fields() FROM PUBLIC, anon, authenticated;
REVOKE ALL ON FUNCTION public.guard_design_revision_integrity() FROM PUBLIC, anon, authenticated;
REVOKE ALL ON FUNCTION public.prevent_revision_event_mutation() FROM PUBLIC, anon, authenticated;
REVOKE ALL ON FUNCTION public.create_customization_session_atomic(UUID, UUID) FROM PUBLIC, anon, authenticated;
REVOKE ALL ON FUNCTION public.select_customization_current_revision_atomic(UUID, UUID, UUID, INTEGER) FROM PUBLIC, anon, authenticated;
REVOKE ALL ON FUNCTION public.archive_customization_session_atomic(UUID, UUID, INTEGER) FROM PUBLIC, anon, authenticated;
REVOKE ALL ON FUNCTION public.create_design_revision_atomic(UUID, UUID, UUID, UUID, UUID, TEXT, BOOLEAN) FROM PUBLIC, anon, authenticated;

GRANT EXECUTE ON FUNCTION public.create_customization_session_atomic(UUID, UUID) TO service_role;
GRANT EXECUTE ON FUNCTION public.select_customization_current_revision_atomic(UUID, UUID, UUID, INTEGER) TO service_role;
GRANT EXECUTE ON FUNCTION public.archive_customization_session_atomic(UUID, UUID, INTEGER) TO service_role;
GRANT EXECUTE ON FUNCTION public.create_design_revision_atomic(UUID, UUID, UUID, UUID, UUID, TEXT, BOOLEAN) TO service_role;

DROP POLICY IF EXISTS cs_select_own ON public.customization_sessions;
CREATE POLICY cs_select_own
  ON public.customization_sessions FOR SELECT TO authenticated
  USING (user_id = auth.uid());

DROP POLICY IF EXISTS der_select_own ON public.design_edit_requests;
CREATE POLICY der_select_own
  ON public.design_edit_requests FOR SELECT TO authenticated
  USING (
    EXISTS (
      SELECT 1 FROM public.customization_sessions AS s
       WHERE s.id = design_edit_requests.customization_session_id
         AND s.user_id = auth.uid()
    )
  );

DROP POLICY IF EXISTS dr_select_own ON public.design_revisions;
CREATE POLICY dr_select_own
  ON public.design_revisions FOR SELECT TO authenticated
  USING (
    EXISTS (
      SELECT 1 FROM public.customization_sessions AS s
       WHERE s.id = design_revisions.customization_session_id
         AND s.user_id = auth.uid()
    )
  );

DROP POLICY IF EXISTS dre_select_own ON public.design_revision_events;
CREATE POLICY dre_select_own
  ON public.design_revision_events FOR SELECT TO authenticated
  USING (
    EXISTS (
      SELECT 1 FROM public.customization_sessions AS s
       WHERE s.id = design_revision_events.customization_session_id
         AND s.user_id = auth.uid()
    )
  );
