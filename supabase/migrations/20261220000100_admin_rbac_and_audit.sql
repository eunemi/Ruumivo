-- Ruumivo Admin Authentication & Role-Based Access Control Migration (PART 13.2)
-- Forward-only, non-destructive migration designed for PostgreSQL 15+ / Supabase.
--
-- Scope:
--   1. Centralized RBAC tables (`admin_roles`, `admin_permissions`,
--      `admin_role_permissions`, `admin_user_roles`) and append-only `admin_audit_logs`.
--   2. Seed 4 initial roles (`SUPER_ADMIN`, `CATALOGUE_MANAGER`, `PRODUCT_EDITOR`,
--      `READ_ONLY_ANALYST`) and 31 granular permissions with strict deny-by-default mapping.
--      Sensitive AI/financial permissions (`ai.*`), permanent delete, and bulk import are
--      NOT granted by default to any role (must be explicitly authorized separately).
--   3. Protected-role mutation guard & append-only audit ledger trigger.
--   4. Concurrency-safe SECURITY DEFINER RPCs (`SET search_path = ''`):
--        - `bootstrap_initial_super_admin` (service_role only, one-time, verified email)
--        - `assign_admin_role_atomic` (service_role only, blocks self-assign & escalation)
--        - `revoke_admin_role_atomic` (service_role only, protects final active SUPER_ADMIN)
--        - `record_admin_audit_log` (service_role only, sanitized append-only events)
--        - `get_my_admin_access` & `current_user_has_admin_permission` (auth.uid()-scoped)
--        - `admin_has_permission` & `admin_can_edit_furniture_product` (service_role only)
--   5. Strict RLS & zero direct write grants for `anon`/`authenticated`.
--
-- Boundaries:
--   - Does NOT drop or replace `public.ai_admin_audit_events` (PART 12.13 intact).
--   - Does NOT create public admin registration, auto-promotion, or real admin accounts.
--   - Does NOT grant catalogue table write access to `anon`/`authenticated` (CRUD in PART 13.5).
--   - Does NOT store passwords, tokens, API keys, or user-editable profile role metadata.

-- ---------------------------------------------------------------------------
-- 1. Tables: admin_roles, admin_permissions, admin_role_permissions
-- ---------------------------------------------------------------------------
CREATE TABLE public.admin_roles (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  role_key TEXT NOT NULL UNIQUE,
  name TEXT NOT NULL,
  description TEXT NOT NULL,
  is_protected BOOLEAN NOT NULL DEFAULT false,
  is_active BOOLEAN NOT NULL DEFAULT true,
  created_at TIMESTAMPTZ NOT NULL DEFAULT pg_catalog.now(),
  updated_at TIMESTAMPTZ NOT NULL DEFAULT pg_catalog.now(),

  CONSTRAINT admin_roles_key_format CHECK (
    role_key ~ '^[A-Z][A-Z0-9_]{2,63}$'
  ),
  CONSTRAINT admin_roles_name_length CHECK (
    pg_catalog.char_length(pg_catalog.btrim(name)) BETWEEN 2 AND 100
  ),
  CONSTRAINT admin_roles_desc_length CHECK (
    pg_catalog.char_length(pg_catalog.btrim(description)) BETWEEN 5 AND 500
  )
);

CREATE TRIGGER trg_admin_roles_set_updated_at
  BEFORE UPDATE ON public.admin_roles
  FOR EACH ROW
  EXECUTE FUNCTION public.set_updated_at();

CREATE TABLE public.admin_permissions (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  permission_key TEXT NOT NULL UNIQUE,
  category TEXT NOT NULL,
  is_sensitive BOOLEAN NOT NULL DEFAULT false,
  description TEXT NOT NULL,
  created_at TIMESTAMPTZ NOT NULL DEFAULT pg_catalog.now(),

  CONSTRAINT admin_permissions_key_format CHECK (
    permission_key ~ '^[a-z][a-z0-9_]*(\.[a-z][a-z0-9_]*){1,3}$'
    AND permission_key !~ '\*'
  ),
  CONSTRAINT admin_permissions_category_valid CHECK (
    category IN ('admin', 'catalogue', 'ai')
  ),
  CONSTRAINT admin_permissions_desc_length CHECK (
    pg_catalog.char_length(pg_catalog.btrim(description)) BETWEEN 5 AND 300
  )
);

CREATE TABLE public.admin_role_permissions (
  role_id UUID NOT NULL REFERENCES public.admin_roles(id) ON DELETE RESTRICT,
  permission_id UUID NOT NULL REFERENCES public.admin_permissions(id) ON DELETE RESTRICT,
  created_at TIMESTAMPTZ NOT NULL DEFAULT pg_catalog.now(),
  PRIMARY KEY (role_id, permission_id)
);

