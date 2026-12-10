-- Ruumivo Initial Database Schema Migration
-- Scope: Core foundation tables (`profiles`, `interior_styles`, `projects`, `rooms`),
-- constraints, indexes, updated_at triggers, and safe auth user profile provisioning.
--
-- Non-destructive forward-only migration designed for PostgreSQL 15+ / Supabase.

-- ---------------------------------------------------------------------------
-- 1. Shared Trigger Function: updated_at maintenance
-- ---------------------------------------------------------------------------
CREATE OR REPLACE FUNCTION public.set_updated_at()
RETURNS TRIGGER
LANGUAGE plpgsql
SET search_path = ''
AS $$
BEGIN
  NEW.updated_at := pg_catalog.now();
  RETURN NEW;
END;
$$;

COMMENT ON FUNCTION public.set_updated_at() IS
  'Updates updated_at to current UTC timestamp before row modification.';

-- ---------------------------------------------------------------------------
-- 2. Table: public.profiles (1:1 with auth.users)
-- ---------------------------------------------------------------------------
-- Deletion behavior:
--   Deleting a user in auth.users cascades to public.profiles (and public.projects -> public.rooms).
--   Application/worker cleanup must separately purge any user files in Supabase Storage buckets.
CREATE TABLE public.profiles (
  id UUID PRIMARY KEY REFERENCES auth.users(id) ON DELETE CASCADE,
  full_name TEXT NULL,
  avatar_path TEXT NULL,
  preferred_currency TEXT NOT NULL DEFAULT 'INR',
  preferred_locale TEXT NOT NULL DEFAULT 'en-IN',
  created_at TIMESTAMPTZ NOT NULL DEFAULT pg_catalog.now(),
  updated_at TIMESTAMPTZ NOT NULL DEFAULT pg_catalog.now(),

  CONSTRAINT profiles_full_name_length CHECK (
    full_name IS NULL
    OR (
      pg_catalog.char_length(pg_catalog.btrim(full_name)) >= 1
      AND pg_catalog.char_length(full_name) <= 120
    )
  ),
  CONSTRAINT profiles_avatar_path_valid CHECK (
    avatar_path IS NULL
    OR (
      pg_catalog.char_length(pg_catalog.btrim(avatar_path)) BETWEEN 1 AND 512
      AND pg_catalog.strpos(avatar_path, '..') = 0
      AND pg_catalog.left(avatar_path, 1) <> '/'
      AND avatar_path !~* '^https?://'
    )
  ),
  CONSTRAINT profiles_preferred_currency_valid CHECK (
    preferred_currency IN ('INR', 'USD', 'EUR', 'GBP', 'AED', 'SGD')
  ),
  CONSTRAINT profiles_preferred_locale_valid CHECK (
    preferred_locale ~ '^[a-z]{2}(-[A-Z]{2})?$'
    AND pg_catalog.char_length(preferred_locale) BETWEEN 2 AND 10
  )
);

COMMENT ON TABLE public.profiles IS
  'Per-user application preferences linked 1:1 with auth.users without duplicating auth secrets or emails.';
COMMENT ON COLUMN public.profiles.avatar_path IS
  'Relative private Supabase Storage object path (not an unrestricted public URL).';

CREATE TRIGGER trg_profiles_set_updated_at
  BEFORE UPDATE ON public.profiles
  FOR EACH ROW
  EXECUTE FUNCTION public.set_updated_at();

-- ---------------------------------------------------------------------------
-- 3. Automatic Minimal Profile Creation on Auth Signup
-- ---------------------------------------------------------------------------
-- Security notes:
--   - SECURITY DEFINER is used strictly so auth.users inserts by supabase_auth_admin can provision public.profiles.
--   - search_path is locked to empty string with fully qualified references.
--   - Does NOT inspect or grant any administrative roles/claims from user-editable metadata.
--   - Sanitizes full_name safely so malformed/whitespace/long metadata cannot block registration.
CREATE OR REPLACE FUNCTION public.handle_new_user()
RETURNS TRIGGER
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = ''
AS $$
DECLARE
  v_full_name TEXT;
