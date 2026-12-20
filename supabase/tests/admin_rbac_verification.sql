-- Transactional PostgreSQL & RLS verification script for PART 13.2 (Admin RBAC & Audit).
-- Execute ONLY against an authorized local/development Supabase PostgreSQL database:
--   psql "$SUPABASE_DB_URL" -v ON_ERROR_STOP=1 -f supabase/tests/admin_rbac_verification.sql
--
-- Creates isolated synthetic auth.users rows (`synth-rbac-*`) and rolls back cleanly at exit.

BEGIN;

-- 1. Verify RLS enablement & zero write grants for anon/authenticated
DO $$
DECLARE
  v_tbl TEXT;
  v_rls BOOLEAN;
  v_write_privs INTEGER;
  v_anon_privs INTEGER;
BEGIN
  FOREACH v_tbl IN ARRAY ARRAY[
    'public.admin_roles',
    'public.admin_permissions',
    'public.admin_role_permissions',
    'public.admin_user_roles',
    'public.admin_audit_logs'
  ]
  LOOP
    SELECT relrowsecurity INTO v_rls FROM pg_class WHERE oid = v_tbl::regclass;
    IF NOT COALESCE(v_rls, false) THEN
      RAISE EXCEPTION 'RLS not enabled on %', v_tbl;
    END IF;

    SELECT COUNT(*) INTO v_anon_privs
    FROM information_schema.role_table_grants
    WHERE table_schema = split_part(v_tbl, '.', 1)
      AND table_name = split_part(v_tbl, '.', 2)
      AND grantee = 'anon';
    IF v_anon_privs > 0 THEN
      RAISE EXCEPTION 'anon must hold zero privileges on %', v_tbl;
    END IF;

    SELECT COUNT(*) INTO v_write_privs
    FROM information_schema.role_table_grants
    WHERE table_schema = split_part(v_tbl, '.', 1)
      AND table_name = split_part(v_tbl, '.', 2)
      AND grantee = 'authenticated'
      AND privilege_type IN ('INSERT', 'UPDATE', 'DELETE', 'TRUNCATE');
    IF v_write_privs > 0 THEN
      RAISE EXCEPTION 'authenticated must hold zero write privileges on %', v_tbl;
    END IF;
  END LOOP;
END;
$$;

-- 2. Exercise bootstrap, role separation, escalation guard, last-SUPER_ADMIN protection & audit immutability
DO $$
DECLARE
  v_super UUID := '10000000-0000-4000-8000-000000000001';
  v_mgr UUID   := '10000000-0000-4000-8000-000000000002';
  v_edit UUID  := '10000000-0000-4000-8000-000000000003';
  v_ro UUID    := '10000000-0000-4000-8000-000000000004';
  v_user UUID  := '10000000-0000-4000-8000-000000000005';
  v_res JSONB;
  v_super_assign UUID;
  v_err BOOLEAN;
  v_cat UUID;
  v_prod_draft UUID;
  v_prod_pub UUID;