-- ---------------------------------------------------------------------------
-- 2. Tables: admin_user_roles & append-only admin_audit_logs
-- ---------------------------------------------------------------------------
CREATE TABLE public.admin_user_roles (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  user_id UUID NOT NULL REFERENCES auth.users(id) ON DELETE RESTRICT,
  role_id UUID NOT NULL REFERENCES public.admin_roles(id) ON DELETE RESTRICT,
  assigned_by UUID NULL REFERENCES auth.users(id) ON DELETE SET NULL,
  assigned_at TIMESTAMPTZ NOT NULL DEFAULT pg_catalog.now(),
  revoked_at TIMESTAMPTZ NULL,
  revoked_by UUID NULL REFERENCES auth.users(id) ON DELETE SET NULL,
  expires_at TIMESTAMPTZ NULL,
  reason TEXT NOT NULL,

  CONSTRAINT admin_user_roles_revoked_after_assigned CHECK (
    revoked_at IS NULL OR revoked_at >= assigned_at
  ),
  CONSTRAINT admin_user_roles_expires_after_assigned CHECK (
    expires_at IS NULL OR expires_at > assigned_at
  ),
  CONSTRAINT admin_user_roles_reason_length CHECK (
    pg_catalog.char_length(pg_catalog.btrim(reason)) BETWEEN 3 AND 400
  )
);

-- Prevent duplicate active (non-revoked) role assignments per user/role pair.
CREATE UNIQUE INDEX uq_admin_user_roles_one_active
  ON public.admin_user_roles (user_id, role_id)
  WHERE revoked_at IS NULL;

CREATE INDEX idx_admin_user_roles_user_active
  ON public.admin_user_roles (user_id, expires_at)
  WHERE revoked_at IS NULL;

CREATE INDEX idx_admin_user_roles_role_active
  ON public.admin_user_roles (role_id)
  WHERE revoked_at IS NULL;

CREATE TABLE public.admin_audit_logs (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  actor_user_id UUID NULL REFERENCES auth.users(id) ON DELETE SET NULL,
  action TEXT NOT NULL,
  resource_type TEXT NOT NULL,
  resource_id TEXT NULL,
  request_id TEXT NULL,
  outcome TEXT NOT NULL,
  change_summary JSONB NULL,
  reason TEXT NOT NULL,
  created_at TIMESTAMPTZ NOT NULL DEFAULT pg_catalog.now(),

  CONSTRAINT admin_audit_action_valid CHECK (
    action ~ '^[a-z][a-z0-9_.-]{2,99}$'
  ),
  CONSTRAINT admin_audit_resource_type_valid CHECK (
    resource_type ~ '^[a-z][a-z0-9_.-]{1,63}$'
  ),
  CONSTRAINT admin_audit_resource_id_len CHECK (
    resource_id IS NULL OR pg_catalog.char_length(resource_id) <= 128
  ),
  CONSTRAINT admin_audit_request_id_len CHECK (
    request_id IS NULL OR pg_catalog.char_length(request_id) <= 128
  ),
  CONSTRAINT admin_audit_outcome_valid CHECK (
    outcome IN ('granted', 'denied', 'succeeded', 'failed')
  ),
  CONSTRAINT admin_audit_summary_safe CHECK (
    change_summary IS NULL
    OR (
      pg_catalog.jsonb_typeof(change_summary) = 'object'
      AND NOT public.jsonb_has_disallowed_persistence_content(change_summary)
    )
  ),
  CONSTRAINT admin_audit_reason_length CHECK (
    pg_catalog.char_length(pg_catalog.btrim(reason)) BETWEEN 3 AND 400
  )
);

CREATE INDEX idx_admin_audit_logs_created_at
  ON public.admin_audit_logs (created_at DESC);

CREATE INDEX idx_admin_audit_logs_actor_created
  ON public.admin_audit_logs (actor_user_id, created_at DESC)
  WHERE actor_user_id IS NOT NULL;

CREATE INDEX idx_admin_audit_logs_action_outcome
  ON public.admin_audit_logs (action, outcome, created_at DESC);

CREATE TRIGGER trg_admin_audit_logs_append_only
  BEFORE UPDATE OR DELETE ON public.admin_audit_logs
  FOR EACH ROW
  EXECUTE FUNCTION public.prevent_append_only_ledger_mutation();

-- Protect seeded core roles from accidental renaming, deactivation, or deletion.
CREATE OR REPLACE FUNCTION public.prevent_protected_admin_role_mutation()
RETURNS TRIGGER
LANGUAGE plpgsql
SET search_path = ''
AS $$
BEGIN
  IF TG_OP = 'DELETE' AND OLD.is_protected THEN
    RAISE EXCEPTION 'Protected admin role % cannot be deleted.', OLD.role_key
      USING ERRCODE = '23514';
  END IF;
  IF TG_OP = 'UPDATE' AND OLD.is_protected THEN
    IF NEW.role_key <> OLD.role_key OR NOT NEW.is_active OR NOT NEW.is_protected THEN
      RAISE EXCEPTION 'Protected admin role % identity/status cannot be altered.', OLD.role_key
        USING ERRCODE = '23514';
    END IF;
  END IF;
  IF TG_OP = 'DELETE' THEN
    RETURN OLD;
  END IF;
  RETURN NEW;
END;
$$;

CREATE TRIGGER trg_admin_roles_protect_core
  BEFORE UPDATE OR DELETE ON public.admin_roles
  FOR EACH ROW
  EXECUTE FUNCTION public.prevent_protected_admin_role_mutation();