BEGIN
  v_full_name := pg_catalog.nullif(
    pg_catalog.btrim(NEW.raw_user_meta_data ->> 'full_name'),
    ''
  );

  IF v_full_name IS NOT NULL THEN
    v_full_name := pg_catalog.left(v_full_name, 120);
  END IF;

  INSERT INTO public.profiles (id, full_name)
  VALUES (NEW.id, v_full_name)
  ON CONFLICT (id) DO NOTHING;

  RETURN NEW;
END;
$$;

REVOKE ALL ON FUNCTION public.handle_new_user() FROM PUBLIC, anon, authenticated;

COMMENT ON FUNCTION public.handle_new_user() IS
  'Provisions a minimal public.profiles row upon auth.users registration without reading privilege metadata.';

CREATE TRIGGER on_auth_user_created
  AFTER INSERT ON auth.users
  FOR EACH ROW
  EXECUTE FUNCTION public.handle_new_user();

-- ---------------------------------------------------------------------------
-- 4. Table: public.interior_styles
-- ---------------------------------------------------------------------------
-- Lifecycle note:
--   Deactivate retired styles with is_active = false rather than deleting rows referenced by user rooms.
CREATE TABLE public.interior_styles (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  slug TEXT NOT NULL UNIQUE,
  name TEXT NOT NULL,
  description TEXT NOT NULL,
  category TEXT NOT NULL,
  image_path TEXT NULL,
  is_active BOOLEAN NOT NULL DEFAULT true,
  sort_order INTEGER NOT NULL DEFAULT 0,
  created_at TIMESTAMPTZ NOT NULL DEFAULT pg_catalog.now(),
  updated_at TIMESTAMPTZ NOT NULL DEFAULT pg_catalog.now(),

  CONSTRAINT interior_styles_slug_format CHECK (
    slug ~ '^[a-z0-9]+(-[a-z0-9]+)*$'
    AND pg_catalog.char_length(slug) BETWEEN 2 AND 80
  ),
  CONSTRAINT interior_styles_name_length CHECK (
    pg_catalog.char_length(pg_catalog.btrim(name)) BETWEEN 2 AND 80
  ),
  CONSTRAINT interior_styles_description_length CHECK (
    pg_catalog.char_length(pg_catalog.btrim(description)) BETWEEN 10 AND 500
  ),
  CONSTRAINT interior_styles_category_valid CHECK (
    category IN ('Indian', 'International', 'Aesthetic')
  ),
  CONSTRAINT interior_styles_image_path_valid CHECK (
    image_path IS NULL
    OR (
      pg_catalog.char_length(pg_catalog.btrim(image_path)) BETWEEN 1 AND 512
      AND pg_catalog.strpos(image_path, '..') = 0
      AND pg_catalog.left(image_path, 1) <> '/'
      AND image_path !~* '^https?://'
    )
  ),
  CONSTRAINT interior_styles_sort_order_non_negative CHECK (sort_order >= 0)
);

COMMENT ON TABLE public.interior_styles IS
  'Curated Indian, International, and Aesthetic interior design styles.';
COMMENT ON COLUMN public.interior_styles.is_active IS
  'Controls public catalog visibility; prefer setting false rather than deleting referenced styles.';

CREATE INDEX idx_interior_styles_active_category_sort
  ON public.interior_styles (category, sort_order, name)
  WHERE is_active = true;

CREATE TRIGGER trg_interior_styles_set_updated_at
  BEFORE UPDATE ON public.interior_styles
  FOR EACH ROW
  EXECUTE FUNCTION public.set_updated_at();

-- ---------------------------------------------------------------------------
-- 5. Table: public.projects (1:N from auth.users)
-- ---------------------------------------------------------------------------
-- Deletion & archival behavior:
--   - Prefer setting status = 'archived' for completed or paused user projects.
--   - Hard deleting a project cascades to child public.rooms rows; associated Storage objects must
--     be purged separately by trusted backend/worker jobs before or alongside deletion.
CREATE TABLE public.projects (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  user_id UUID NOT NULL REFERENCES auth.users(id) ON DELETE CASCADE,
  title TEXT NOT NULL,
  description TEXT NULL,
  status TEXT NOT NULL DEFAULT 'draft',
  created_at TIMESTAMPTZ NOT NULL DEFAULT pg_catalog.now(),
  updated_at TIMESTAMPTZ NOT NULL DEFAULT pg_catalog.now(),

  CONSTRAINT projects_title_length CHECK (
    pg_catalog.char_length(pg_catalog.btrim(title)) BETWEEN 1 AND 120
  ),
  CONSTRAINT projects_description_length CHECK (
    description IS NULL
    OR pg_catalog.char_length(description) <= 2000
  ),
  CONSTRAINT projects_status_valid CHECK (
    status IN ('draft', 'active', 'archived')
  )
);