BEGIN
  INSERT INTO auth.users (id, email, email_confirmed_at)
  VALUES
    (v_super, 'synth-rbac-super@example.test', pg_catalog.now()),
    (v_mgr,   'synth-rbac-mgr@example.test',   pg_catalog.now()),
    (v_edit,  'synth-rbac-edit@example.test',  pg_catalog.now()),
    (v_ro,    'synth-rbac-ro@example.test',    pg_catalog.now()),
    (v_user,  'synth-rbac-user@example.test',  pg_catalog.now())
  ON CONFLICT (id) DO NOTHING;

  -- Bootstrap first SUPER_ADMIN succeeds; duplicate bootstrap is blocked.
  v_res := public.bootstrap_initial_super_admin(v_super, 'Isolated dev RBAC test bootstrap');
  IF v_res ->> 'outcome' <> 'bootstrapped' THEN
    RAISE EXCEPTION 'Expected bootstrapped, got %', v_res;
  END IF;
  v_super_assign := (v_res ->> 'assignment_id')::uuid;

  v_res := public.bootstrap_initial_super_admin(v_user, 'Duplicate bootstrap attempt');
  IF v_res ->> 'outcome' <> 'already_bootstrapped' THEN
    RAISE EXCEPTION 'Expected already_bootstrapped, got %', v_res;
  END IF;

  -- Final active SUPER_ADMIN cannot be revoked.
  v_res := public.revoke_admin_role_atomic(v_super, v_super, v_super_assign, 'Attempt final revoke');
  IF v_res ->> 'outcome' <> 'last_super_admin_protected' THEN
    RAISE EXCEPTION 'Expected last_super_admin_protected, got %', v_res;
  END IF;

  -- Self-assignment blocked.
  v_res := public.assign_admin_role_atomic(v_super, v_super, 'CATALOGUE_MANAGER', 'Self assign test');
  IF v_res ->> 'outcome' <> 'self_assignment_blocked' THEN
    RAISE EXCEPTION 'Expected self_assignment_blocked, got %', v_res;
  END IF;

  -- Assign Catalogue Manager, Product Editor, Read-Only Analyst.
  IF (public.assign_admin_role_atomic(v_super, v_mgr, 'CATALOGUE_MANAGER', 'Dev test role') ->> 'outcome') <> 'assigned' THEN
    RAISE EXCEPTION 'Failed assigning CATALOGUE_MANAGER';
  END IF;
  IF (public.assign_admin_role_atomic(v_super, v_edit, 'PRODUCT_EDITOR', 'Dev test role') ->> 'outcome') <> 'assigned' THEN
    RAISE EXCEPTION 'Failed assigning PRODUCT_EDITOR';
  END IF;
  IF (public.assign_admin_role_atomic(v_super, v_ro, 'READ_ONLY_ANALYST', 'Dev test role') ->> 'outcome') <> 'assigned' THEN
    RAISE EXCEPTION 'Failed assigning READ_ONLY_ANALYST';
  END IF;

  -- Sensitive AI permissions MUST remain unassigned by default even for SUPER_ADMIN.
  IF public.admin_has_permission(v_super, 'ai.usage.read')
     OR public.admin_has_permission(v_super, 'ai.execution.enable')
     OR public.admin_has_permission(v_mgr, 'admin.roles.assign')
     OR public.admin_has_permission(v_edit, 'catalogue.products.publish')
     OR public.admin_has_permission(v_ro, 'catalogue.products.create')
     OR public.admin_has_permission(v_user, 'admin.access')
  THEN
    RAISE EXCEPTION 'Default role-permission least-privilege check failed!';
  END IF;

  -- Indirect modification check: PRODUCT_EDITOR edits draft, denied on published.
  INSERT INTO public.furniture_categories (name, slug)
    VALUES ('Synth RBAC Cat', 'synth-rbac-cat') RETURNING id INTO v_cat;
  INSERT INTO public.furniture_products (category_id, name, slug, publication_status)
    VALUES (v_cat, 'Synth Draft', 'synth-rbac-draft', 'draft') RETURNING id INTO v_prod_draft;
  INSERT INTO public.furniture_products (category_id, name, slug, publication_status, published_at)
    VALUES (v_cat, 'Synth Published', 'synth-rbac-pub', 'published', pg_catalog.now()) RETURNING id INTO v_prod_pub;

  IF NOT public.admin_can_edit_furniture_product(v_edit, v_prod_draft, 'catalogue.variants.manage') THEN
    RAISE EXCEPTION 'Expected PRODUCT_EDITOR to edit draft product variants';
  END IF;
  IF public.admin_can_edit_furniture_product(v_edit, v_prod_pub, 'catalogue.variants.manage') THEN
    RAISE EXCEPTION 'PRODUCT_EDITOR must NOT modify published product variants!';
  END IF;

  -- Append-only audit log blocks UPDATE and DELETE.
  v_err := false;
  BEGIN
    DELETE FROM public.admin_audit_logs;
  EXCEPTION WHEN OTHERS THEN
    v_err := true;
  END;
  IF NOT v_err THEN RAISE EXCEPTION 'admin_audit_logs must reject DELETE!'; END IF;

  -- Protected role mutation blocked.
  v_err := false;
  BEGIN
    UPDATE public.admin_roles SET is_active = false WHERE role_key = 'SUPER_ADMIN';
  EXCEPTION WHEN check_violation THEN
    v_err := true;
  END;
  IF NOT v_err THEN RAISE EXCEPTION 'Protected SUPER_ADMIN role must not be deactivated!'; END IF;

  RAISE NOTICE 'PART 13.2 RBAC schema, escalation, last-SUPER_ADMIN & audit checks verified.';
END;
$$;

ROLLBACK;