-- ---------------------------------------------------------------------------
-- 3. Seed Roles (4) and Granular Permission Registry (31 — zero wildcards)
-- ---------------------------------------------------------------------------
INSERT INTO public.admin_roles (role_key, name, description, is_protected, is_active)
VALUES
  ('SUPER_ADMIN', 'Super Administrator', 'Authorized administrative role assignment, permission governance, audit review, and catalogue oversight.', true, true),
  ('CATALOGUE_MANAGER', 'Catalogue Manager', 'Manages categories, products, publication lifecycle, variants, media, attributes, brands, retailers, and offers.', true, true),
  ('PRODUCT_EDITOR', 'Product Editor', 'Creates and edits draft products and draft product variants, attributes, and media without publication rights.', true, true),
  ('READ_ONLY_ANALYST', 'Read-Only Analyst', 'Views permitted catalogue records and approved catalogue analytics without write privileges.', true, true)
ON CONFLICT (role_key) DO NOTHING;

INSERT INTO public.admin_permissions (permission_key, category, is_sensitive, description)
VALUES
  -- Administrative access (6)
  ('admin.access', 'admin', false, 'Baseline permission required to enter any administrative interface or API.'),
  ('admin.roles.read', 'admin', false, 'Read administrative roles, permission definitions, and role assignments.'),
  ('admin.roles.assign', 'admin', true, 'Assign authorized administrative roles to verified accounts.'),
  ('admin.roles.revoke', 'admin', true, 'Revoke administrative role assignments with last-Super-Admin protection.'),
  ('admin.permissions.manage', 'admin', true, 'Manage role-to-permission mappings for non-protected policies.'),
  ('admin.audit.read', 'admin', true, 'Read append-only administrative audit logs.'),
  -- Catalogue access (2)
  ('catalogue.read', 'catalogue', false, 'Read internal catalogue records including drafts and provenance metadata.'),
  ('catalogue.analytics.read', 'catalogue', false, 'Read approved aggregated catalogue operational analytics.'),
  -- Category management (3)
  ('catalogue.categories.create', 'catalogue', false, 'Create furniture categories and subcategories.'),
  ('catalogue.categories.update', 'catalogue', false, 'Update furniture category metadata and ordering.'),
  ('catalogue.categories.archive', 'catalogue', false, 'Deactivate or archive furniture categories safely.'),
  -- Product management (6)
  ('catalogue.products.create', 'catalogue', false, 'Create canonical furniture product drafts.'),
  ('catalogue.products.update_draft', 'catalogue', false, 'Edit draft furniture products and draft-scoped records.'),
  ('catalogue.products.update_published', 'catalogue', false, 'Edit currently published furniture products and linked records.'),
  ('catalogue.products.publish', 'catalogue', true, 'Publish eligible furniture products into the public catalogue.'),
  ('catalogue.products.archive', 'catalogue', false, 'Archive furniture products to remove them from public view.'),
  ('catalogue.products.delete', 'catalogue', true, 'Permanently delete unreferenced furniture product records.'),
  -- Variants, media, attributes, brands, retailers, offers, import (7)
  ('catalogue.variants.manage', 'catalogue', false, 'Manage furniture product variants within product-status permission scope.'),
  ('catalogue.media.manage', 'catalogue', false, 'Manage furniture product image metadata within product-status permission scope.'),
  ('catalogue.attributes.manage', 'catalogue', false, 'Manage furniture attribute definitions and typed values within scope.'),
  ('catalogue.brands.manage', 'catalogue', false, 'Manage furniture brand records and provenance status.'),
  ('catalogue.retailers.manage', 'catalogue', false, 'Manage external retailer metadata and approved destination hosts.'),
  ('catalogue.offers.manage', 'catalogue', false, 'Manage retailer offers, prices, availability, and freshness timestamps.'),
  ('catalogue.import.execute', 'catalogue', true, 'Execute authorized bulk catalogue import pipelines.'),
  -- Sensitive AI & financial operations (7 — explicitly unassigned by default)
  ('ai.usage.read', 'ai', true, 'Read global AI cost monitoring snapshots and spending alerts.'),
  ('ai.pricing.manage', 'ai', true, 'Verify or update versioned AI provider pricing tariffs.'),
  ('ai.quotas.manage', 'ai', true, 'Manage user AI generation quota policies and entitlements.'),
  ('ai.credits.manage', 'ai', true, 'Issue or adjust internal non-monetary AI generation credits.'),
  ('ai.budgets.manage', 'ai', true, 'Modify global daily or monthly AI spending ceilings.'),
  ('ai.execution.disable', 'ai', true, 'Activate emergency kill-switch to disable AI execution.'),
  ('ai.execution.enable', 'ai', true, 'Re-enable AI execution after mandatory readiness approvals.')
ON CONFLICT (permission_key) DO NOTHING;

