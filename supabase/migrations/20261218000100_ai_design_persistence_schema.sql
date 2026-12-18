-- Ruumivo Generated Design Persistence & Provenance Schema Migration (PART 12.7)
-- Scope:
--   1. public.room_image_versions: immutable source room photograph revisions integrated
--      safely with public.rooms.original_image_path and rooms.current_image_version_id.
--   2. public.room_analyses: immutable structured Vision AI room analysis snapshots.
--   3. public.design_generation_requests: immutable generation inputs, preferences,
--      prompt/style versions, idempotency keys, and optional background_jobs link.
--   4. public.generated_designs: metadata-only output records with strict storage path
--      binding, technical/geometry status tracking, and explicit publication lifecycle.
--   5. public.geometry_evaluations: versioned structural consistency evaluations synced
--      atomically back to generated_designs via authoritative_geometry_evaluation_id.
--   6. public.ai_usage_records: honest cost/usage telemetry separating estimated vs actual
--      costs, preserving missing provider counters as NULL, and deduplicating retries.
--   7. RLS policies (`SELECT`-only for authenticated owners; zero anon access) +
--      `service_role`-only SECURITY DEFINER RPCs with locked search_path.

-- ---------------------------------------------------------------------------
-- 1. Shared Security Helper: Recursive Secret / Credential / Binary Rejection
-- ---------------------------------------------------------------------------
CREATE OR REPLACE FUNCTION public.jsonb_has_disallowed_persistence_content(p_payload JSONB)
RETURNS BOOLEAN
LANGUAGE plpgsql
IMMUTABLE
SET search_path = ''
AS $$
DECLARE
  v_key TEXT;
  v_val JSONB;
  v_text TEXT;
  v_elem JSONB;