COMMENT ON TABLE public.projects IS
  'User-owned interior design projects capable of organizing multiple rooms.';

CREATE INDEX idx_projects_user_id_updated_at
  ON public.projects (user_id, updated_at DESC);

CREATE INDEX idx_projects_user_id_status
  ON public.projects (user_id, status);

CREATE TRIGGER trg_projects_set_updated_at
  BEFORE UPDATE ON public.projects
  FOR EACH ROW
  EXECUTE FUNCTION public.set_updated_at();

-- ---------------------------------------------------------------------------
-- 6. Table: public.rooms (1:N from public.projects, optional FK to interior_styles)
-- ---------------------------------------------------------------------------
CREATE TABLE public.rooms (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  project_id UUID NOT NULL REFERENCES public.projects(id) ON DELETE CASCADE,
  name TEXT NOT NULL,
  room_type TEXT NOT NULL,
  original_image_path TEXT NULL,
  preferred_style_id UUID NULL REFERENCES public.interior_styles(id) ON DELETE RESTRICT,
  budget_min NUMERIC(12, 2) NULL,
  budget_max NUMERIC(12, 2) NULL,
  currency TEXT NOT NULL DEFAULT 'INR',
  design_notes TEXT NULL,
  created_at TIMESTAMPTZ NOT NULL DEFAULT pg_catalog.now(),
  updated_at TIMESTAMPTZ NOT NULL DEFAULT pg_catalog.now(),

  CONSTRAINT rooms_name_length CHECK (
    pg_catalog.char_length(pg_catalog.btrim(name)) BETWEEN 1 AND 120
  ),
  CONSTRAINT rooms_room_type_valid CHECK (
    room_type IN (
      'living_room',
      'bedroom',
      'kitchen',
      'dining_room',
      'home_office',
      'bathroom',
      'balcony',
      'other'
    )
  ),
  CONSTRAINT rooms_original_image_path_valid CHECK (
    original_image_path IS NULL
    OR (
      pg_catalog.char_length(pg_catalog.btrim(original_image_path)) BETWEEN 1 AND 512
      AND pg_catalog.strpos(original_image_path, '..') = 0
      AND pg_catalog.left(original_image_path, 1) <> '/'
      AND original_image_path !~* '^https?://'
    )
  ),
  CONSTRAINT rooms_budget_min_non_negative CHECK (
    budget_min IS NULL OR budget_min >= 0
  ),
  CONSTRAINT rooms_budget_max_non_negative CHECK (
    budget_max IS NULL OR budget_max >= 0
  ),
  CONSTRAINT rooms_budget_range_valid CHECK (
    budget_min IS NULL
    OR budget_max IS NULL
    OR budget_max >= budget_min
  ),
  CONSTRAINT rooms_currency_valid CHECK (
    currency IN ('INR', 'USD', 'EUR', 'GBP', 'AED', 'SGD')
  ),
  CONSTRAINT rooms_design_notes_length CHECK (
    design_notes IS NULL
    OR pg_catalog.char_length(design_notes) <= 2000
  )
);

COMMENT ON TABLE public.rooms IS
  'Individual spaces inside a user project with budget range, style preference, and private photo object key.';
COMMENT ON COLUMN public.rooms.original_image_path IS
  'Private Supabase Storage object key inside room-uploads; never an unrestricted public URL.';

CREATE INDEX idx_rooms_project_id_created_at
  ON public.rooms (project_id, created_at);

CREATE INDEX idx_rooms_preferred_style_id
  ON public.rooms (preferred_style_id)
  WHERE preferred_style_id IS NOT NULL;

CREATE TRIGGER trg_rooms_set_updated_at
  BEFORE UPDATE ON public.rooms
  FOR EACH ROW
  EXECUTE FUNCTION public.set_updated_at();