-- Default least-privilege role-permission matrix.
-- Intentionally EXCLUDES `catalogue.products.delete`, `catalogue.import.execute`, and ALL `ai.*`
-- sensitive permissions from every default role until explicitly authorized.
INSERT INTO public.admin_role_permissions (role_id, permission_id)
SELECT r.id, p.id
FROM (
  VALUES
    -- SUPER_ADMIN (governance + catalogue oversight; sensitive AI/delete/import separately authorized)
    ('SUPER_ADMIN', 'admin.access'),
    ('SUPER_ADMIN', 'admin.roles.read'),
    ('SUPER_ADMIN', 'admin.roles.assign'),
    ('SUPER_ADMIN', 'admin.roles.revoke'),
    ('SUPER_ADMIN', 'admin.permissions.manage'),
    ('SUPER_ADMIN', 'admin.audit.read'),
    ('SUPER_ADMIN', 'catalogue.read'),
    ('SUPER_ADMIN', 'catalogue.analytics.read'),
    ('SUPER_ADMIN', 'catalogue.categories.create'),
    ('SUPER_ADMIN', 'catalogue.categories.update'),
    ('SUPER_ADMIN', 'catalogue.categories.archive'),
    ('SUPER_ADMIN', 'catalogue.products.create'),
    ('SUPER_ADMIN', 'catalogue.products.update_draft'),
    ('SUPER_ADMIN', 'catalogue.products.update_published'),
    ('SUPER_ADMIN', 'catalogue.products.publish'),
    ('SUPER_ADMIN', 'catalogue.products.archive'),
    ('SUPER_ADMIN', 'catalogue.variants.manage'),
    ('SUPER_ADMIN', 'catalogue.media.manage'),
    ('SUPER_ADMIN', 'catalogue.attributes.manage'),
    ('SUPER_ADMIN', 'catalogue.brands.manage'),
    ('SUPER_ADMIN', 'catalogue.retailers.manage'),
    ('SUPER_ADMIN', 'catalogue.offers.manage'),
    -- CATALOGUE_MANAGER (full non-destructive catalogue lifecycle; zero role or AI permissions)
    ('CATALOGUE_MANAGER', 'admin.access'),
    ('CATALOGUE_MANAGER', 'catalogue.read'),
    ('CATALOGUE_MANAGER', 'catalogue.analytics.read'),
    ('CATALOGUE_MANAGER', 'catalogue.categories.create'),
    ('CATALOGUE_MANAGER', 'catalogue.categories.update'),
    ('CATALOGUE_MANAGER', 'catalogue.categories.archive'),
    ('CATALOGUE_MANAGER', 'catalogue.products.create'),
    ('CATALOGUE_MANAGER', 'catalogue.products.update_draft'),
    ('CATALOGUE_MANAGER', 'catalogue.products.update_published'),
    ('CATALOGUE_MANAGER', 'catalogue.products.publish'),
    ('CATALOGUE_MANAGER', 'catalogue.products.archive'),
    ('CATALOGUE_MANAGER', 'catalogue.variants.manage'),
    ('CATALOGUE_MANAGER', 'catalogue.media.manage'),
    ('CATALOGUE_MANAGER', 'catalogue.attributes.manage'),
    ('CATALOGUE_MANAGER', 'catalogue.brands.manage'),
    ('CATALOGUE_MANAGER', 'catalogue.retailers.manage'),
    ('CATALOGUE_MANAGER', 'catalogue.offers.manage'),
    -- PRODUCT_EDITOR (draft products and draft-scoped records ONLY; zero publish/offers/roles/AI)
    ('PRODUCT_EDITOR', 'admin.access'),
    ('PRODUCT_EDITOR', 'catalogue.read'),
    ('PRODUCT_EDITOR', 'catalogue.products.create'),
    ('PRODUCT_EDITOR', 'catalogue.products.update_draft'),
    ('PRODUCT_EDITOR', 'catalogue.variants.manage'),
    ('PRODUCT_EDITOR', 'catalogue.media.manage'),
    ('PRODUCT_EDITOR', 'catalogue.attributes.manage'),
    -- READ_ONLY_ANALYST (read-only catalogue & analytics; zero mutations or AI financials)
    ('READ_ONLY_ANALYST', 'admin.access'),
    ('READ_ONLY_ANALYST', 'catalogue.read'),
    ('READ_ONLY_ANALYST', 'catalogue.analytics.read')
) AS m(role_key, permission_key)
INNER JOIN public.admin_roles AS r ON r.role_key = m.role_key
INNER JOIN public.admin_permissions AS p ON p.permission_key = m.permission_key
ON CONFLICT (role_id, permission_id) DO NOTHING;

-- ---------------------------------------------------------------------------
-- 4. Authoritative Permission Resolution Helpers (SECURITY DEFINER, locked search_path)
-- ---------------------------------------------------------------------------
CREATE OR REPLACE FUNCTION public.admin_has_permission(
  p_user_id UUID,
  p_permission_key TEXT
)
RETURNS BOOLEAN
LANGUAGE sql
STABLE
SECURITY DEFINER
SET search_path = ''
AS $$
  SELECT CASE
    WHEN p_user_id IS NULL OR p_permission_key IS NULL OR p_permission_key !~ '^[a-z][a-z0-9_]*(\.[a-z][a-z0-9_]*){1,3}$'
      THEN false
    ELSE EXISTS (
      SELECT 1
      FROM public.admin_user_roles AS ur
      INNER JOIN public.admin_roles AS r ON r.id = ur.role_id
      INNER JOIN public.admin_role_permissions AS rp ON rp.role_id = r.id
      INNER JOIN public.admin_permissions AS p ON p.id = rp.permission_id
      WHERE ur.user_id = p_user_id
        AND ur.revoked_at IS NULL
        AND (ur.expires_at IS NULL OR ur.expires_at > pg_catalog.now())
        AND r.is_active = true
        AND p.permission_key = p_permission_key
    )
  END;
$$;

CREATE OR REPLACE FUNCTION public.current_user_has_admin_permission(
  p_permission_key TEXT
)
RETURNS BOOLEAN
LANGUAGE sql
STABLE
SECURITY DEFINER
SET search_path = ''
AS $$
  SELECT public.admin_has_permission((SELECT auth.uid()), p_permission_key);
$$;

