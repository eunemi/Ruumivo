-- Ruumivo Audit Remediation Migration (PART 11.9 Quality Gate)
-- Scope:
--   1. Fix `public.background_jobs` FK `ON DELETE SET NULL` vs `CHECK (room_id IS NULL OR project_id IS NOT NULL)`
--      conflict when a parent project with a linked room job is deleted directly (including user account cascades).
--   2. Enforce at the PostgreSQL trigger layer that if `room_id` is non-NULL on `background_jobs`, the room
--      must actually belong to `project_id` (preventing cross-project references even from server callers).
--   3. Prevent ordinary `authenticated`/`anon` Data API calls from directly deleting a non-empty project and
--      silently cascading away `public.rooms` rows that still hold private `room-originals` objects, while
--      preserving trusted `auth.users ON DELETE CASCADE` account cleanup.

-- ---------------------------------------------------------------------------
-- 1. Harden `public.enforce_background_job_integrity()` for FK Cascade Safety
-- ---------------------------------------------------------------------------
CREATE OR REPLACE FUNCTION public.enforce_background_job_integrity()
RETURNS TRIGGER
LANGUAGE plpgsql
SET search_path = ''
AS $$
DECLARE
  v_payload_lower TEXT;
BEGIN
  IF current_user IN ('anon', 'authenticated') THEN
    RAISE EXCEPTION 'Direct client mutations to background_jobs are forbidden.'
      USING ERRCODE = '42501';
  END IF;

  IF TG_OP = 'DELETE' THEN
    RETURN OLD;
  END IF;

  -- When `projects ON DELETE SET NULL` clears `project_id`, clear `room_id` simultaneously
  -- before CHECK constraints evaluate so project/account deletions cannot fail on historical rows.
  IF TG_OP = 'UPDATE' AND OLD.project_id IS NOT NULL AND NEW.project_id IS NULL THEN
    NEW.room_id := NULL;
  END IF;

  IF NEW.room_id IS NOT NULL THEN
    IF NEW.project_id IS NULL THEN
      RAISE EXCEPTION 'background_jobs room_id requires a valid parent project_id.'
        USING ERRCODE = '23514';
    END IF;
    PERFORM 1
    FROM public.rooms AS r
    WHERE r.id = NEW.room_id
      AND r.project_id = NEW.project_id;
    IF NOT FOUND THEN
      RAISE EXCEPTION 'background_jobs room_id must belong to the specified project_id.'
        USING ERRCODE = '23514';
    END IF;
  END IF;

  v_payload_lower := pg_catalog.lower(NEW.payload::text);
  IF v_payload_lower ~ '"(access_token|refresh_token|signed_url|signedurl|supabase_secret_key|service_role|redis_password|password)"\s*:' THEN
    RAISE EXCEPTION 'Sensitive credentials or signed URLs must not be persisted in background_jobs payload.'
      USING ERRCODE = '23514';
  END IF;

  IF TG_OP = 'UPDATE' THEN
    IF NEW.id IS DISTINCT FROM OLD.id
       OR NEW.user_id IS DISTINCT FROM OLD.user_id
       OR NEW.job_type IS DISTINCT FROM OLD.job_type
       OR NEW.idempotency_key IS DISTINCT FROM OLD.idempotency_key
       OR NEW.created_at IS DISTINCT FROM OLD.created_at
    THEN
      RAISE EXCEPTION 'Immutable background_jobs ownership or identity fields cannot be modified.'
        USING ERRCODE = '23514';
    END IF;

    IF OLD.status IN ('succeeded', 'failed', 'cancelled') THEN
      IF NEW.status IS DISTINCT FROM OLD.status
         OR NEW.error_code IS DISTINCT FROM OLD.error_code
         OR NEW.result_summary IS DISTINCT FROM OLD.result_summary
         OR NEW.completed_at IS DISTINCT FROM OLD.completed_at
      THEN
        RAISE EXCEPTION 'Terminal background job state (%) cannot be overwritten.', OLD.status
          USING ERRCODE = '55000';
      END IF;
    END IF;
  END IF;

  RETURN NEW;
END;
$$;

-- ---------------------------------------------------------------------------
-- 2. Block Direct Client Deletion of Projects Still Containing Rooms
-- ---------------------------------------------------------------------------
CREATE OR REPLACE FUNCTION public.enforce_project_safe_delete()
RETURNS TRIGGER
LANGUAGE plpgsql
SET search_path = ''
AS $$
BEGIN
  IF current_user IN ('anon', 'authenticated') THEN
    IF EXISTS (
      SELECT 1
      FROM public.rooms AS r
      WHERE r.project_id = OLD.id
    ) THEN
      RAISE EXCEPTION 'Project cannot be deleted while rooms still exist; archive the project or delete rooms first.'
        USING ERRCODE = '23503';
    END IF;
  END IF;

  RETURN OLD;
END;
$$;

DROP TRIGGER IF EXISTS trg_projects_enforce_safe_delete ON public.projects;
CREATE TRIGGER trg_projects_enforce_safe_delete
  BEFORE DELETE ON public.projects
  FOR EACH ROW
  EXECUTE FUNCTION public.enforce_project_safe_delete();

COMMENT ON FUNCTION public.enforce_project_safe_delete() IS
  'Blocks direct authenticated Data API project deletions that would cascade-delete rooms and orphan private Storage objects, while preserving auth.users cascade cleanup.';