BEGIN
  IF p_payload IS NULL THEN
    RETURN false;
  END IF;

  CASE pg_catalog.jsonb_typeof(p_payload)
    WHEN 'object' THEN
      FOR v_key, v_val IN SELECT key, value FROM pg_catalog.jsonb_each(p_payload) LOOP
        IF pg_catalog.lower(v_key) IN (
          'signed_url',
          'signedurl',
          'access_token',
          'refresh_token',
          'id_token',
          'api_key',
          'apikey',
          'authorization',
          'service_role',
          'service_role_key',
          'supabase_secret_key',
          'private_key',
          'client_secret',
          'password',
          'secret_key',
          'raw_provider_response',
          'provider_raw_response',
          'raw_response',
          'image_bytes',
          'binary_data',
          'base64_image',
          'artifact_data'
        ) THEN
          RETURN true;
        END IF;

        IF public.jsonb_has_disallowed_persistence_content(v_val) THEN
          RETURN true;
        END IF;
      END LOOP;
    WHEN 'array' THEN
      FOR v_elem IN SELECT value FROM pg_catalog.jsonb_array_elements(p_payload) LOOP
        IF public.jsonb_has_disallowed_persistence_content(v_elem) THEN
          RETURN true;
        END IF;
      END LOOP;
    WHEN 'string' THEN
      v_text := pg_catalog.btrim(p_payload #>> '{}');
      IF v_text ~* '^data:image/'
         OR v_text ~* ';base64,'
         OR v_text ~* '^https?://.*\?(token|signature|x-amz-signature)='
      THEN
        RETURN true;
      END IF;
    ELSE
      NULL;
  END CASE;

  RETURN false;
END;
$$;

COMMENT ON FUNCTION public.jsonb_has_disallowed_persistence_content(JSONB) IS
  'Rejects credentials, signed URLs, raw provider payloads, and inline base64/data-URI image blobs inside JSONB columns.';

-- ---------------------------------------------------------------------------
-- 2. Table: public.room_image_versions
-- ---------------------------------------------------------------------------
CREATE TABLE public.room_image_versions (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  room_id UUID NOT NULL REFERENCES public.rooms(id) ON DELETE CASCADE,
  project_id UUID NOT NULL REFERENCES public.projects(id) ON DELETE CASCADE,
  user_id UUID NOT NULL REFERENCES auth.users(id) ON DELETE CASCADE,
  version_number INTEGER NOT NULL,
  storage_path TEXT NOT NULL,
  content_type TEXT NOT NULL DEFAULT 'image/jpeg',
  width INTEGER NULL,
  height INTEGER NULL,
  size_bytes BIGINT NULL,
  content_sha256 TEXT NULL,
  is_legacy_backfill BOOLEAN NOT NULL DEFAULT false,
  is_current BOOLEAN NOT NULL DEFAULT true,
  superseded_at TIMESTAMPTZ NULL,
  deleted_at TIMESTAMPTZ NULL,
  created_at TIMESTAMPTZ NOT NULL DEFAULT pg_catalog.now(),
  updated_at TIMESTAMPTZ NOT NULL DEFAULT pg_catalog.now(),

  CONSTRAINT room_image_versions_version_positive CHECK (version_number >= 1),
  CONSTRAINT room_image_versions_content_type_valid CHECK (
    content_type IN ('image/jpeg', 'image/png', 'image/webp')
  ),
  CONSTRAINT room_image_versions_path_valid CHECK (
    pg_catalog.char_length(pg_catalog.btrim(storage_path)) BETWEEN 1 AND 512
    AND pg_catalog.strpos(storage_path, '..') = 0
    AND pg_catalog.left(storage_path, 1) <> '/'
    AND storage_path !~* '^https?://'
    AND storage_path ~* (
      '^' || user_id::text || '/' || project_id::text || '/' || room_id::text
      || '/[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\.(jpg|jpeg|png|webp)$'
    )
  ),
  CONSTRAINT room_image_versions_sha256_valid CHECK (
    content_sha256 IS NULL OR content_sha256 ~ '^[0-9a-f]{64}$'
  ),
  CONSTRAINT room_image_versions_dimensions_valid CHECK (
    (width IS NULL AND height IS NULL)
    OR (width IS NOT NULL AND width > 0 AND height IS NOT NULL AND height > 0)
  ),
  CONSTRAINT room_image_versions_size_valid CHECK (
    size_bytes IS NULL OR size_bytes > 0
  ),
  CONSTRAINT room_image_versions_metadata_completeness CHECK (
    is_legacy_backfill = true
    OR (
      width IS NOT NULL
      AND height IS NOT NULL
      AND size_bytes IS NOT NULL
      AND content_sha256 IS NOT NULL
    )
  ),
  CONSTRAINT room_image_versions_lifecycle_valid CHECK (
    NOT (is_current = true AND deleted_at IS NOT NULL)
    AND (superseded_at IS NULL OR superseded_at >= created_at)
    AND (deleted_at IS NULL OR deleted_at >= created_at)
  ),
  CONSTRAINT uq_room_image_versions_room_ver UNIQUE (room_id, version_number),
  CONSTRAINT uq_room_image_versions_storage_path UNIQUE (storage_path),
  CONSTRAINT uq_room_image_versions_identity UNIQUE (id, room_id, project_id, user_id)
);

COMMENT ON TABLE public.room_image_versions IS
  'Immutable versioned room photograph metadata rows referenced by AI analyses and generation requests.';

CREATE INDEX idx_room_image_versions_room_created
  ON public.room_image_versions (room_id, version_number DESC);

CREATE INDEX idx_room_image_versions_user_created
  ON public.room_image_versions (user_id, created_at DESC);

CREATE UNIQUE INDEX uq_room_image_versions_one_current_per_room
  ON public.room_image_versions (room_id)
  WHERE is_current = true AND deleted_at IS NULL;

CREATE TRIGGER trg_room_image_versions_set_updated_at
  BEFORE UPDATE ON public.room_image_versions
  FOR EACH ROW
  EXECUTE FUNCTION public.set_updated_at();

CREATE OR REPLACE FUNCTION public.enforce_room_image_version_integrity()
RETURNS TRIGGER
LANGUAGE plpgsql
SET search_path = ''
AS $$
DECLARE
  v_room_project_id UUID;
  v_project_user_id UUID;
BEGIN
  IF TG_OP = 'UPDATE' THEN
    IF NEW.id IS DISTINCT FROM OLD.id
       OR NEW.room_id IS DISTINCT FROM OLD.room_id
       OR NEW.project_id IS DISTINCT FROM OLD.project_id
       OR NEW.user_id IS DISTINCT FROM OLD.user_id
       OR NEW.version_number IS DISTINCT FROM OLD.version_number
       OR NEW.storage_path IS DISTINCT FROM OLD.storage_path
       OR NEW.content_type IS DISTINCT FROM OLD.content_type
       OR NEW.width IS DISTINCT FROM OLD.width
       OR NEW.height IS DISTINCT FROM OLD.height
       OR NEW.size_bytes IS DISTINCT FROM OLD.size_bytes
       OR NEW.content_sha256 IS DISTINCT FROM OLD.content_sha256
       OR NEW.is_legacy_backfill IS DISTINCT FROM OLD.is_legacy_backfill
       OR NEW.created_at IS DISTINCT FROM OLD.created_at
    THEN
      RAISE EXCEPTION 'Immutable room_image_versions attributes cannot be modified.'
        USING ERRCODE = '42501';
    END IF;

    IF OLD.deleted_at IS NOT NULL AND NEW.deleted_at IS DISTINCT FROM OLD.deleted_at THEN
      RAISE EXCEPTION 'Deleted room_image_versions record cannot be undeleted or altered.'
        USING ERRCODE = '23514';
    END IF;
  END IF;

  SELECT r.project_id, p.user_id
    INTO v_room_project_id, v_project_user_id
  FROM public.rooms AS r
  JOIN public.projects AS p ON p.id = r.project_id
  WHERE r.id = NEW.room_id;

  IF NOT FOUND
     OR v_room_project_id IS DISTINCT FROM NEW.project_id
     OR v_project_user_id IS DISTINCT FROM NEW.user_id
  THEN
    RAISE EXCEPTION 'room_image_versions hierarchy mismatch across room, project, and user.'
      USING ERRCODE = '23503';
  END IF;

  RETURN NEW;
END;
$$;

CREATE TRIGGER trg_room_image_versions_integrity
  BEFORE INSERT OR UPDATE ON public.room_image_versions
  FOR EACH ROW
  EXECUTE FUNCTION public.enforce_room_image_version_integrity();

-- ---------------------------------------------------------------------------
-- 3. Integrate public.rooms.current_image_version_id & Trust Boundary
-- ---------------------------------------------------------------------------
ALTER TABLE public.rooms
  ADD COLUMN current_image_version_id UUID NULL
  REFERENCES public.room_image_versions(id) ON DELETE SET NULL;

CREATE INDEX idx_rooms_current_image_version_id
  ON public.rooms (current_image_version_id)
  WHERE current_image_version_id IS NOT NULL;

-- Permit internal non-client migration backfill without mutating archived rooms semantics.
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

  IF TG_OP = 'UPDATE'
     AND current_user NOT IN ('anon', 'authenticated')
     AND pg_catalog.current_setting('ruumivo.allow_archived_version_backfill', true) = 'on'
     AND NEW.name IS NOT DISTINCT FROM OLD.name
     AND NEW.room_type IS NOT DISTINCT FROM OLD.room_type
     AND NEW.original_image_path IS NOT DISTINCT FROM OLD.original_image_path
     AND NEW.preferred_style_id IS NOT DISTINCT FROM OLD.preferred_style_id
     AND NEW.budget_min IS NOT DISTINCT FROM OLD.budget_min
     AND NEW.budget_max IS NOT DISTINCT FROM OLD.budget_max
     AND NEW.currency IS NOT DISTINCT FROM OLD.currency
     AND NEW.design_notes IS NOT DISTINCT FROM OLD.design_notes
     AND NEW.created_at IS NOT DISTINCT FROM OLD.created_at
  THEN
    RETURN NEW;
  END IF;

  v_project_id := CASE WHEN TG_OP = 'DELETE' THEN OLD.project_id ELSE NEW.project_id END;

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

-- Extend rooms trust boundary so neither original_image_path nor current_image_version_id
-- can be directly modified by client roles and both remain strictly synchronized.
CREATE OR REPLACE FUNCTION public.enforce_room_image_path_trust_boundary()
RETURNS TRIGGER
LANGUAGE plpgsql
SET search_path = ''
AS $$
DECLARE
  v_ver_room_id UUID;
  v_ver_project_id UUID;
  v_ver_storage_path TEXT;
  v_ver_is_current BOOLEAN;
  v_ver_deleted_at TIMESTAMPTZ;
BEGIN
  IF current_user IN ('anon', 'authenticated') THEN
    IF TG_OP = 'INSERT' AND NEW.original_image_path IS NOT NULL THEN
      RAISE EXCEPTION 'original_image_path cannot be set directly via client API.'
        USING ERRCODE = '42501';
    END IF;
    IF TG_OP = 'INSERT' AND NEW.current_image_version_id IS NOT NULL THEN
      RAISE EXCEPTION 'current_image_version_id cannot be set directly via client API.'
        USING ERRCODE = '42501';
    END IF;
    IF TG_OP = 'UPDATE' AND NEW.original_image_path IS DISTINCT FROM OLD.original_image_path THEN
      RAISE EXCEPTION 'original_image_path cannot be modified directly via client API.'
        USING ERRCODE = '42501';
    END IF;
    IF TG_OP = 'UPDATE' AND NEW.current_image_version_id IS DISTINCT FROM OLD.current_image_version_id THEN
      RAISE EXCEPTION 'current_image_version_id cannot be modified directly via client API.'
        USING ERRCODE = '42501';
    END IF;
  END IF;

  IF NEW.original_image_path IS NOT NULL
    AND NEW.original_image_path !~* '^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}/[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}/[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}/[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\.jpg$'
  THEN
    RAISE EXCEPTION 'original_image_path does not match required private room object format.'
      USING ERRCODE = '23514';
  END IF;

  IF NEW.current_image_version_id IS NOT NULL THEN
    IF NEW.original_image_path IS NULL THEN
      RAISE EXCEPTION 'current_image_version_id requires non-null original_image_path.'
        USING ERRCODE = '23514';
    END IF;

    SELECT riv.room_id, riv.project_id, riv.storage_path, riv.is_current, riv.deleted_at
      INTO v_ver_room_id, v_ver_project_id, v_ver_storage_path, v_ver_is_current, v_ver_deleted_at
    FROM public.room_image_versions AS riv
    WHERE riv.id = NEW.current_image_version_id;

    IF NOT FOUND
       OR v_ver_room_id IS DISTINCT FROM NEW.id
       OR v_ver_project_id IS DISTINCT FROM NEW.project_id
       OR v_ver_storage_path IS DISTINCT FROM NEW.original_image_path
       OR v_ver_is_current IS NOT TRUE
       OR v_ver_deleted_at IS NOT NULL
    THEN
      RAISE EXCEPTION 'current_image_version_id must reference an active matching room_image_versions row.'
        USING ERRCODE = '23514';
    END IF;
  END IF;

  RETURN NEW;
END;
$$;

-- Safe non-fabricating backfill for existing valid canonical rooms.original_image_path rows.
DO $$
DECLARE
  v_row RECORD;
  v_version_id UUID;
BEGIN
  PERFORM pg_catalog.set_config('ruumivo.allow_archived_version_backfill', 'on', true);

  FOR v_row IN
    SELECT
      r.id AS room_id,
      r.project_id AS project_id,
      p.user_id AS user_id,
      r.original_image_path AS storage_path,
      r.created_at AS created_at
    FROM public.rooms AS r
    JOIN public.projects AS p ON p.id = r.project_id
    WHERE r.original_image_path IS NOT NULL
      AND r.current_image_version_id IS NULL
      AND pg_catalog.strpos(r.original_image_path, '..') = 0
      AND r.original_image_path ~* (
        '^' || p.user_id::text || '/' || r.project_id::text || '/' || r.id::text
        || '/[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\.jpg$'
      )
      AND NOT EXISTS (
        SELECT 1
        FROM public.room_image_versions AS existing
        WHERE existing.room_id = r.id
          AND existing.is_current = true
          AND existing.deleted_at IS NULL
      )
  LOOP
    INSERT INTO public.room_image_versions (
      room_id,
      project_id,
      user_id,
      version_number,
      storage_path,
      content_type,
      width,
      height,
      size_bytes,
      content_sha256,
      is_legacy_backfill,
      is_current,
      created_at,
      updated_at
    )
    VALUES (
      v_row.room_id,
      v_row.project_id,
      v_row.user_id,
      1,
      v_row.storage_path,
      'image/jpeg',
      NULL,
      NULL,
      NULL,
      NULL,
      true,
      true,
      v_row.created_at,
      pg_catalog.now()
    )
    ON CONFLICT (storage_path) DO NOTHING
    RETURNING id INTO v_version_id;

    IF v_version_id IS NOT NULL THEN
      UPDATE public.rooms
      SET current_image_version_id = v_version_id
      WHERE id = v_row.room_id
        AND current_image_version_id IS NULL
        AND original_image_path = v_row.storage_path;
    END IF;
  END LOOP;

  PERFORM pg_catalog.set_config('ruumivo.allow_archived_version_backfill', 'off', true);
END;
$$;

-- ---------------------------------------------------------------------------
-- 4. Table: public.room_analyses
-- ---------------------------------------------------------------------------
CREATE TABLE public.room_analyses (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  room_image_version_id UUID NOT NULL REFERENCES public.room_image_versions(id) ON DELETE CASCADE,
  room_id UUID NOT NULL REFERENCES public.rooms(id) ON DELETE CASCADE,
  user_id UUID NOT NULL REFERENCES auth.users(id) ON DELETE CASCADE,
  provider TEXT NOT NULL,
  model TEXT NOT NULL,
  schema_version TEXT NOT NULL,
  instruction_version TEXT NOT NULL,
  provider_request_id TEXT NULL,
  analysis_data JSONB NOT NULL,
  image_suitability TEXT NOT NULL,
  analysis_status TEXT NOT NULL,
  failure_code TEXT NULL,
  processing_duration_ms INTEGER NOT NULL,
  is_simulated BOOLEAN NOT NULL DEFAULT false,
  created_at TIMESTAMPTZ NOT NULL DEFAULT pg_catalog.now(),

  CONSTRAINT room_analyses_provider_len CHECK (pg_catalog.char_length(pg_catalog.btrim(provider)) BETWEEN 2 AND 80),
  CONSTRAINT room_analyses_model_len CHECK (pg_catalog.char_length(pg_catalog.btrim(model)) BETWEEN 2 AND 80),
  CONSTRAINT room_analyses_schema_ver_len CHECK (pg_catalog.char_length(pg_catalog.btrim(schema_version)) BETWEEN 1 AND 32),
  CONSTRAINT room_analyses_instruction_ver_len CHECK (pg_catalog.char_length(pg_catalog.btrim(instruction_version)) BETWEEN 1 AND 32),
  CONSTRAINT room_analyses_provider_req_len CHECK (
    provider_request_id IS NULL OR pg_catalog.char_length(pg_catalog.btrim(provider_request_id)) BETWEEN 1 AND 160
  ),
  CONSTRAINT room_analyses_suitability_valid CHECK (
    image_suitability IN ('suitable', 'limited', 'unsuitable', 'unknown')
  ),
  CONSTRAINT room_analyses_status_valid CHECK (
    analysis_status IN ('succeeded', 'failed', 'invalid_response')
  ),
  CONSTRAINT room_analyses_failure_code_valid CHECK (
    failure_code IS NULL OR pg_catalog.char_length(pg_catalog.btrim(failure_code)) BETWEEN 1 AND 80
  ),
  CONSTRAINT room_analyses_duration_non_negative CHECK (processing_duration_ms >= 0),
  CONSTRAINT room_analyses_data_safe_json CHECK (
    pg_catalog.jsonb_typeof(analysis_data) = 'object'
    AND pg_catalog.pg_column_size(analysis_data) <= 131072
    AND NOT public.jsonb_has_disallowed_persistence_content(analysis_data)
  )
);

COMMENT ON TABLE public.room_analyses IS
  'Immutable structured AI room understanding records tied to exact room_image_versions.';

CREATE INDEX idx_room_analyses_image_version_created
  ON public.room_analyses (room_image_version_id, created_at DESC);

CREATE INDEX idx_room_analyses_room_created
  ON public.room_analyses (room_id, created_at DESC);

CREATE INDEX idx_room_analyses_user_created
  ON public.room_analyses (user_id, created_at DESC);

CREATE OR REPLACE FUNCTION public.enforce_room_analysis_integrity()
RETURNS TRIGGER
LANGUAGE plpgsql
SET search_path = ''
AS $$
DECLARE
  v_riv_room_id UUID;
  v_riv_user_id UUID;
  v_riv_deleted_at TIMESTAMPTZ;
BEGIN
  IF TG_OP = 'UPDATE' THEN
    RAISE EXCEPTION 'room_analyses records are immutable and cannot be updated.'
      USING ERRCODE = '42501';
  END IF;

  SELECT riv.room_id, riv.user_id, riv.deleted_at
    INTO v_riv_room_id, v_riv_user_id, v_riv_deleted_at
  FROM public.room_image_versions AS riv
  WHERE riv.id = NEW.room_image_version_id;

  IF NOT FOUND
     OR v_riv_room_id IS DISTINCT FROM NEW.room_id
     OR v_riv_user_id IS DISTINCT FROM NEW.user_id
  THEN
    RAISE EXCEPTION 'room_analyses must match parent room_image_version room_id and user_id.'
      USING ERRCODE = '23503';
  END IF;

  IF v_riv_deleted_at IS NOT NULL THEN
    RAISE EXCEPTION 'Cannot persist room analysis against a deleted room_image_version.'
      USING ERRCODE = '23514';
  END IF;

  RETURN NEW;
END;
$$;

CREATE TRIGGER trg_room_analyses_integrity
  BEFORE INSERT OR UPDATE ON public.room_analyses
  FOR EACH ROW
  EXECUTE FUNCTION public.enforce_room_analysis_integrity();

-- ---------------------------------------------------------------------------
-- 5. Table: public.design_generation_requests
-- ---------------------------------------------------------------------------
CREATE TABLE public.design_generation_requests (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  user_id UUID NOT NULL REFERENCES auth.users(id) ON DELETE CASCADE,
  project_id UUID NOT NULL REFERENCES public.projects(id) ON DELETE CASCADE,
  room_id UUID NOT NULL REFERENCES public.rooms(id) ON DELETE CASCADE,
  room_image_version_id UUID NOT NULL REFERENCES public.room_image_versions(id) ON DELETE CASCADE,
  room_analysis_id UUID NULL REFERENCES public.room_analyses(id) ON DELETE CASCADE,
  background_job_id UUID NULL REFERENCES public.background_jobs(id) ON DELETE SET NULL,
  interior_style_id UUID NULL REFERENCES public.interior_styles(id) ON DELETE RESTRICT,
  provider TEXT NOT NULL,
  model TEXT NOT NULL,
  preference_snapshot JSONB NOT NULL,
  design_plan_snapshot JSONB NOT NULL,
  prompt_template_version TEXT NOT NULL,
  style_definition_version TEXT NOT NULL,
  prompt_package_schema_version TEXT NOT NULL,
  generation_policy_version TEXT NOT NULL,
  prompt_fingerprint TEXT NOT NULL,
  requested_output_count INTEGER NOT NULL,
  idempotency_key TEXT NULL,
  request_fingerprint TEXT NOT NULL,
  request_status TEXT NOT NULL DEFAULT 'created',
  provider_request_id TEXT NULL,
  is_simulated BOOLEAN NOT NULL DEFAULT false,
  created_at TIMESTAMPTZ NOT NULL DEFAULT pg_catalog.now(),
  updated_at TIMESTAMPTZ NOT NULL DEFAULT pg_catalog.now(),

  CONSTRAINT gen_req_provider_len CHECK (pg_catalog.char_length(pg_catalog.btrim(provider)) BETWEEN 2 AND 80),
  CONSTRAINT gen_req_model_len CHECK (pg_catalog.char_length(pg_catalog.btrim(model)) BETWEEN 2 AND 80),
  CONSTRAINT gen_req_prompt_tpl_ver CHECK (pg_catalog.char_length(pg_catalog.btrim(prompt_template_version)) BETWEEN 1 AND 32),
  CONSTRAINT gen_req_style_ver CHECK (pg_catalog.char_length(pg_catalog.btrim(style_definition_version)) BETWEEN 1 AND 32),
  CONSTRAINT gen_req_pkg_ver CHECK (pg_catalog.char_length(pg_catalog.btrim(prompt_package_schema_version)) BETWEEN 1 AND 32),
  CONSTRAINT gen_req_policy_ver CHECK (pg_catalog.char_length(pg_catalog.btrim(generation_policy_version)) BETWEEN 1 AND 32),
  CONSTRAINT gen_req_prompt_fp_hex CHECK (prompt_fingerprint ~ '^[0-9a-f]{64}$'),
  CONSTRAINT gen_req_output_count CHECK (requested_output_count BETWEEN 1 AND 3),
  CONSTRAINT gen_req_idempotency_len CHECK (
    idempotency_key IS NULL OR pg_catalog.char_length(pg_catalog.btrim(idempotency_key)) BETWEEN 4 AND 128
  ),
  CONSTRAINT gen_req_request_fp_hex CHECK (request_fingerprint ~ '^[0-9a-f]{64}$'),
  CONSTRAINT gen_req_status_valid CHECK (
    request_status IN ('created', 'generating', 'completed', 'partial', 'failed', 'cancelled')
  ),
  CONSTRAINT gen_req_provider_req_len CHECK (
    provider_request_id IS NULL OR pg_catalog.char_length(pg_catalog.btrim(provider_request_id)) BETWEEN 1 AND 160
  ),
  CONSTRAINT gen_req_pref_snapshot_safe CHECK (
    pg_catalog.jsonb_typeof(preference_snapshot) = 'object'
    AND pg_catalog.pg_column_size(preference_snapshot) <= 65536
    AND NOT public.jsonb_has_disallowed_persistence_content(preference_snapshot)
  ),
  CONSTRAINT gen_req_plan_snapshot_safe CHECK (
    pg_catalog.jsonb_typeof(design_plan_snapshot) = 'object'
    AND pg_catalog.pg_column_size(design_plan_snapshot) <= 131072
    AND NOT public.jsonb_has_disallowed_persistence_content(design_plan_snapshot)
  )
);

COMMENT ON TABLE public.design_generation_requests IS
  'Immutable generation parameter/preference snapshots with owner-scoped idempotency and provenance linkage.';

CREATE UNIQUE INDEX uq_design_generation_requests_user_idempotency
  ON public.design_generation_requests (user_id, idempotency_key)
  WHERE idempotency_key IS NOT NULL;

CREATE INDEX idx_design_generation_requests_room_created
  ON public.design_generation_requests (room_id, created_at DESC);

CREATE INDEX idx_design_generation_requests_user_created
  ON public.design_generation_requests (user_id, created_at DESC);

CREATE INDEX idx_design_generation_requests_job
  ON public.design_generation_requests (background_job_id)
  WHERE background_job_id IS NOT NULL;

CREATE TRIGGER trg_design_generation_requests_set_updated_at
  BEFORE UPDATE ON public.design_generation_requests
  FOR EACH ROW
  EXECUTE FUNCTION public.set_updated_at();

CREATE OR REPLACE FUNCTION public.enforce_generation_request_integrity()
RETURNS TRIGGER
LANGUAGE plpgsql
SET search_path = ''
AS $$
DECLARE
  v_riv_room_id UUID;
  v_riv_project_id UUID;
  v_riv_user_id UUID;
  v_riv_deleted_at TIMESTAMPTZ;
  v_ra_version_id UUID;
  v_ra_room_id UUID;
  v_ra_user_id UUID;
  v_ra_status TEXT;
  v_job_user_id UUID;
  v_job_project_id UUID;
  v_job_room_id UUID;
BEGIN
  IF TG_OP = 'UPDATE' THEN
    IF NEW.id IS DISTINCT FROM OLD.id
       OR NEW.user_id IS DISTINCT FROM OLD.user_id
       OR NEW.project_id IS DISTINCT FROM OLD.project_id
       OR NEW.room_id IS DISTINCT FROM OLD.room_id
       OR NEW.room_image_version_id IS DISTINCT FROM OLD.room_image_version_id
       OR NEW.room_analysis_id IS DISTINCT FROM OLD.room_analysis_id
       OR NEW.interior_style_id IS DISTINCT FROM OLD.interior_style_id
       OR NEW.provider IS DISTINCT FROM OLD.provider
       OR NEW.model IS DISTINCT FROM OLD.model
       OR NEW.preference_snapshot IS DISTINCT FROM OLD.preference_snapshot
       OR NEW.design_plan_snapshot IS DISTINCT FROM OLD.design_plan_snapshot
       OR NEW.prompt_template_version IS DISTINCT FROM OLD.prompt_template_version
       OR NEW.style_definition_version IS DISTINCT FROM OLD.style_definition_version
       OR NEW.prompt_package_schema_version IS DISTINCT FROM OLD.prompt_package_schema_version
       OR NEW.generation_policy_version IS DISTINCT FROM OLD.generation_policy_version
       OR NEW.prompt_fingerprint IS DISTINCT FROM OLD.prompt_fingerprint
       OR NEW.requested_output_count IS DISTINCT FROM OLD.requested_output_count
       OR NEW.idempotency_key IS DISTINCT FROM OLD.idempotency_key
       OR NEW.request_fingerprint IS DISTINCT FROM OLD.request_fingerprint
       OR NEW.is_simulated IS DISTINCT FROM OLD.is_simulated
       OR NEW.created_at IS DISTINCT FROM OLD.created_at
    THEN
      RAISE EXCEPTION 'Immutable design_generation_requests snapshot attributes cannot be modified.'
        USING ERRCODE = '42501';
    END IF;

    IF OLD.request_status IN ('completed', 'failed', 'cancelled')
       AND NEW.request_status IS DISTINCT FROM OLD.request_status
    THEN
      RAISE EXCEPTION 'Terminal generation request status (%) cannot transition to %.',
        OLD.request_status, NEW.request_status
        USING ERRCODE = '23514';
    END IF;

    IF OLD.background_job_id IS NOT NULL
       AND NEW.background_job_id IS DISTINCT FROM OLD.background_job_id
       AND NOT (NEW.background_job_id IS NULL)
    THEN
      RAISE EXCEPTION 'Linked background_job_id cannot be reassigned.'
        USING ERRCODE = '23514';
    END IF;

    RETURN NEW;
  END IF;

  SELECT riv.room_id, riv.project_id, riv.user_id, riv.deleted_at
    INTO v_riv_room_id, v_riv_project_id, v_riv_user_id, v_riv_deleted_at
  FROM public.room_image_versions AS riv
  WHERE riv.id = NEW.room_image_version_id;

  IF NOT FOUND
     OR v_riv_room_id IS DISTINCT FROM NEW.room_id
     OR v_riv_project_id IS DISTINCT FROM NEW.project_id
     OR v_riv_user_id IS DISTINCT FROM NEW.user_id
  THEN
    RAISE EXCEPTION 'design_generation_requests room_image_version_id hierarchy mismatch.'
      USING ERRCODE = '23503';
  END IF;

  IF v_riv_deleted_at IS NOT NULL THEN
    RAISE EXCEPTION 'Cannot create generation request against a deleted room_image_version.'
      USING ERRCODE = '23514';
  END IF;

  IF NEW.room_analysis_id IS NOT NULL THEN
    SELECT ra.room_image_version_id, ra.room_id, ra.user_id, ra.analysis_status
      INTO v_ra_version_id, v_ra_room_id, v_ra_user_id, v_ra_status
    FROM public.room_analyses AS ra
    WHERE ra.id = NEW.room_analysis_id;

    IF NOT FOUND
       OR v_ra_version_id IS DISTINCT FROM NEW.room_image_version_id
       OR v_ra_room_id IS DISTINCT FROM NEW.room_id
       OR v_ra_user_id IS DISTINCT FROM NEW.user_id
    THEN
      RAISE EXCEPTION 'room_analysis_id must belong to matching user, room, and room_image_version_id.'
        USING ERRCODE = '23503';
    END IF;

    IF v_ra_status <> 'succeeded' THEN
      RAISE EXCEPTION 'Cannot reference an unsuccessful room_analysis_id (%) in generation request.', v_ra_status
        USING ERRCODE = '23514';
    END IF;
  END IF;

  IF NEW.background_job_id IS NOT NULL THEN
    SELECT bj.user_id, bj.project_id, bj.room_id
      INTO v_job_user_id, v_job_project_id, v_job_room_id
    FROM public.background_jobs AS bj
    WHERE bj.id = NEW.background_job_id;

    IF NOT FOUND
       OR v_job_user_id IS DISTINCT FROM NEW.user_id
       OR (v_job_project_id IS NOT NULL AND v_job_project_id IS DISTINCT FROM NEW.project_id)
       OR (v_job_room_id IS NOT NULL AND v_job_room_id IS DISTINCT FROM NEW.room_id)
    THEN
      RAISE EXCEPTION 'background_job_id ownership or room/project scope mismatch.'
        USING ERRCODE = '23503';
    END IF;
  END IF;

  RETURN NEW;
END;
$$;

CREATE TRIGGER trg_design_generation_requests_integrity
  BEFORE INSERT OR UPDATE ON public.design_generation_requests
  FOR EACH ROW
  EXECUTE FUNCTION public.enforce_generation_request_integrity();

-- ---------------------------------------------------------------------------
-- 6. Table: public.generated_designs
-- ---------------------------------------------------------------------------
CREATE TABLE public.generated_designs (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  generation_request_id UUID NOT NULL REFERENCES public.design_generation_requests(id) ON DELETE CASCADE,
  user_id UUID NOT NULL REFERENCES auth.users(id) ON DELETE CASCADE,
  project_id UUID NOT NULL REFERENCES public.projects(id) ON DELETE CASCADE,
  room_id UUID NOT NULL REFERENCES public.rooms(id) ON DELETE CASCADE,
  room_image_version_id UUID NOT NULL REFERENCES public.room_image_versions(id) ON DELETE CASCADE,
  output_index INTEGER NOT NULL,
  storage_path TEXT NOT NULL,
  content_type TEXT NOT NULL,
  width INTEGER NOT NULL,
  height INTEGER NOT NULL,
  size_bytes BIGINT NOT NULL,
  content_sha256 TEXT NOT NULL,
  provider_output_id TEXT NULL,
  technical_validation_status TEXT NOT NULL DEFAULT 'pending',
  geometry_validation_status TEXT NOT NULL DEFAULT 'not_evaluated',
  authoritative_geometry_evaluation_id UUID NULL,
  publication_status TEXT NOT NULL DEFAULT 'pending_storage',
  is_saved BOOLEAN NOT NULL DEFAULT false,
  is_simulated BOOLEAN NOT NULL DEFAULT false,
  storage_verified_at TIMESTAMPTZ NULL,
  deleted_at TIMESTAMPTZ NULL,
  created_at TIMESTAMPTZ NOT NULL DEFAULT pg_catalog.now(),
  updated_at TIMESTAMPTZ NOT NULL DEFAULT pg_catalog.now(),

  CONSTRAINT gen_design_output_index_valid CHECK (output_index BETWEEN 0 AND 2),
  CONSTRAINT gen_design_storage_path_valid CHECK (
    pg_catalog.char_length(pg_catalog.btrim(storage_path)) BETWEEN 1 AND 512
    AND pg_catalog.strpos(storage_path, '..') = 0
    AND pg_catalog.left(storage_path, 1) <> '/'
    AND storage_path !~* '^https?://'
    AND storage_path ~* (
      '^' || user_id::text || '/' || project_id::text || '/' || room_id::text
      || '/' || generation_request_id::text || '/' || id::text || '\.(jpg|jpeg|png|webp)$'
    )
  ),
  CONSTRAINT gen_design_content_type_valid CHECK (
    content_type IN ('image/jpeg', 'image/png', 'image/webp')
  ),
  CONSTRAINT gen_design_dims_valid CHECK (width > 0 AND height > 0),
  CONSTRAINT gen_design_size_valid CHECK (size_bytes > 0),
  CONSTRAINT gen_design_sha256_valid CHECK (content_sha256 ~ '^[0-9a-f]{64}$'),
  CONSTRAINT gen_design_provider_output_len CHECK (
    provider_output_id IS NULL OR pg_catalog.char_length(pg_catalog.btrim(provider_output_id)) BETWEEN 1 AND 160
  ),
  CONSTRAINT gen_design_technical_status_valid CHECK (
    technical_validation_status IN (
      'pending',
      'passed',
      'passed_with_warnings',
      'failed',
      'requires_review',
      'not_evaluated'
    )
  ),
  CONSTRAINT gen_design_geometry_status_valid CHECK (
    geometry_validation_status IN ('not_evaluated', 'accepted', 'review_required', 'rejected')
  ),
  CONSTRAINT gen_design_publication_status_valid CHECK (
    publication_status IN (
      'pending_storage',
      'private_review',
      'available',
      'rejected',
      'deletion_pending',
      'deleted'
    )
  ),
  CONSTRAINT gen_design_deleted_consistency CHECK (
    (publication_status <> 'deleted' AND deleted_at IS NULL)
    OR (publication_status = 'deleted' AND deleted_at IS NOT NULL)
  ),
  CONSTRAINT gen_design_available_invariant CHECK (
    publication_status <> 'available'
    OR (
      technical_validation_status IN ('passed', 'passed_with_warnings')
      AND geometry_validation_status <> 'rejected'
      AND storage_verified_at IS NOT NULL
      AND deleted_at IS NULL
    )
  ),
  CONSTRAINT gen_design_saved_invariant CHECK (
    NOT (is_saved = true AND publication_status NOT IN ('available', 'private_review'))
  ),
  CONSTRAINT uq_generated_designs_request_output UNIQUE (generation_request_id, output_index),
  CONSTRAINT uq_generated_designs_storage_path UNIQUE (storage_path)
);

COMMENT ON TABLE public.generated_designs IS
  'Generated interior design output records containing private object keys and lifecycle flags only (no binary blobs or signed URLs).';

CREATE INDEX idx_generated_designs_room_pub_created
  ON public.generated_designs (room_id, publication_status, created_at DESC);

CREATE INDEX idx_generated_designs_user_created
  ON public.generated_designs (user_id, created_at DESC);

CREATE INDEX idx_generated_designs_user_saved
  ON public.generated_designs (user_id, created_at DESC)
  WHERE is_saved = true AND deleted_at IS NULL;

CREATE INDEX idx_generated_designs_reconcile_status
  ON public.generated_designs (publication_status, created_at)
  WHERE publication_status IN ('pending_storage', 'deletion_pending');

CREATE TRIGGER trg_generated_designs_set_updated_at
  BEFORE UPDATE ON public.generated_designs
  FOR EACH ROW
  EXECUTE FUNCTION public.set_updated_at();

-- ---------------------------------------------------------------------------
-- 7. Table: public.geometry_evaluations & Authoritative Sync
-- ---------------------------------------------------------------------------
CREATE TABLE public.geometry_evaluations (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  generated_design_id UUID NOT NULL REFERENCES public.generated_designs(id) ON DELETE CASCADE,
  user_id UUID NOT NULL REFERENCES auth.users(id) ON DELETE CASCADE,
  schema_version TEXT NOT NULL,
  evaluation_policy_version TEXT NOT NULL,
  evaluation_method TEXT NOT NULL,
  acceptance_status TEXT NOT NULL,
  provider TEXT NULL,
  model TEXT NULL,
  provider_request_id TEXT NULL,
  evaluation_data JSONB NOT NULL,
  processing_duration_ms INTEGER NOT NULL,
  is_simulated BOOLEAN NOT NULL DEFAULT false,
  created_at TIMESTAMPTZ NOT NULL DEFAULT pg_catalog.now(),

  CONSTRAINT geom_eval_schema_ver CHECK (pg_catalog.char_length(pg_catalog.btrim(schema_version)) BETWEEN 1 AND 32),
  CONSTRAINT geom_eval_policy_ver CHECK (pg_catalog.char_length(pg_catalog.btrim(evaluation_policy_version)) BETWEEN 1 AND 32),
  CONSTRAINT geom_eval_method_valid CHECK (
    evaluation_method IN (
      'deterministic_structured_comparison',
      'multimodal_paired_comparison',
      'technical_only',
      'manual_review',
      'synthetic_fixture',
      'not_evaluated'
    )
  ),
  CONSTRAINT geom_eval_acceptance_valid CHECK (
    acceptance_status IN ('accepted', 'review_required', 'rejected', 'not_evaluated')
  ),
  CONSTRAINT geom_eval_provider_len CHECK (
    provider IS NULL OR pg_catalog.char_length(pg_catalog.btrim(provider)) BETWEEN 2 AND 80
  ),
  CONSTRAINT geom_eval_model_len CHECK (
    model IS NULL OR pg_catalog.char_length(pg_catalog.btrim(model)) BETWEEN 2 AND 80
  ),
  CONSTRAINT geom_eval_provider_req_len CHECK (
    provider_request_id IS NULL OR pg_catalog.char_length(pg_catalog.btrim(provider_request_id)) BETWEEN 1 AND 160
  ),
  CONSTRAINT geom_eval_duration_non_negative CHECK (processing_duration_ms >= 0),
  CONSTRAINT geom_eval_data_safe CHECK (
    pg_catalog.jsonb_typeof(evaluation_data) = 'object'
    AND pg_catalog.pg_column_size(evaluation_data) <= 131072
    AND NOT public.jsonb_has_disallowed_persistence_content(evaluation_data)
  )
);

COMMENT ON TABLE public.geometry_evaluations IS
  'Immutable versioned structural consistency evaluation records bound to generated_designs.';

CREATE INDEX idx_geometry_evaluations_design_created
  ON public.geometry_evaluations (generated_design_id, created_at DESC);

CREATE INDEX idx_geometry_evaluations_user_created
  ON public.geometry_evaluations (user_id, created_at DESC);

ALTER TABLE public.generated_designs
  ADD CONSTRAINT fk_generated_designs_authoritative_eval
  FOREIGN KEY (authoritative_geometry_evaluation_id)
  REFERENCES public.geometry_evaluations(id)
  ON DELETE SET NULL
  DEFERRABLE INITIALLY DEFERRED;

CREATE OR REPLACE FUNCTION public.enforce_generated_design_integrity()
RETURNS TRIGGER
LANGUAGE plpgsql
SET search_path = ''
AS $$
DECLARE
  v_req_user_id UUID;
  v_req_project_id UUID;
  v_req_room_id UUID;
  v_req_version_id UUID;
  v_req_output_count INTEGER;
  v_eval_design_id UUID;
  v_eval_user_id UUID;
  v_eval_acceptance TEXT;
BEGIN
  IF TG_OP = 'UPDATE' THEN
    IF NEW.id IS DISTINCT FROM OLD.id
       OR NEW.generation_request_id IS DISTINCT FROM OLD.generation_request_id
       OR NEW.user_id IS DISTINCT FROM OLD.user_id
       OR NEW.project_id IS DISTINCT FROM OLD.project_id
       OR NEW.room_id IS DISTINCT FROM OLD.room_id
       OR NEW.room_image_version_id IS DISTINCT FROM OLD.room_image_version_id
       OR NEW.output_index IS DISTINCT FROM OLD.output_index
       OR NEW.storage_path IS DISTINCT FROM OLD.storage_path
       OR NEW.content_type IS DISTINCT FROM OLD.content_type
       OR NEW.width IS DISTINCT FROM OLD.width
       OR NEW.height IS DISTINCT FROM OLD.height
       OR NEW.size_bytes IS DISTINCT FROM OLD.size_bytes
       OR NEW.content_sha256 IS DISTINCT FROM OLD.content_sha256
       OR NEW.is_simulated IS DISTINCT FROM OLD.is_simulated
       OR NEW.created_at IS DISTINCT FROM OLD.created_at
    THEN
      RAISE EXCEPTION 'Immutable generated_designs artifact attributes cannot be modified.'
        USING ERRCODE = '42501';
    END IF;

    IF OLD.publication_status = 'deleted' AND NEW.publication_status IS DISTINCT FROM 'deleted' THEN
      RAISE EXCEPTION 'Deleted generated design cannot transition back to %.', NEW.publication_status
        USING ERRCODE = '23514';
    END IF;

    IF OLD.publication_status = 'deletion_pending'
       AND NEW.publication_status NOT IN ('deletion_pending', 'deleted')
    THEN
      RAISE EXCEPTION 'deletion_pending design can only complete transition to deleted.'
        USING ERRCODE = '23514';
    END IF;

    IF OLD.publication_status = 'rejected'
       AND NEW.publication_status NOT IN ('rejected', 'deletion_pending', 'deleted')
    THEN
      RAISE EXCEPTION 'Rejected generated design cannot be published directly to %.', NEW.publication_status
        USING ERRCODE = '23514';
    END IF;

    IF OLD.geometry_validation_status = 'rejected'
       AND NEW.publication_status NOT IN ('rejected', 'deletion_pending', 'deleted')
    THEN
      RAISE EXCEPTION 'Geometry-rejected design cannot transition to %.', NEW.publication_status
        USING ERRCODE = '23514';
    END IF;
  END IF;

  SELECT req.user_id, req.project_id, req.room_id, req.room_image_version_id, req.requested_output_count
    INTO v_req_user_id, v_req_project_id, v_req_room_id, v_req_version_id, v_req_output_count
  FROM public.design_generation_requests AS req
  WHERE req.id = NEW.generation_request_id;

  IF NOT FOUND
     OR v_req_user_id IS DISTINCT FROM NEW.user_id
     OR v_req_project_id IS DISTINCT FROM NEW.project_id
     OR v_req_room_id IS DISTINCT FROM NEW.room_id
     OR v_req_version_id IS DISTINCT FROM NEW.room_image_version_id
  THEN
    RAISE EXCEPTION 'generated_designs lineage must match parent design_generation_requests row.'
      USING ERRCODE = '23503';
  END IF;

  IF NEW.output_index >= v_req_output_count THEN
    RAISE EXCEPTION 'generated_designs output_index (%) exceeds requested_output_count (%).',
      NEW.output_index, v_req_output_count
      USING ERRCODE = '23514';
  END IF;

  IF NEW.authoritative_geometry_evaluation_id IS NOT NULL THEN
    SELECT ge.generated_design_id, ge.user_id, ge.acceptance_status
      INTO v_eval_design_id, v_eval_user_id, v_eval_acceptance
    FROM public.geometry_evaluations AS ge
    WHERE ge.id = NEW.authoritative_geometry_evaluation_id;

    IF NOT FOUND
       OR v_eval_design_id IS DISTINCT FROM NEW.id
       OR v_eval_user_id IS DISTINCT FROM NEW.user_id
       OR v_eval_acceptance IS DISTINCT FROM NEW.geometry_validation_status
    THEN
      RAISE EXCEPTION 'authoritative_geometry_evaluation_id must reference matching evaluation status for this design.'
        USING ERRCODE = '23514';
    END IF;
  END IF;

  RETURN NEW;
END;
$$;

CREATE TRIGGER trg_generated_designs_integrity
  BEFORE INSERT OR UPDATE ON public.generated_designs
  FOR EACH ROW
  EXECUTE FUNCTION public.enforce_generated_design_integrity();

CREATE OR REPLACE FUNCTION public.enforce_geometry_evaluation_integrity()
RETURNS TRIGGER
LANGUAGE plpgsql
SET search_path = ''
AS $$
DECLARE
  v_design_user_id UUID;
  v_design_deleted_at TIMESTAMPTZ;
BEGIN
  IF TG_OP = 'UPDATE' THEN
    RAISE EXCEPTION 'geometry_evaluations records are immutable and cannot be updated.'
      USING ERRCODE = '42501';
  END IF;

  SELECT gd.user_id, gd.deleted_at
    INTO v_design_user_id, v_design_deleted_at
  FROM public.generated_designs AS gd
  WHERE gd.id = NEW.generated_design_id;

  IF NOT FOUND OR v_design_user_id IS DISTINCT FROM NEW.user_id THEN
    RAISE EXCEPTION 'geometry_evaluations must belong to matching generated_designs owner.'
      USING ERRCODE = '23503';
  END IF;

  IF v_design_deleted_at IS NOT NULL THEN
    RAISE EXCEPTION 'Cannot append geometry evaluation to deleted generated_design.'
      USING ERRCODE = '23514';
  END IF;

  RETURN NEW;
END;
$$;

CREATE TRIGGER trg_geometry_evaluations_integrity
  BEFORE INSERT OR UPDATE ON public.geometry_evaluations
  FOR EACH ROW
  EXECUTE FUNCTION public.enforce_geometry_evaluation_integrity();

-- ---------------------------------------------------------------------------
-- 8. Table: public.ai_usage_records
-- ---------------------------------------------------------------------------
CREATE TABLE public.ai_usage_records (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  user_id UUID NOT NULL REFERENCES auth.users(id) ON DELETE CASCADE,
  generation_request_id UUID NULL REFERENCES public.design_generation_requests(id) ON DELETE SET NULL,
  room_analysis_id UUID NULL REFERENCES public.room_analyses(id) ON DELETE SET NULL,
  geometry_evaluation_id UUID NULL REFERENCES public.geometry_evaluations(id) ON DELETE SET NULL,
  operation_id UUID NOT NULL,
  attempt_number INTEGER NOT NULL DEFAULT 1,
  operation_type TEXT NOT NULL,
  provider TEXT NOT NULL,
  model TEXT NOT NULL,
  provider_request_id TEXT NULL,
  operation_status TEXT NOT NULL,
  usage_data JSONB NOT NULL DEFAULT '{}'::jsonb,
  estimated_cost NUMERIC(12, 6) NULL,
  actual_cost NUMERIC(12, 6) NULL,
  billing_currency TEXT NOT NULL DEFAULT 'USD',
  pricing_reference_version TEXT NULL,
  processing_duration_ms INTEGER NOT NULL DEFAULT 0,
  is_simulated BOOLEAN NOT NULL DEFAULT false,
  created_at TIMESTAMPTZ NOT NULL DEFAULT pg_catalog.now(),

  CONSTRAINT ai_usage_attempt_positive CHECK (attempt_number >= 1),
  CONSTRAINT ai_usage_operation_type_valid CHECK (
    operation_type IN ('room_analysis', 'image_generation', 'geometry_evaluation')
  ),
  CONSTRAINT ai_usage_provider_len CHECK (pg_catalog.char_length(pg_catalog.btrim(provider)) BETWEEN 2 AND 80),
  CONSTRAINT ai_usage_model_len CHECK (pg_catalog.char_length(pg_catalog.btrim(model)) BETWEEN 2 AND 80),
  CONSTRAINT ai_usage_provider_req_len CHECK (
    provider_request_id IS NULL OR pg_catalog.char_length(pg_catalog.btrim(provider_request_id)) BETWEEN 1 AND 160
  ),
  CONSTRAINT ai_usage_status_valid CHECK (
    operation_status IN ('succeeded', 'failed', 'uncertain', 'cancelled')
  ),
  CONSTRAINT ai_usage_estimated_cost_non_neg CHECK (estimated_cost IS NULL OR estimated_cost >= 0),
  CONSTRAINT ai_usage_actual_cost_non_neg CHECK (actual_cost IS NULL OR actual_cost >= 0),
  CONSTRAINT ai_usage_currency_valid CHECK (
    pg_catalog.char_length(billing_currency) BETWEEN 3 AND 10
    AND billing_currency ~ '^[A-Z]{3,10}$'
  ),
  CONSTRAINT ai_usage_pricing_ref_len CHECK (
    pricing_reference_version IS NULL OR pg_catalog.char_length(pg_catalog.btrim(pricing_reference_version)) BETWEEN 1 AND 64
  ),
  CONSTRAINT ai_usage_duration_non_negative CHECK (processing_duration_ms >= 0),
  CONSTRAINT ai_usage_data_safe CHECK (
    pg_catalog.jsonb_typeof(usage_data) = 'object'
    AND pg_catalog.pg_column_size(usage_data) <= 32768
    AND NOT public.jsonb_has_disallowed_persistence_content(usage_data)
  ),
  CONSTRAINT uq_ai_usage_operation_attempt UNIQUE (operation_id, attempt_number)
);

COMMENT ON TABLE public.ai_usage_records IS
  'Deduplicated AI cost and token telemetry covering succeeded, failed, and uncertain operations without fabricating zero metrics.';

CREATE INDEX idx_ai_usage_records_user_created
  ON public.ai_usage_records (user_id, created_at DESC);

CREATE INDEX idx_ai_usage_records_gen_req
  ON public.ai_usage_records (generation_request_id)
  WHERE generation_request_id IS NOT NULL;

CREATE INDEX idx_ai_usage_records_analysis
  ON public.ai_usage_records (room_analysis_id)
  WHERE room_analysis_id IS NOT NULL;

CREATE OR REPLACE FUNCTION public.enforce_ai_usage_integrity()
RETURNS TRIGGER
LANGUAGE plpgsql
SET search_path = ''
AS $$
DECLARE
  v_ref_user_id UUID;
BEGIN
  IF TG_OP = 'UPDATE' THEN
    RAISE EXCEPTION 'ai_usage_records rows are append-only and cannot be updated.'
      USING ERRCODE = '42501';
  END IF;

  IF NEW.generation_request_id IS NOT NULL THEN
    SELECT user_id INTO v_ref_user_id
    FROM public.design_generation_requests
    WHERE id = NEW.generation_request_id;
    IF NOT FOUND OR v_ref_user_id IS DISTINCT FROM NEW.user_id THEN
      RAISE EXCEPTION 'ai_usage_records generation_request_id owner mismatch.'
        USING ERRCODE = '23503';
    END IF;
  END IF;

  IF NEW.room_analysis_id IS NOT NULL THEN
    SELECT user_id INTO v_ref_user_id
    FROM public.room_analyses
    WHERE id = NEW.room_analysis_id;
    IF NOT FOUND OR v_ref_user_id IS DISTINCT FROM NEW.user_id THEN
      RAISE EXCEPTION 'ai_usage_records room_analysis_id owner mismatch.'
        USING ERRCODE = '23503';
    END IF;
  END IF;

  IF NEW.geometry_evaluation_id IS NOT NULL THEN
    SELECT user_id INTO v_ref_user_id
    FROM public.geometry_evaluations
    WHERE id = NEW.geometry_evaluation_id;
    IF NOT FOUND OR v_ref_user_id IS DISTINCT FROM NEW.user_id THEN
      RAISE EXCEPTION 'ai_usage_records geometry_evaluation_id owner mismatch.'
        USING ERRCODE = '23503';
    END IF;
  END IF;

  RETURN NEW;
END;
$$;

CREATE TRIGGER trg_ai_usage_records_integrity
  BEFORE INSERT OR UPDATE ON public.ai_usage_records
  FOR EACH ROW
  EXECUTE FUNCTION public.enforce_ai_usage_integrity();

-- ---------------------------------------------------------------------------
-- 9. Row Level Security & Least-Privilege Table Grants
-- ---------------------------------------------------------------------------
ALTER TABLE public.room_image_versions ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.room_analyses ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.design_generation_requests ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.generated_designs ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.geometry_evaluations ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.ai_usage_records ENABLE ROW LEVEL SECURITY;

REVOKE ALL ON TABLE public.room_image_versions FROM PUBLIC, anon, authenticated;
REVOKE ALL ON TABLE public.room_analyses FROM PUBLIC, anon, authenticated;
REVOKE ALL ON TABLE public.design_generation_requests FROM PUBLIC, anon, authenticated;
REVOKE ALL ON TABLE public.generated_designs FROM PUBLIC, anon, authenticated;
REVOKE ALL ON TABLE public.geometry_evaluations FROM PUBLIC, anon, authenticated;
REVOKE ALL ON TABLE public.ai_usage_records FROM PUBLIC, anon, authenticated;

GRANT SELECT ON TABLE public.room_image_versions TO authenticated;
GRANT SELECT ON TABLE public.room_analyses TO authenticated;
GRANT SELECT ON TABLE public.design_generation_requests TO authenticated;
GRANT SELECT ON TABLE public.generated_designs TO authenticated;
GRANT SELECT ON TABLE public.geometry_evaluations TO authenticated;
GRANT SELECT ON TABLE public.ai_usage_records TO authenticated;

CREATE POLICY room_image_versions_select_own
  ON public.room_image_versions
  FOR SELECT
  TO authenticated
  USING (
    (SELECT auth.uid()) = user_id
    AND EXISTS (
      SELECT 1 FROM public.projects AS p
      WHERE p.id = room_image_versions.project_id
        AND p.user_id = (SELECT auth.uid())
    )
  );

CREATE POLICY room_analyses_select_own
  ON public.room_analyses
  FOR SELECT
  TO authenticated
  USING ((SELECT auth.uid()) = user_id);

CREATE POLICY design_generation_requests_select_own
  ON public.design_generation_requests
  FOR SELECT
  TO authenticated
  USING ((SELECT auth.uid()) = user_id);

CREATE POLICY generated_designs_select_own
  ON public.generated_designs
  FOR SELECT
  TO authenticated
  USING ((SELECT auth.uid()) = user_id);

CREATE POLICY geometry_evaluations_select_own
  ON public.geometry_evaluations
  FOR SELECT
  TO authenticated
  USING ((SELECT auth.uid()) = user_id);

CREATE POLICY ai_usage_records_select_own
  ON public.ai_usage_records
  FOR SELECT
  TO authenticated
  USING ((SELECT auth.uid()) = user_id);

-- ---------------------------------------------------------------------------
-- 10. Trusted Service-Role RPCs (Atomic Versioning, Persistence & Lifecycle)
-- ---------------------------------------------------------------------------

-- 10a. Atomic room image version creation + rooms CAS update
CREATE OR REPLACE FUNCTION public.record_room_image_version_and_set_current(
  p_user_id UUID,
  p_project_id UUID,
  p_room_id UUID,
  p_new_path TEXT,
  p_expected_old_path TEXT DEFAULT NULL,
  p_content_type TEXT DEFAULT 'image/jpeg',
  p_width INTEGER DEFAULT NULL,
  p_height INTEGER DEFAULT NULL,
  p_size_bytes BIGINT DEFAULT NULL,
  p_content_sha256 TEXT DEFAULT NULL,
  p_is_legacy_backfill BOOLEAN DEFAULT false
)
RETURNS JSONB
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = ''
AS $$
DECLARE
  v_project_status TEXT;
  v_current_path TEXT;
  v_expected_prefix TEXT;
  v_next_version INTEGER;
  v_new_version_id UUID;
  v_updated_at TIMESTAMPTZ;
BEGIN
  IF p_user_id IS NULL OR p_project_id IS NULL OR p_room_id IS NULL OR p_new_path IS NULL THEN
    RETURN jsonb_build_object('outcome', 'invalid_argument', 'previous_path', NULL, 'version_id', NULL, 'version_number', NULL, 'updated_at', NULL);
  END IF;

  v_expected_prefix := p_user_id::text || '/' || p_project_id::text || '/' || p_room_id::text || '/';
  IF pg_catalog.left(p_new_path, pg_catalog.char_length(v_expected_prefix)) <> v_expected_prefix
     OR pg_catalog.strpos(p_new_path, '..') > 0
     OR p_new_path !~* '^[0-9a-f-]{36}/[0-9a-f-]{36}/[0-9a-f-]{36}/[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\.jpg$'
  THEN
    RETURN jsonb_build_object('outcome', 'invalid_path', 'previous_path', NULL, 'version_id', NULL, 'version_number', NULL, 'updated_at', NULL);
  END IF;

  SELECT p.status
    INTO v_project_status
  FROM public.projects AS p
  WHERE p.id = p_project_id
    AND p.user_id = p_user_id
  FOR SHARE;

  IF NOT FOUND THEN
    RETURN jsonb_build_object('outcome', 'not_found', 'previous_path', NULL, 'version_id', NULL, 'version_number', NULL, 'updated_at', NULL);
  END IF;

  IF v_project_status = 'archived' THEN
    RETURN jsonb_build_object('outcome', 'project_archived', 'previous_path', NULL, 'version_id', NULL, 'version_number', NULL, 'updated_at', NULL);
  END IF;

  SELECT r.original_image_path
    INTO v_current_path
  FROM public.rooms AS r
  WHERE r.id = p_room_id
    AND r.project_id = p_project_id
  FOR UPDATE;

  IF NOT FOUND THEN
    RETURN jsonb_build_object('outcome', 'not_found', 'previous_path', NULL, 'version_id', NULL, 'version_number', NULL, 'updated_at', NULL);
  END IF;

  IF v_current_path IS DISTINCT FROM p_expected_old_path THEN
    RETURN jsonb_build_object('outcome', 'conflict', 'previous_path', v_current_path, 'version_id', NULL, 'version_number', NULL, 'updated_at', NULL);
  END IF;

  UPDATE public.room_image_versions
  SET is_current = false,
      superseded_at = COALESCE(superseded_at, pg_catalog.now())
  WHERE room_id = p_room_id
    AND is_current = true
    AND deleted_at IS NULL;

  SELECT COALESCE(MAX(version_number), 0) + 1
    INTO v_next_version
  FROM public.room_image_versions
  WHERE room_id = p_room_id;

  INSERT INTO public.room_image_versions (
    room_id,
    project_id,
    user_id,
    version_number,
    storage_path,
    content_type,
    width,
    height,
    size_bytes,
    content_sha256,
    is_legacy_backfill,
    is_current
  )
  VALUES (
    p_room_id,
    p_project_id,
    p_user_id,
    v_next_version,
    p_new_path,
    p_content_type,
    p_width,
    p_height,
    p_size_bytes,
    p_content_sha256,
    p_is_legacy_backfill,
    true
  )
  RETURNING id INTO v_new_version_id;

  UPDATE public.rooms
  SET original_image_path = p_new_path,
      current_image_version_id = v_new_version_id
  WHERE id = p_room_id
    AND project_id = p_project_id
  RETURNING updated_at INTO v_updated_at;

  RETURN jsonb_build_object(
    'outcome', 'updated',
    'previous_path', v_current_path,
    'version_id', v_new_version_id,
    'version_number', v_next_version,
    'updated_at', v_updated_at
  );
END;
$$;

-- Preserve compatibility with existing 5-argument caller in RoomImageStorageGateway.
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
BEGIN
  RETURN public.record_room_image_version_and_set_current(
    p_user_id,
    p_project_id,
    p_room_id,
    p_new_path,
    p_expected_old_path,
    'image/jpeg',
    NULL,
    NULL,
    NULL,
    NULL,
    true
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
  v_current_version_id UUID;
  v_updated_at TIMESTAMPTZ;
BEGIN
  IF p_user_id IS NULL OR p_project_id IS NULL OR p_room_id IS NULL THEN
    RETURN jsonb_build_object('outcome', 'not_found', 'cleared_path', NULL, 'cleared_version_id', NULL, 'updated_at', NULL);
  END IF;

  SELECT p.status
    INTO v_project_status
  FROM public.projects AS p
  WHERE p.id = p_project_id
    AND p.user_id = p_user_id
  FOR SHARE;

  IF NOT FOUND THEN
    RETURN jsonb_build_object('outcome', 'not_found', 'cleared_path', NULL, 'cleared_version_id', NULL, 'updated_at', NULL);
  END IF;

  IF v_project_status = 'archived' THEN
    RETURN jsonb_build_object('outcome', 'project_archived', 'cleared_path', NULL, 'cleared_version_id', NULL, 'updated_at', NULL);
  END IF;

  SELECT r.original_image_path, r.current_image_version_id
    INTO v_current_path, v_current_version_id
  FROM public.rooms AS r
  WHERE r.id = p_room_id
    AND r.project_id = p_project_id
  FOR UPDATE;

  IF NOT FOUND THEN
    RETURN jsonb_build_object('outcome', 'not_found', 'cleared_path', NULL, 'cleared_version_id', NULL, 'updated_at', NULL);
  END IF;

  IF v_current_path IS NULL THEN
    RETURN jsonb_build_object('outcome', 'already_empty', 'cleared_path', NULL, 'cleared_version_id', NULL, 'updated_at', NULL);
  END IF;

  IF p_expected_path IS NOT NULL AND v_current_path IS DISTINCT FROM p_expected_path THEN
    RETURN jsonb_build_object('outcome', 'conflict', 'cleared_path', NULL, 'cleared_version_id', NULL, 'updated_at', NULL);
  END IF;

  UPDATE public.rooms
  SET original_image_path = NULL,
      current_image_version_id = NULL
  WHERE id = p_room_id
    AND project_id = p_project_id
  RETURNING updated_at INTO v_updated_at;

  UPDATE public.room_image_versions
  SET is_current = false,
      deleted_at = COALESCE(deleted_at, pg_catalog.now())
  WHERE room_id = p_room_id
    AND (id = v_current_version_id OR storage_path = v_current_path)
    AND deleted_at IS NULL;

  RETURN jsonb_build_object(
    'outcome', 'cleared',
    'cleared_path', v_current_path,
    'cleared_version_id', v_current_version_id,
    'updated_at', v_updated_at
  );
END;
$$;

-- 10b. Record immutable room analysis
CREATE OR REPLACE FUNCTION public.record_room_analysis(
  p_user_id UUID,
  p_room_id UUID,
  p_room_image_version_id UUID,
  p_provider TEXT,
  p_model TEXT,
  p_schema_version TEXT,
  p_instruction_version TEXT,
  p_provider_request_id TEXT,
  p_analysis_data JSONB,
  p_image_suitability TEXT,
  p_analysis_status TEXT,
  p_failure_code TEXT DEFAULT NULL,
  p_processing_duration_ms INTEGER DEFAULT 0,
  p_is_simulated BOOLEAN DEFAULT false
)
RETURNS JSONB
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = ''
AS $$
DECLARE
  v_project_id UUID;
  v_project_status TEXT;
  v_deleted_at TIMESTAMPTZ;
  v_row public.room_analyses%ROWTYPE;
BEGIN
  SELECT riv.project_id, riv.deleted_at, p.status
    INTO v_project_id, v_deleted_at, v_project_status
  FROM public.room_image_versions AS riv
  JOIN public.projects AS p ON p.id = riv.project_id
  WHERE riv.id = p_room_image_version_id
    AND riv.room_id = p_room_id
    AND riv.user_id = p_user_id
    AND p.user_id = p_user_id
  FOR SHARE OF p;

  IF NOT FOUND THEN
    RETURN jsonb_build_object('outcome', 'not_found', 'analysis', NULL);
  END IF;

  IF v_project_status = 'archived' THEN
    RETURN jsonb_build_object('outcome', 'project_archived', 'analysis', NULL);
  END IF;

  IF v_deleted_at IS NOT NULL THEN
    RETURN jsonb_build_object('outcome', 'version_deleted', 'analysis', NULL);
  END IF;

  INSERT INTO public.room_analyses (
    room_image_version_id,
    room_id,
    user_id,
    provider,
    model,
    schema_version,
    instruction_version,
    provider_request_id,
    analysis_data,
    image_suitability,
    analysis_status,
    failure_code,
    processing_duration_ms,
    is_simulated
  )
  VALUES (
    p_room_image_version_id,
    p_room_id,
    p_user_id,
    p_provider,
    p_model,
    p_schema_version,
    p_instruction_version,
    p_provider_request_id,
    p_analysis_data,
    p_image_suitability,
    p_analysis_status,
    p_failure_code,
    p_processing_duration_ms,
    p_is_simulated
  )
  RETURNING * INTO v_row;

  RETURN jsonb_build_object('outcome', 'recorded', 'analysis', pg_catalog.to_jsonb(v_row));
END;
$$;

-- 10c. Create generation request with owner-scoped idempotency collision & replay detection
CREATE OR REPLACE FUNCTION public.create_design_generation_request(
  p_user_id UUID,
  p_project_id UUID,
  p_room_id UUID,
  p_room_image_version_id UUID,
  p_room_analysis_id UUID,
  p_background_job_id UUID,
  p_interior_style_id UUID,
  p_provider TEXT,
  p_model TEXT,
  p_preference_snapshot JSONB,
  p_design_plan_snapshot JSONB,
  p_prompt_template_version TEXT,
  p_style_definition_version TEXT,
  p_prompt_package_schema_version TEXT,
  p_generation_policy_version TEXT,
  p_prompt_fingerprint TEXT,
  p_requested_output_count INTEGER,
  p_idempotency_key TEXT,
  p_request_fingerprint TEXT,
  p_is_simulated BOOLEAN DEFAULT false
)
RETURNS JSONB
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = ''
AS $$
DECLARE
  v_project_status TEXT;
  v_existing public.design_generation_requests%ROWTYPE;
  v_created public.design_generation_requests%ROWTYPE;
  v_riv_deleted_at TIMESTAMPTZ;
BEGIN
  IF p_user_id IS NULL OR p_project_id IS NULL OR p_room_id IS NULL OR p_room_image_version_id IS NULL THEN
    RETURN jsonb_build_object('outcome', 'not_found', 'request', NULL);
  END IF;

  IF p_idempotency_key IS NOT NULL THEN
    PERFORM pg_catalog.pg_advisory_xact_lock(
      pg_catalog.hashtext('design_gen_idem'),
      pg_catalog.hashtext(p_user_id::text || ':' || p_idempotency_key)
    );

    SELECT *
      INTO v_existing
    FROM public.design_generation_requests
    WHERE user_id = p_user_id
      AND idempotency_key = p_idempotency_key
    LIMIT 1;

    IF FOUND THEN
      IF v_existing.request_fingerprint = p_request_fingerprint THEN
        RETURN jsonb_build_object('outcome', 'idempotent_hit', 'request', pg_catalog.to_jsonb(v_existing));
      ELSE
        RETURN jsonb_build_object('outcome', 'idempotency_conflict', 'request', NULL);
      END IF;
    END IF;
  END IF;

  SELECT p.status
    INTO v_project_status
  FROM public.projects AS p
  WHERE p.id = p_project_id
    AND p.user_id = p_user_id
  FOR SHARE;

  IF NOT FOUND THEN
    RETURN jsonb_build_object('outcome', 'not_found', 'request', NULL);
  END IF;

  IF v_project_status = 'archived' THEN
    RETURN jsonb_build_object('outcome', 'project_archived', 'request', NULL);
  END IF;

  SELECT riv.deleted_at
    INTO v_riv_deleted_at
  FROM public.room_image_versions AS riv
  WHERE riv.id = p_room_image_version_id
    AND riv.room_id = p_room_id
    AND riv.project_id = p_project_id
    AND riv.user_id = p_user_id;

  IF NOT FOUND THEN
    RETURN jsonb_build_object('outcome', 'not_found', 'request', NULL);
  END IF;

  IF v_riv_deleted_at IS NOT NULL THEN
    RETURN jsonb_build_object('outcome', 'version_deleted', 'request', NULL);
  END IF;

  INSERT INTO public.design_generation_requests (
    user_id,
    project_id,
    room_id,
    room_image_version_id,
    room_analysis_id,
    background_job_id,
    interior_style_id,
    provider,
    model,
    preference_snapshot,
    design_plan_snapshot,
    prompt_template_version,
    style_definition_version,
    prompt_package_schema_version,
    generation_policy_version,
    prompt_fingerprint,
    requested_output_count,
    idempotency_key,
    request_fingerprint,
    request_status,
    is_simulated
  )
  VALUES (
    p_user_id,
    p_project_id,
    p_room_id,
    p_room_image_version_id,
    p_room_analysis_id,
    p_background_job_id,
    p_interior_style_id,
    p_provider,
    p_model,
    p_preference_snapshot,
    p_design_plan_snapshot,
    p_prompt_template_version,
    p_style_definition_version,
    p_prompt_package_schema_version,
    p_generation_policy_version,
    p_prompt_fingerprint,
    p_requested_output_count,
    p_idempotency_key,
    p_request_fingerprint,
    'created',
    p_is_simulated
  )
  RETURNING * INTO v_created;

  RETURN jsonb_build_object('outcome', 'created', 'request', pg_catalog.to_jsonb(v_created));
END;
$$;

-- 10d. Transition generation request lifecycle cleanly
CREATE OR REPLACE FUNCTION public.transition_generation_request_status(
  p_user_id UUID,
  p_request_id UUID,
  p_new_status TEXT,
  p_provider_request_id TEXT DEFAULT NULL,
  p_expected_status TEXT DEFAULT NULL
)
RETURNS JSONB
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = ''
AS $$
DECLARE
  v_row public.design_generation_requests%ROWTYPE;
BEGIN
  SELECT *
    INTO v_row
  FROM public.design_generation_requests
  WHERE id = p_request_id
    AND user_id = p_user_id
  FOR UPDATE;

  IF NOT FOUND THEN
    RETURN jsonb_build_object('outcome', 'not_found', 'request', NULL);
  END IF;

  IF p_expected_status IS NOT NULL AND v_row.request_status IS DISTINCT FROM p_expected_status THEN
    RETURN jsonb_build_object('outcome', 'conflict', 'request', pg_catalog.to_jsonb(v_row));
  END IF;

  IF v_row.request_status IN ('completed', 'failed', 'cancelled')
     AND v_row.request_status IS DISTINCT FROM p_new_status
  THEN
    RETURN jsonb_build_object('outcome', 'conflict', 'request', pg_catalog.to_jsonb(v_row));
  END IF;

  UPDATE public.design_generation_requests
  SET request_status = p_new_status,
      provider_request_id = COALESCE(p_provider_request_id, provider_request_id)
  WHERE id = p_request_id
    AND user_id = p_user_id
  RETURNING * INTO v_row;

  RETURN jsonb_build_object('outcome', 'updated', 'request', pg_catalog.to_jsonb(v_row));
END;
$$;

-- 10e. Reserve pending_storage record BEFORE uploading generated object to Storage
CREATE OR REPLACE FUNCTION public.reserve_generated_design_record(
  p_design_id UUID,
  p_user_id UUID,
  p_generation_request_id UUID,
  p_output_index INTEGER,
  p_storage_path TEXT,
  p_content_type TEXT,
  p_width INTEGER,
  p_height INTEGER,
  p_size_bytes BIGINT,
  p_content_sha256 TEXT,
  p_provider_output_id TEXT DEFAULT NULL,
  p_technical_validation_status TEXT DEFAULT 'passed',
  p_is_simulated BOOLEAN DEFAULT false
)
RETURNS JSONB
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = ''
AS $$
DECLARE
  v_req public.design_generation_requests%ROWTYPE;
  v_created public.generated_designs%ROWTYPE;
BEGIN
  SELECT *
    INTO v_req
  FROM public.design_generation_requests
  WHERE id = p_generation_request_id
    AND user_id = p_user_id
  FOR SHARE;

  IF NOT FOUND THEN
    RETURN jsonb_build_object('outcome', 'not_found', 'design', NULL);
  END IF;

  IF p_output_index < 0 OR p_output_index >= v_req.requested_output_count THEN
    RETURN jsonb_build_object('outcome', 'invalid_output_index', 'design', NULL);
  END IF;

  INSERT INTO public.generated_designs (
    id,
    generation_request_id,
    user_id,
    project_id,
    room_id,
    room_image_version_id,
    output_index,
    storage_path,
    content_type,
    width,
    height,
    size_bytes,
    content_sha256,
    provider_output_id,
    technical_validation_status,
    geometry_validation_status,
    publication_status,
    is_saved,
    is_simulated,
    storage_verified_at
  )
  VALUES (
    p_design_id,
    p_generation_request_id,
    v_req.user_id,
    v_req.project_id,
    v_req.room_id,
    v_req.room_image_version_id,
    p_output_index,
    p_storage_path,
    p_content_type,
    p_width,
    p_height,
    p_size_bytes,
    p_content_sha256,
    p_provider_output_id,
    p_technical_validation_status,
    'not_evaluated',
    'pending_storage',
    false,
    p_is_simulated,
    NULL
  )
  RETURNING * INTO v_created;

  RETURN jsonb_build_object('outcome', 'reserved', 'design', pg_catalog.to_jsonb(v_created));
EXCEPTION
  WHEN unique_violation THEN
    RETURN jsonb_build_object('outcome', 'duplicate_output_index', 'design', NULL);
END;
$$;

-- 10f. Finalize pending_storage -> available | private_review | rejected after Storage upload verified
CREATE OR REPLACE FUNCTION public.finalize_generated_design_storage(
  p_user_id UUID,
  p_design_id UUID,
  p_target_publication_status TEXT
)
RETURNS JSONB
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = ''
AS $$
DECLARE
  v_row public.generated_designs%ROWTYPE;
  v_target TEXT;
BEGIN
  IF p_target_publication_status NOT IN ('available', 'private_review', 'rejected') THEN
    RETURN jsonb_build_object('outcome', 'invalid_status', 'design', NULL);
  END IF;

  SELECT *
    INTO v_row
  FROM public.generated_designs
  WHERE id = p_design_id
    AND user_id = p_user_id
  FOR UPDATE;

  IF NOT FOUND THEN
    RETURN jsonb_build_object('outcome', 'not_found', 'design', NULL);
  END IF;

  IF v_row.publication_status <> 'pending_storage' OR v_row.deleted_at IS NOT NULL THEN
    RETURN jsonb_build_object('outcome', 'conflict', 'design', pg_catalog.to_jsonb(v_row));
  END IF;

  v_target := p_target_publication_status;
  IF v_target = 'available' AND (
       v_row.technical_validation_status NOT IN ('passed', 'passed_with_warnings')
       OR v_row.geometry_validation_status = 'rejected'
     )
  THEN
    RETURN jsonb_build_object('outcome', 'policy_rejected', 'design', pg_catalog.to_jsonb(v_row));
  END IF;

  UPDATE public.generated_designs
  SET publication_status = v_target,
      storage_verified_at = pg_catalog.now()
  WHERE id = p_design_id
    AND user_id = p_user_id
  RETURNING * INTO v_row;

  RETURN jsonb_build_object('outcome', 'finalized', 'design', pg_catalog.to_jsonb(v_row));
END;
$$;

-- 10g. Record immutable geometry evaluation and atomically synchronize generated_designs
CREATE OR REPLACE FUNCTION public.record_geometry_evaluation(
  p_user_id UUID,
  p_generated_design_id UUID,
  p_schema_version TEXT,
  p_evaluation_policy_version TEXT,
  p_evaluation_method TEXT,
  p_acceptance_status TEXT,
  p_provider TEXT DEFAULT NULL,
  p_model TEXT DEFAULT NULL,
  p_provider_request_id TEXT DEFAULT NULL,
  p_evaluation_data JSONB DEFAULT '{}'::jsonb,
  p_processing_duration_ms INTEGER DEFAULT 0,
  p_is_simulated BOOLEAN DEFAULT false
)
RETURNS JSONB
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = ''
AS $$
DECLARE
  v_design public.generated_designs%ROWTYPE;
  v_eval public.geometry_evaluations%ROWTYPE;
  v_next_pub TEXT;
BEGIN
  SELECT *
    INTO v_design
  FROM public.generated_designs
  WHERE id = p_generated_design_id
    AND user_id = p_user_id
  FOR UPDATE;

  IF NOT FOUND THEN
    RETURN jsonb_build_object('outcome', 'not_found', 'evaluation', NULL, 'design', NULL);
  END IF;

  IF v_design.deleted_at IS NOT NULL
     OR v_design.publication_status IN ('deletion_pending', 'deleted')
  THEN
    RETURN jsonb_build_object('outcome', 'design_deleted', 'evaluation', NULL, 'design', pg_catalog.to_jsonb(v_design));
  END IF;

  INSERT INTO public.geometry_evaluations (
    generated_design_id,
    user_id,
    schema_version,
    evaluation_policy_version,
    evaluation_method,
    acceptance_status,
    provider,
    model,
    provider_request_id,
    evaluation_data,
    processing_duration_ms,
    is_simulated
  )
  VALUES (
    p_generated_design_id,
    p_user_id,
    p_schema_version,
    p_evaluation_policy_version,
    p_evaluation_method,
    p_acceptance_status,
    p_provider,
    p_model,
    p_provider_request_id,
    p_evaluation_data,
    p_processing_duration_ms,
    p_is_simulated
  )
  RETURNING * INTO v_eval;

  v_next_pub := v_design.publication_status;
  IF p_acceptance_status = 'rejected' THEN
    v_next_pub := 'rejected';
  ELSIF p_acceptance_status = 'review_required' AND v_design.publication_status = 'available' THEN
    v_next_pub := 'private_review';
  END IF;

  UPDATE public.generated_designs
  SET geometry_validation_status = p_acceptance_status,
      authoritative_geometry_evaluation_id = v_eval.id,
      publication_status = v_next_pub,
      is_saved = CASE WHEN v_next_pub = 'rejected' THEN false ELSE is_saved END
  WHERE id = p_generated_design_id
    AND user_id = p_user_id
  RETURNING * INTO v_design;

  RETURN jsonb_build_object(
    'outcome', 'recorded',
    'evaluation', pg_catalog.to_jsonb(v_eval),
    'design', pg_catalog.to_jsonb(v_design)
  );
END;
$$;

-- 10h. Safe Two-Phase Generated Design Deletion & Rollback Helpers
CREATE OR REPLACE FUNCTION public.begin_generated_design_deletion(
  p_user_id UUID,
  p_design_id UUID
)
RETURNS JSONB
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = ''
AS $$
DECLARE
  v_design public.generated_designs%ROWTYPE;
  v_project_status TEXT;
BEGIN
  SELECT *
    INTO v_design
  FROM public.generated_designs
  WHERE id = p_design_id
    AND user_id = p_user_id
  FOR UPDATE;

  IF NOT FOUND THEN
    RETURN jsonb_build_object('outcome', 'not_found', 'storage_path', NULL, 'design', NULL);
  END IF;

  SELECT p.status
    INTO v_project_status
  FROM public.projects AS p
  WHERE p.id = v_design.project_id
    AND p.user_id = p_user_id
  FOR SHARE;

  IF NOT FOUND THEN
    RETURN jsonb_build_object('outcome', 'not_found', 'storage_path', NULL, 'design', NULL);
  END IF;

  IF v_project_status = 'archived' THEN
    RETURN jsonb_build_object('outcome', 'project_archived', 'storage_path', NULL, 'design', pg_catalog.to_jsonb(v_design));
  END IF;

  IF v_design.publication_status = 'deleted' OR v_design.deleted_at IS NOT NULL THEN
    RETURN jsonb_build_object('outcome', 'already_deleted', 'storage_path', v_design.storage_path, 'design', pg_catalog.to_jsonb(v_design));
  END IF;

  UPDATE public.generated_designs
  SET publication_status = 'deletion_pending',
      is_saved = false
  WHERE id = p_design_id
    AND user_id = p_user_id
  RETURNING * INTO v_design;

  RETURN jsonb_build_object('outcome', 'deletion_pending', 'storage_path', v_design.storage_path, 'design', pg_catalog.to_jsonb(v_design));
END;
$$;

CREATE OR REPLACE FUNCTION public.complete_generated_design_deletion(
  p_user_id UUID,
  p_design_id UUID
)
RETURNS JSONB
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = ''
AS $$
DECLARE
  v_design public.generated_designs%ROWTYPE;
BEGIN
  SELECT *
    INTO v_design
  FROM public.generated_designs
  WHERE id = p_design_id
    AND user_id = p_user_id
  FOR UPDATE;

  IF NOT FOUND THEN
    RETURN jsonb_build_object('outcome', 'not_found', 'design', NULL);
  END IF;

  IF v_design.publication_status = 'deleted' OR v_design.deleted_at IS NOT NULL THEN
    RETURN jsonb_build_object('outcome', 'already_deleted', 'design', pg_catalog.to_jsonb(v_design));
  END IF;

  IF v_design.publication_status NOT IN ('deletion_pending', 'pending_storage', 'rejected') THEN
    RETURN jsonb_build_object('outcome', 'conflict', 'design', pg_catalog.to_jsonb(v_design));
  END IF;

  UPDATE public.generated_designs
  SET publication_status = 'deleted',
      deleted_at = COALESCE(deleted_at, pg_catalog.now()),
      is_saved = false
  WHERE id = p_design_id
    AND user_id = p_user_id
  RETURNING * INTO v_design;

  RETURN jsonb_build_object('outcome', 'deleted', 'design', pg_catalog.to_jsonb(v_design));
END;
$$;

CREATE OR REPLACE FUNCTION public.set_generated_design_saved(
  p_user_id UUID,
  p_design_id UUID,
  p_is_saved BOOLEAN
)
RETURNS JSONB
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = ''
AS $$
DECLARE
  v_design public.generated_designs%ROWTYPE;
  v_project_status TEXT;
BEGIN
  SELECT *
    INTO v_design
  FROM public.generated_designs
  WHERE id = p_design_id
    AND user_id = p_user_id
  FOR UPDATE;

  IF NOT FOUND THEN
    RETURN jsonb_build_object('outcome', 'not_found', 'design', NULL);
  END IF;

  SELECT p.status
    INTO v_project_status
  FROM public.projects AS p
  WHERE p.id = v_design.project_id
    AND p.user_id = p_user_id
  FOR SHARE;

  IF v_project_status = 'archived' THEN
    RETURN jsonb_build_object('outcome', 'project_archived', 'design', pg_catalog.to_jsonb(v_design));
  END IF;

  IF v_design.publication_status NOT IN ('available', 'private_review')
     OR v_design.deleted_at IS NOT NULL
  THEN
    RETURN jsonb_build_object('outcome', 'conflict', 'design', pg_catalog.to_jsonb(v_design));
  END IF;

  UPDATE public.generated_designs
  SET is_saved = p_is_saved
  WHERE id = p_design_id
    AND user_id = p_user_id
  RETURNING * INTO v_design;

  RETURN jsonb_build_object('outcome', 'updated', 'design', pg_catalog.to_jsonb(v_design));
END;
$$;

-- 10i. Deduplicated AI Usage Record Insertion
CREATE OR REPLACE FUNCTION public.record_ai_usage(
  p_user_id UUID,
  p_operation_id UUID,
  p_attempt_number INTEGER,
  p_operation_type TEXT,
  p_provider TEXT,
  p_model TEXT,
  p_operation_status TEXT,
  p_usage_data JSONB DEFAULT '{}'::jsonb,
  p_generation_request_id UUID DEFAULT NULL,
  p_room_analysis_id UUID DEFAULT NULL,
  p_geometry_evaluation_id UUID DEFAULT NULL,
  p_provider_request_id TEXT DEFAULT NULL,
  p_estimated_cost NUMERIC DEFAULT NULL,
  p_actual_cost NUMERIC DEFAULT NULL,
  p_billing_currency TEXT DEFAULT 'USD',
  p_pricing_reference_version TEXT DEFAULT NULL,
  p_processing_duration_ms INTEGER DEFAULT 0,
  p_is_simulated BOOLEAN DEFAULT false
)
RETURNS JSONB
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = ''
AS $$
DECLARE
  v_row public.ai_usage_records%ROWTYPE;
BEGIN
  INSERT INTO public.ai_usage_records (
    user_id,
    generation_request_id,
    room_analysis_id,
    geometry_evaluation_id,
    operation_id,
    attempt_number,
    operation_type,
    provider,
    model,
    provider_request_id,
    operation_status,
    usage_data,
    estimated_cost,
    actual_cost,
    billing_currency,
    pricing_reference_version,
    processing_duration_ms,
    is_simulated
  )
  VALUES (
    p_user_id,
    p_generation_request_id,
    p_room_analysis_id,
    p_geometry_evaluation_id,
    p_operation_id,
    p_attempt_number,
    p_operation_type,
    p_provider,
    p_model,
    p_provider_request_id,
    p_operation_status,
    COALESCE(p_usage_data, '{}'::jsonb),
    p_estimated_cost,
    p_actual_cost,
    p_billing_currency,
    p_pricing_reference_version,
    p_processing_duration_ms,
    p_is_simulated
  )
  ON CONFLICT (operation_id, attempt_number) DO NOTHING
  RETURNING * INTO v_row;

  IF NOT FOUND THEN
    SELECT *
      INTO v_row
    FROM public.ai_usage_records
    WHERE operation_id = p_operation_id
      AND attempt_number = p_attempt_number;
    RETURN jsonb_build_object('outcome', 'duplicate_ignored', 'usage_record', pg_catalog.to_jsonb(v_row));
  END IF;

  RETURN jsonb_build_object('outcome', 'recorded', 'usage_record', pg_catalog.to_jsonb(v_row));
END;
$$;

-- 10j. Bounded Orphan / Consistency Reconciliation Queries (`service_role` only)
CREATE OR REPLACE FUNCTION public.find_designs_requiring_reconciliation(
  p_older_than_seconds INTEGER DEFAULT 900,
  p_limit INTEGER DEFAULT 50
)
RETURNS JSONB
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = ''
AS $$
DECLARE
  v_cutoff TIMESTAMPTZ;
  v_clamped_limit INTEGER;
  v_pending_storage JSONB;
  v_deletion_pending JSONB;
BEGIN
  v_clamped_limit := LEAST(GREATEST(COALESCE(p_limit, 50), 1), 200);
  v_cutoff := pg_catalog.now() - (GREATEST(COALESCE(p_older_than_seconds, 900), 60) * INTERVAL '1 second');

  SELECT COALESCE(pg_catalog.jsonb_agg(pg_catalog.to_jsonb(sub)), '[]'::jsonb)
    INTO v_pending_storage
  FROM (
    SELECT gd.*
    FROM public.generated_designs AS gd
    WHERE gd.publication_status = 'pending_storage'
      AND gd.deleted_at IS NULL
      AND gd.created_at <= v_cutoff
    ORDER BY gd.created_at ASC
    LIMIT v_clamped_limit
  ) AS sub;

  SELECT COALESCE(pg_catalog.jsonb_agg(pg_catalog.to_jsonb(sub)), '[]'::jsonb)
    INTO v_deletion_pending
  FROM (
    SELECT gd.*
    FROM public.generated_designs AS gd
    WHERE gd.publication_status = 'deletion_pending'
      AND gd.deleted_at IS NULL
      AND gd.updated_at <= v_cutoff
    ORDER BY gd.updated_at ASC
    LIMIT v_clamped_limit
  ) AS sub;

  RETURN jsonb_build_object(
    'cutoff_utc', v_cutoff,
    'pending_storage_designs', v_pending_storage,
    'deletion_pending_designs', v_deletion_pending
  );
END;
$$;

-- Restrict ALL service_role RPCs strictly from PUBLIC, anon, and authenticated!
REVOKE ALL ON FUNCTION public.record_room_image_version_and_set_current(UUID, UUID, UUID, TEXT, TEXT, TEXT, INTEGER, INTEGER, BIGINT, TEXT, BOOLEAN) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.record_room_image_version_and_set_current(UUID, UUID, UUID, TEXT, TEXT, TEXT, INTEGER, INTEGER, BIGINT, TEXT, BOOLEAN) TO service_role;

REVOKE ALL ON FUNCTION public.set_room_original_image_path(UUID, UUID, UUID, TEXT, TEXT) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.set_room_original_image_path(UUID, UUID, UUID, TEXT, TEXT) TO service_role;

REVOKE ALL ON FUNCTION public.clear_room_original_image_path(UUID, UUID, UUID, TEXT) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.clear_room_original_image_path(UUID, UUID, UUID, TEXT) TO service_role;

REVOKE ALL ON FUNCTION public.record_room_analysis(UUID, UUID, UUID, TEXT, TEXT, TEXT, TEXT, TEXT, JSONB, TEXT, TEXT, TEXT, INTEGER, BOOLEAN) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.record_room_analysis(UUID, UUID, UUID, TEXT, TEXT, TEXT, TEXT, TEXT, JSONB, TEXT, TEXT, TEXT, INTEGER, BOOLEAN) TO service_role;

REVOKE ALL ON FUNCTION public.create_design_generation_request(UUID, UUID, UUID, UUID, UUID, UUID, UUID, TEXT, TEXT, JSONB, JSONB, TEXT, TEXT, TEXT, TEXT, TEXT, INTEGER, TEXT, TEXT, BOOLEAN) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.create_design_generation_request(UUID, UUID, UUID, UUID, UUID, UUID, UUID, TEXT, TEXT, JSONB, JSONB, TEXT, TEXT, TEXT, TEXT, TEXT, INTEGER, TEXT, TEXT, BOOLEAN) TO service_role;

REVOKE ALL ON FUNCTION public.transition_generation_request_status(UUID, UUID, TEXT, TEXT, TEXT) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.transition_generation_request_status(UUID, UUID, TEXT, TEXT, TEXT) TO service_role;

REVOKE ALL ON FUNCTION public.reserve_generated_design_record(UUID, UUID, UUID, INTEGER, TEXT, TEXT, INTEGER, INTEGER, BIGINT, TEXT, TEXT, TEXT, BOOLEAN) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.reserve_generated_design_record(UUID, UUID, UUID, INTEGER, TEXT, TEXT, INTEGER, INTEGER, BIGINT, TEXT, TEXT, TEXT, BOOLEAN) TO service_role;

REVOKE ALL ON FUNCTION public.finalize_generated_design_storage(UUID, UUID, TEXT) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.finalize_generated_design_storage(UUID, UUID, TEXT) TO service_role;

REVOKE ALL ON FUNCTION public.record_geometry_evaluation(UUID, UUID, TEXT, TEXT, TEXT, TEXT, TEXT, TEXT, TEXT, JSONB, INTEGER, BOOLEAN) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.record_geometry_evaluation(UUID, UUID, TEXT, TEXT, TEXT, TEXT, TEXT, TEXT, TEXT, JSONB, INTEGER, BOOLEAN) TO service_role;

REVOKE ALL ON FUNCTION public.begin_generated_design_deletion(UUID, UUID) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.begin_generated_design_deletion(UUID, UUID) TO service_role;

REVOKE ALL ON FUNCTION public.complete_generated_design_deletion(UUID, UUID) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.complete_generated_design_deletion(UUID, UUID) TO service_role;

REVOKE ALL ON FUNCTION public.set_generated_design_saved(UUID, UUID, BOOLEAN) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.set_generated_design_saved(UUID, UUID, BOOLEAN) TO service_role;

REVOKE ALL ON FUNCTION public.record_ai_usage(UUID, UUID, INTEGER, TEXT, TEXT, TEXT, TEXT, JSONB, UUID, UUID, UUID, TEXT, NUMERIC, NUMERIC, TEXT, TEXT, INTEGER, BOOLEAN) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.record_ai_usage(UUID, UUID, INTEGER, TEXT, TEXT, TEXT, TEXT, JSONB, UUID, UUID, UUID, TEXT, NUMERIC, NUMERIC, TEXT, TEXT, INTEGER, BOOLEAN) TO service_role;

REVOKE ALL ON FUNCTION public.find_designs_requiring_reconciliation(INTEGER, INTEGER) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.find_designs_requiring_reconciliation(INTEGER, INTEGER) TO service_role;