CREATE OR REPLACE FUNCTION public.get_my_admin_access()
RETURNS JSONB
LANGUAGE plpgsql
STABLE
SECURITY DEFINER
SET search_path = ''
AS $$
DECLARE
  v_uid UUID := (SELECT auth.uid());
  v_roles JSONB;
  v_perms JSONB;
  v_has_access BOOLEAN;
BEGIN
  IF v_uid IS NULL THEN
    RETURN jsonb_build_object(
      'is_admin', false,
      'roles', '[]'::jsonb,
      'permissions', '[]'::jsonb
    );
  END IF;

  SELECT COALESCE(jsonb_agg(DISTINCT r.role_key ORDER BY r.role_key), '[]'::jsonb)
  INTO v_roles
  FROM public.admin_user_roles AS ur
  INNER JOIN public.admin_roles AS r ON r.id = ur.role_id
  WHERE ur.user_id = v_uid
    AND ur.revoked_at IS NULL
    AND (ur.expires_at IS NULL OR ur.expires_at > pg_catalog.now())
    AND r.is_active = true;

  SELECT COALESCE(jsonb_agg(DISTINCT p.permission_key ORDER BY p.permission_key), '[]'::jsonb)
  INTO v_perms
  FROM public.admin_user_roles AS ur
  INNER JOIN public.admin_roles AS r ON r.id = ur.role_id
  INNER JOIN public.admin_role_permissions AS rp ON rp.role_id = r.id
  INNER JOIN public.admin_permissions AS p ON p.id = rp.permission_id
  WHERE ur.user_id = v_uid
    AND ur.revoked_at IS NULL
    AND (ur.expires_at IS NULL OR ur.expires_at > pg_catalog.now())
    AND r.is_active = true;

  v_has_access := (v_perms ? 'admin.access');
  IF NOT v_has_access THEN
    RETURN jsonb_build_object(
      'is_admin', false,
      'roles', '[]'::jsonb,
      'permissions', '[]'::jsonb
    );
  END IF;

  RETURN jsonb_build_object(
    'is_admin', true,
    'roles', v_roles,
    'permissions', v_perms
  );
END;
$$;

-- Prevents PRODUCT_EDITOR from modifying published/archived products indirectly via variants/media/attributes/offers.
CREATE OR REPLACE FUNCTION public.admin_can_edit_furniture_product(
  p_user_id UUID,
  p_product_id UUID,
  p_sub_permission TEXT
)
RETURNS BOOLEAN
LANGUAGE plpgsql
STABLE
SECURITY DEFINER
SET search_path = ''
AS $$
DECLARE
  v_status TEXT;
BEGIN
  IF NOT public.admin_has_permission(p_user_id, 'admin.access') THEN
    RETURN false;
  END IF;
  IF NOT public.admin_has_permission(p_user_id, p_sub_permission) THEN
    RETURN false;
  END IF;

  SELECT fp.publication_status INTO v_status
  FROM public.furniture_products AS fp
  WHERE fp.id = p_product_id;

  IF NOT FOUND THEN
    RETURN false;
  END IF;

  IF v_status = 'draft' THEN
    RETURN public.admin_has_permission(p_user_id, 'catalogue.products.update_draft');
  END IF;

  RETURN public.admin_has_permission(p_user_id, 'catalogue.products.update_published');
END;
$$;

-- ---------------------------------------------------------------------------
-- 5. Transactional, Concurrency-Safe Admin Provisioning, Assignment, Revocation & Audit RPCs
-- ---------------------------------------------------------------------------
CREATE OR REPLACE FUNCTION public.record_admin_audit_log(
  p_actor_user_id UUID,
  p_action TEXT,
  p_resource_type TEXT,
  p_resource_id TEXT,
  p_request_id TEXT,
  p_outcome TEXT,
  p_change_summary JSONB,
  p_reason TEXT
)
RETURNS UUID
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = ''
AS $$
DECLARE
  v_id UUID;
BEGIN
  INSERT INTO public.admin_audit_logs (
    actor_user_id, action, resource_type, resource_id,
    request_id, outcome, change_summary, reason
  )
  VALUES (
    p_actor_user_id, p_action, p_resource_type, p_resource_id,
    p_request_id, p_outcome, p_change_summary, pg_catalog.btrim(p_reason)
  )
  RETURNING id INTO v_id;
  RETURN v_id;
END;
$$;

CREATE OR REPLACE FUNCTION public.bootstrap_initial_super_admin(
  p_target_user_id UUID,
  p_reason TEXT
)
RETURNS JSONB
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = ''
AS $$
DECLARE
  v_role_id UUID;
  v_confirmed_at TIMESTAMPTZ;
  v_existing_count INTEGER;
  v_assignment_id UUID;
