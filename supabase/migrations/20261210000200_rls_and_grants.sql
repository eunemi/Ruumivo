-- Ruumivo Row Level Security (RLS) & Least-Privilege Grants Migration
-- Scope: Enable RLS on all application tables, revoke default broad privileges,
-- assign minimal table/column grants, and define explicit ownership policies.

-- ---------------------------------------------------------------------------
-- 1. Enable Row Level Security on All Application Tables
-- ---------------------------------------------------------------------------
ALTER TABLE public.profiles ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.interior_styles ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.projects ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.rooms ENABLE ROW LEVEL SECURITY;

-- ---------------------------------------------------------------------------
-- 2. Reset Broad Privileges & Grant Least-Privilege Access
-- ---------------------------------------------------------------------------
REVOKE ALL ON TABLE public.profiles FROM PUBLIC, anon, authenticated;
REVOKE ALL ON TABLE public.interior_styles FROM PUBLIC, anon, authenticated;
REVOKE ALL ON TABLE public.projects FROM PUBLIC, anon, authenticated;
REVOKE ALL ON TABLE public.rooms FROM PUBLIC, anon, authenticated;

-- Profiles: authenticated users may read and update only permitted preference fields.
-- Profile creation occurs automatically on auth.users insert; id and created_at remain immutable.
GRANT SELECT, UPDATE (full_name, avatar_path, preferred_currency, preferred_locale)
  ON TABLE public.profiles TO authenticated;

-- Interior styles: anonymous and authenticated users may read active catalog styles only.
GRANT SELECT
  ON TABLE public.interior_styles TO anon, authenticated;

-- Projects: authenticated users manage their own projects; user_id and created_at are immutable on update.
GRANT SELECT, INSERT, UPDATE (title, description, status), DELETE
  ON TABLE public.projects TO authenticated;

-- Rooms: authenticated users manage rooms within projects they own; id and created_at are immutable on update.
GRANT SELECT, INSERT, UPDATE (
  project_id,
  name,
  room_type,
  original_image_path,
  preferred_style_id,
  budget_min,
  budget_max,
  currency,
  design_notes
), DELETE
  ON TABLE public.rooms TO authenticated;

-- ---------------------------------------------------------------------------
-- 3. RLS Policies: public.profiles
-- ---------------------------------------------------------------------------
CREATE POLICY profiles_select_own
  ON public.profiles
  FOR SELECT
  TO authenticated
  USING ((SELECT auth.uid()) = id);

CREATE POLICY profiles_update_own
  ON public.profiles
  FOR UPDATE
  TO authenticated
  USING ((SELECT auth.uid()) = id)
  WITH CHECK ((SELECT auth.uid()) = id);

-- ---------------------------------------------------------------------------
-- 4. RLS Policies: public.interior_styles
-- ---------------------------------------------------------------------------
CREATE POLICY interior_styles_select_active
  ON public.interior_styles
  FOR SELECT
  TO anon, authenticated
  USING (is_active = true);

-- ---------------------------------------------------------------------------
-- 5. RLS Policies: public.projects
-- ---------------------------------------------------------------------------
CREATE POLICY projects_select_own
  ON public.projects
  FOR SELECT
  TO authenticated
  USING ((SELECT auth.uid()) = user_id);

CREATE POLICY projects_insert_own
  ON public.projects
  FOR INSERT
  TO authenticated
  WITH CHECK ((SELECT auth.uid()) = user_id);

CREATE POLICY projects_update_own
  ON public.projects
  FOR UPDATE
  TO authenticated
  USING ((SELECT auth.uid()) = user_id)
  WITH CHECK ((SELECT auth.uid()) = user_id);

CREATE POLICY projects_delete_own
  ON public.projects
  FOR DELETE
  TO authenticated
  USING ((SELECT auth.uid()) = user_id);

-- ---------------------------------------------------------------------------
-- 6. RLS Policies: public.rooms (ownership inherited via parent public.projects)
-- ---------------------------------------------------------------------------
CREATE POLICY rooms_select_own_project
  ON public.rooms
  FOR SELECT
  TO authenticated
  USING (
    EXISTS (
      SELECT 1
      FROM public.projects AS p
      WHERE p.id = rooms.project_id
        AND p.user_id = (SELECT auth.uid())
    )
  );

CREATE POLICY rooms_insert_own_project
  ON public.rooms
  FOR INSERT
  TO authenticated
  WITH CHECK (
    EXISTS (
      SELECT 1
      FROM public.projects AS p
      WHERE p.id = rooms.project_id
        AND p.user_id = (SELECT auth.uid())
    )
  );

CREATE POLICY rooms_update_own_project
  ON public.rooms
  FOR UPDATE
  TO authenticated
  USING (
    EXISTS (
      SELECT 1
      FROM public.projects AS p
      WHERE p.id = rooms.project_id
        AND p.user_id = (SELECT auth.uid())
    )
  )
  WITH CHECK (
    EXISTS (
      SELECT 1
      FROM public.projects AS p
      WHERE p.id = rooms.project_id
        AND p.user_id = (SELECT auth.uid())
    )
  );

CREATE POLICY rooms_delete_own_project
  ON public.rooms
  FOR DELETE
  TO authenticated
  USING (
    EXISTS (
      SELECT 1
      FROM public.projects AS p
      WHERE p.id = rooms.project_id
        AND p.user_id = (SELECT auth.uid())
    )
  );