BEGIN
  IF p_target_user_id IS NULL THEN
    RETURN jsonb_build_object('outcome', 'invalid_target_user');
  END IF;
  IF p_reason IS NULL OR pg_catalog.char_length(pg_catalog.btrim(p_reason)) < 3 THEN
    RETURN jsonb_build_object('outcome', 'invalid_reason');
  END IF;

  -- Serialize all bootstrap/assignment/revocation operations globally.
  PERFORM pg_catalog.pg_advisory_xact_lock(
    pg_catalog.hashtext('public.admin_user_roles.governance')
  );

  SELECT id INTO v_role_id
  FROM public.admin_roles
  WHERE role_key = 'SUPER_ADMIN' AND is_active = true;

  IF NOT FOUND THEN
    RETURN jsonb_build_object('outcome', 'super_admin_role_missing');
  END IF;

  SELECT COUNT(*) INTO v_existing_count
  FROM public.admin_user_roles AS ur
  WHERE ur.role_id = v_role_id
    AND ur.revoked_at IS NULL
    AND (ur.expires_at IS NULL OR ur.expires_at > pg_catalog.now());

  IF v_existing_count > 0 THEN
    PERFORM public.record_admin_audit_log(
      NULL, 'admin.bootstrap_super_admin', 'admin_user_roles', p_target_user_id::text,
      NULL, 'denied', jsonb_build_object('existing_super_admins', v_existing_count),
      'Duplicate initial SUPER_ADMIN bootstrap blocked.'
    );
    RETURN jsonb_build_object('outcome', 'already_bootstrapped');
  END IF;

  SELECT email_confirmed_at INTO v_confirmed_at
  FROM auth.users
  WHERE id = p_target_user_id;

  IF NOT FOUND THEN
    RETURN jsonb_build_object('outcome', 'target_user_not_found');
  END IF;
  IF v_confirmed_at IS NULL THEN
    RETURN jsonb_build_object('outcome', 'target_email_unverified');
  END IF;

  INSERT INTO public.admin_user_roles (user_id, role_id, assigned_by, reason)
  VALUES (p_target_user_id, v_role_id, NULL, pg_catalog.btrim(p_reason))
  RETURNING id INTO v_assignment_id;

  PERFORM public.record_admin_audit_log(
    NULL, 'admin.bootstrap_super_admin', 'admin_user_roles', v_assignment_id::text,
    NULL, 'succeeded',
    jsonb_build_object('target_user_id', p_target_user_id, 'role_key', 'SUPER_ADMIN'),
    pg_catalog.btrim(p_reason)
  );

  RETURN jsonb_build_object(
    'outcome', 'bootstrapped',
    'assignment_id', v_assignment_id,
    'target_user_id', p_target_user_id,
    'role_key', 'SUPER_ADMIN'
  );
END;
$$;

CREATE OR REPLACE FUNCTION public.assign_admin_role_atomic(
  p_actor_user_id UUID,
  p_target_user_id UUID,
  p_role_key TEXT,
  p_reason TEXT,
  p_expires_at TIMESTAMPTZ DEFAULT NULL,
  p_request_id TEXT DEFAULT NULL
)
RETURNS JSONB
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = ''
AS $$
DECLARE
  v_role public.admin_roles%ROWTYPE;
  v_existing public.admin_user_roles%ROWTYPE;
  v_missing_perm_count INTEGER;
  v_assignment_id UUID;
  v_target_confirmed TIMESTAMPTZ;
BEGIN
  IF p_actor_user_id IS NULL OR p_target_user_id IS NULL THEN
    RETURN jsonb_build_object('outcome', 'invalid_user_id');
  END IF;
  IF p_reason IS NULL OR pg_catalog.char_length(pg_catalog.btrim(p_reason)) < 3 THEN
    RETURN jsonb_build_object('outcome', 'invalid_reason');
  END IF;
  IF p_expires_at IS NOT NULL AND p_expires_at <= pg_catalog.now() THEN
    RETURN jsonb_build_object('outcome', 'invalid_expiration');
  END IF;

  PERFORM pg_catalog.pg_advisory_xact_lock(
    pg_catalog.hashtext('public.admin_user_roles.governance')
  );

  -- Revalidate actor authority at transaction boundary.
  IF NOT public.admin_has_permission(p_actor_user_id, 'admin.roles.assign') THEN
    PERFORM public.record_admin_audit_log(
      p_actor_user_id, 'admin.role.assign', 'admin_user_roles', p_target_user_id::text,
      p_request_id, 'denied', jsonb_build_object('role_key', p_role_key),
      'Actor lacks admin.roles.assign permission.'
    );
    RETURN jsonb_build_object('outcome', 'forbidden');
  END IF;

  -- Block self-assignment to prevent privilege escalation / self-extension.
  IF p_actor_user_id = p_target_user_id THEN
    PERFORM public.record_admin_audit_log(
      p_actor_user_id, 'admin.role.assign', 'admin_user_roles', p_target_user_id::text,
      p_request_id, 'denied', jsonb_build_object('role_key', p_role_key),
      'Self-assignment of administrative roles is prohibited.'
    );
    RETURN jsonb_build_object('outcome', 'self_assignment_blocked');
  END IF;

  SELECT * INTO v_role FROM public.admin_roles WHERE role_key = p_role_key AND is_active = true;
  IF NOT FOUND THEN
    RETURN jsonb_build_object('outcome', 'role_not_found');
  END IF;

  -- Actor must hold every permission included in the target role (no upward escalation).
  SELECT COUNT(*) INTO v_missing_perm_count
  FROM public.admin_role_permissions AS rp
  INNER JOIN public.admin_permissions AS p ON p.id = rp.permission_id
  WHERE rp.role_id = v_role.id
    AND NOT public.admin_has_permission(p_actor_user_id, p.permission_key);

  IF v_missing_perm_count > 0 THEN
    PERFORM public.record_admin_audit_log(
      p_actor_user_id, 'admin.role.assign', 'admin_user_roles', p_target_user_id::text,
      p_request_id, 'denied',
      jsonb_build_object('role_key', p_role_key, 'missing_permissions', v_missing_perm_count),
      'Cannot assign role exceeding actor permissions.'
    );
    RETURN jsonb_build_object('outcome', 'privilege_escalation_blocked');
  END IF;

  SELECT email_confirmed_at INTO v_target_confirmed FROM auth.users WHERE id = p_target_user_id;
  IF NOT FOUND THEN
    RETURN jsonb_build_object('outcome', 'target_user_not_found');
  END IF;
  IF v_target_confirmed IS NULL THEN
    RETURN jsonb_build_object('outcome', 'target_email_unverified');
  END IF;

  SELECT * INTO v_existing
  FROM public.admin_user_roles
  WHERE user_id = p_target_user_id
    AND role_id = v_role.id
    AND revoked_at IS NULL
  LIMIT 1;

  IF FOUND THEN
    IF v_existing.expires_at IS NULL OR v_existing.expires_at > pg_catalog.now() THEN
      RETURN jsonb_build_object(
        'outcome', 'already_assigned',
        'assignment_id', v_existing.id,
        'role_key', p_role_key
      );
    END IF;
    -- Close out stale expired row before issuing new assignment under partial unique index.
    UPDATE public.admin_user_roles
    SET revoked_at = pg_catalog.now(),
        revoked_by = p_actor_user_id
    WHERE id = v_existing.id;
  END IF;

  INSERT INTO public.admin_user_roles (
    user_id, role_id, assigned_by, expires_at, reason
  )
  VALUES (
    p_target_user_id, v_role.id, p_actor_user_id, p_expires_at, pg_catalog.btrim(p_reason)
  )
  RETURNING id INTO v_assignment_id;

  PERFORM public.record_admin_audit_log(
    p_actor_user_id, 'admin.role.assign', 'admin_user_roles', v_assignment_id::text,
    p_request_id, 'succeeded',
    jsonb_build_object(
      'target_user_id', p_target_user_id,
      'role_key', p_role_key,
      'expires_at', p_expires_at
    ),
    pg_catalog.btrim(p_reason)
  );

  RETURN jsonb_build_object(
    'outcome', 'assigned',
    'assignment_id', v_assignment_id,
    'target_user_id', p_target_user_id,
    'role_key', p_role_key,
    'expires_at', p_expires_at
  );
END;
$$;

CREATE OR REPLACE FUNCTION public.revoke_admin_role_atomic(
  p_actor_user_id UUID,
  p_target_user_id UUID,
  p_assignment_id UUID,
  p_reason TEXT,
  p_request_id TEXT DEFAULT NULL
)
RETURNS JSONB
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = ''
AS $$
DECLARE
  v_row public.admin_user_roles%ROWTYPE;
  v_role public.admin_roles%ROWTYPE;
  v_remaining_super_admins INTEGER;
BEGIN
  IF p_actor_user_id IS NULL OR p_target_user_id IS NULL OR p_assignment_id IS NULL THEN
    RETURN jsonb_build_object('outcome', 'invalid_identifier');
  END IF;
  IF p_reason IS NULL OR pg_catalog.char_length(pg_catalog.btrim(p_reason)) < 3 THEN
    RETURN jsonb_build_object('outcome', 'invalid_reason');
  END IF;

  -- Global advisory lock prevents simultaneous revocations from removing the final SUPER_ADMIN.
  PERFORM pg_catalog.pg_advisory_xact_lock(
    pg_catalog.hashtext('public.admin_user_roles.governance')
  );

  IF NOT public.admin_has_permission(p_actor_user_id, 'admin.roles.revoke') THEN
    PERFORM public.record_admin_audit_log(
      p_actor_user_id, 'admin.role.revoke', 'admin_user_roles', p_assignment_id::text,
      p_request_id, 'denied', jsonb_build_object('target_user_id', p_target_user_id),
      'Actor lacks admin.roles.revoke permission.'
    );
    RETURN jsonb_build_object('outcome', 'forbidden');
  END IF;

  SELECT * INTO v_row
  FROM public.admin_user_roles
  WHERE id = p_assignment_id AND user_id = p_target_user_id
  FOR UPDATE;

  IF NOT FOUND THEN
    RETURN jsonb_build_object('outcome', 'not_found');
  END IF;

  IF v_row.revoked_at IS NOT NULL THEN
    RETURN jsonb_build_object(
      'outcome', 'already_revoked',
      'assignment_id', v_row.id
    );
  END IF;

  SELECT * INTO v_role FROM public.admin_roles WHERE id = v_row.role_id;

  IF v_role.role_key = 'SUPER_ADMIN' THEN
    SELECT COUNT(*) INTO v_remaining_super_admins
    FROM public.admin_user_roles AS ur
    INNER JOIN public.admin_roles AS r ON r.id = ur.role_id
    WHERE r.role_key = 'SUPER_ADMIN'
      AND r.is_active = true
      AND ur.id <> v_row.id
      AND ur.revoked_at IS NULL
      AND (ur.expires_at IS NULL OR ur.expires_at > pg_catalog.now());

    IF v_remaining_super_admins < 1 THEN
      PERFORM public.record_admin_audit_log(
        p_actor_user_id, 'admin.role.revoke', 'admin_user_roles', v_row.id::text,
        p_request_id, 'denied',
        jsonb_build_object('target_user_id', p_target_user_id, 'role_key', 'SUPER_ADMIN'),
        'Cannot revoke final active eligible SUPER_ADMIN.'
      );
      RETURN jsonb_build_object('outcome', 'last_super_admin_protected');
    END IF;
  END IF;

  UPDATE public.admin_user_roles
  SET revoked_at = pg_catalog.now(),
      revoked_by = p_actor_user_id
  WHERE id = v_row.id;

  PERFORM public.record_admin_audit_log(
    p_actor_user_id, 'admin.role.revoke', 'admin_user_roles', v_row.id::text,
    p_request_id, 'succeeded',
    jsonb_build_object('target_user_id', p_target_user_id, 'role_key', v_role.role_key),
    pg_catalog.btrim(p_reason)
  );

  RETURN jsonb_build_object(
    'outcome', 'revoked',
    'assignment_id', v_row.id,
    'target_user_id', p_target_user_id,
    'role_key', v_role.role_key
  );
END;
$$;

-- ---------------------------------------------------------------------------
-- 6. Strict RLS, Least-Privilege Grants & Function Execution Privileges
-- ---------------------------------------------------------------------------
DO $$
DECLARE
  v_tbl TEXT;
BEGIN
  FOREACH v_tbl IN ARRAY ARRAY[
    'public.admin_roles',
    'public.admin_permissions',
    'public.admin_role_permissions',
    'public.admin_user_roles',
    'public.admin_audit_logs'
  ]
  LOOP
    EXECUTE pg_catalog.format('ALTER TABLE %s ENABLE ROW LEVEL SECURITY;', v_tbl);
    EXECUTE pg_catalog.format('REVOKE ALL ON TABLE %s FROM PUBLIC, anon, authenticated;', v_tbl);
  END LOOP;
END;
$$;

-- Zero write grants for anon/authenticated. Read grants strictly gated by RLS below.
GRANT SELECT ON TABLE public.admin_roles TO authenticated;
GRANT SELECT ON TABLE public.admin_permissions TO authenticated;
GRANT SELECT ON TABLE public.admin_role_permissions TO authenticated;
GRANT SELECT (id, user_id, role_id, assigned_by, assigned_at, revoked_at, revoked_by, expires_at)
  ON TABLE public.admin_user_roles TO authenticated;
GRANT SELECT ON TABLE public.admin_audit_logs TO authenticated;

CREATE POLICY admin_roles_select_authorized
  ON public.admin_roles FOR SELECT TO authenticated
  USING (public.current_user_has_admin_permission('admin.roles.read'));

CREATE POLICY admin_permissions_select_authorized
  ON public.admin_permissions FOR SELECT TO authenticated
  USING (public.current_user_has_admin_permission('admin.roles.read'));

CREATE POLICY admin_role_permissions_select_authorized
  ON public.admin_role_permissions FOR SELECT TO authenticated
  USING (public.current_user_has_admin_permission('admin.roles.read'));

CREATE POLICY admin_user_roles_select_own_or_authorized
  ON public.admin_user_roles FOR SELECT TO authenticated
  USING (
    (SELECT auth.uid()) = user_id
    OR public.current_user_has_admin_permission('admin.roles.read')
  );

CREATE POLICY admin_audit_logs_select_authorized
  ON public.admin_audit_logs FOR SELECT TO authenticated
  USING (public.current_user_has_admin_permission('admin.audit.read'));

-- Lock down SECURITY DEFINER function execution grants explicitly.
REVOKE ALL ON FUNCTION public.prevent_protected_admin_role_mutation() FROM PUBLIC, anon, authenticated;
REVOKE ALL ON FUNCTION public.admin_has_permission(UUID, TEXT) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.admin_has_permission(UUID, TEXT) TO service_role;

REVOKE ALL ON FUNCTION public.current_user_has_admin_permission(TEXT) FROM PUBLIC, anon;
GRANT EXECUTE ON FUNCTION public.current_user_has_admin_permission(TEXT) TO authenticated, service_role;

REVOKE ALL ON FUNCTION public.get_my_admin_access() FROM PUBLIC, anon;
GRANT EXECUTE ON FUNCTION public.get_my_admin_access() TO authenticated, service_role;

REVOKE ALL ON FUNCTION public.admin_can_edit_furniture_product(UUID, UUID, TEXT) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.admin_can_edit_furniture_product(UUID, UUID, TEXT) TO service_role;

REVOKE ALL ON FUNCTION public.record_admin_audit_log(UUID, TEXT, TEXT, TEXT, TEXT, TEXT, JSONB, TEXT) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.record_admin_audit_log(UUID, TEXT, TEXT, TEXT, TEXT, TEXT, JSONB, TEXT) TO service_role;

REVOKE ALL ON FUNCTION public.bootstrap_initial_super_admin(UUID, TEXT) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.bootstrap_initial_super_admin(UUID, TEXT) TO service_role;

REVOKE ALL ON FUNCTION public.assign_admin_role_atomic(UUID, UUID, TEXT, TEXT, TIMESTAMPTZ, TEXT) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.assign_admin_role_atomic(UUID, UUID, TEXT, TEXT, TIMESTAMPTZ, TEXT) TO service_role;

REVOKE ALL ON FUNCTION public.revoke_admin_role_atomic(UUID, UUID, UUID, TEXT, TEXT) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.revoke_admin_role_atomic(UUID, UUID, UUID, TEXT, TEXT) TO service_role;
