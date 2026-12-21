-- Ruumivo Intelligent Room Budget Planner (PART 14.7)
-- Forward-only migration introducing normalized furnishing budget plans,
-- category allocations, and catalogue/manual expense items with strict NUMERIC(14,2)
-- precision, composite FK integrity, OCC versioning, and owner-scoped SELECT-only RLS.

-- ---------------------------------------------------------------------------
-- 1. `public.room_budget_plans`
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS public.room_budget_plans (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  user_id UUID NOT NULL REFERENCES auth.users(id) ON DELETE CASCADE,
  project_id UUID NOT NULL,
  room_id UUID NOT NULL,
  design_revision_id UUID NULL REFERENCES public.design_revisions(id) ON DELETE SET NULL,
  name TEXT NOT NULL,
  total_budget NUMERIC(14, 2) NOT NULL,
  currency TEXT NOT NULL DEFAULT 'INR',
  contingency_amount NUMERIC(14, 2) NOT NULL DEFAULT 0.00,
  status TEXT NOT NULL DEFAULT 'active',
  version INTEGER NOT NULL DEFAULT 1,
  created_at TIMESTAMPTZ NOT NULL DEFAULT pg_catalog.now(),
  updated_at TIMESTAMPTZ NOT NULL DEFAULT pg_catalog.now(),

  CONSTRAINT fk_rbp_project_user
    FOREIGN KEY (project_id, user_id)
    REFERENCES public.projects (id, user_id)
    ON DELETE CASCADE,
  CONSTRAINT fk_rbp_room_project
    FOREIGN KEY (room_id, project_id)
    REFERENCES public.rooms (id, project_id)
    ON DELETE CASCADE,
  CONSTRAINT rbp_name_len CHECK (pg_catalog.char_length(btrim(name)) BETWEEN 1 AND 120),
  CONSTRAINT rbp_total_nonneg CHECK (total_budget >= 0),
  CONSTRAINT rbp_contingency_nonneg CHECK (contingency_amount >= 0),
  CONSTRAINT rbp_contingency_le_total CHECK (contingency_amount <= total_budget),
  CONSTRAINT rbp_currency_valid CHECK (currency IN ('INR', 'USD', 'EUR', 'GBP', 'AED', 'SGD')),
  CONSTRAINT rbp_status_valid CHECK (status IN ('active', 'archived')),
  CONSTRAINT rbp_version_pos CHECK (version >= 1)
);

CREATE INDEX IF NOT EXISTS idx_rbp_user_room_updated
  ON public.room_budget_plans (user_id, room_id, updated_at DESC);

DROP TRIGGER IF EXISTS trg_rbp_set_updated_at ON public.room_budget_plans;
CREATE TRIGGER trg_rbp_set_updated_at
  BEFORE UPDATE ON public.room_budget_plans
  FOR EACH ROW EXECUTE FUNCTION public.set_updated_at();

-- ---------------------------------------------------------------------------
-- 2. `public.room_budget_allocations`
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS public.room_budget_allocations (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  budget_plan_id UUID NOT NULL REFERENCES public.room_budget_plans(id) ON DELETE CASCADE,
  category_id UUID NOT NULL REFERENCES public.furniture_categories(id) ON DELETE RESTRICT,
  allocated_amount NUMERIC(14, 2) NOT NULL DEFAULT 0.00,
  created_at TIMESTAMPTZ NOT NULL DEFAULT pg_catalog.now(),
  updated_at TIMESTAMPTZ NOT NULL DEFAULT pg_catalog.now(),

  CONSTRAINT rba_amount_nonneg CHECK (allocated_amount >= 0),
  CONSTRAINT uq_rba_plan_category UNIQUE (budget_plan_id, category_id)
);

CREATE INDEX IF NOT EXISTS idx_rba_plan_id
  ON public.room_budget_allocations (budget_plan_id);

DROP TRIGGER IF EXISTS trg_rba_set_updated_at ON public.room_budget_allocations;
CREATE TRIGGER trg_rba_set_updated_at
  BEFORE UPDATE ON public.room_budget_allocations
  FOR EACH ROW EXECUTE FUNCTION public.set_updated_at();

-- Enforce SUM(allocated_amount) + contingency_amount <= total_budget.
CREATE OR REPLACE FUNCTION public.enforce_budget_allocation_cap()
RETURNS TRIGGER
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = ''
AS $$
DECLARE
  v_plan_id UUID := COALESCE(NEW.budget_plan_id, OLD.budget_plan_id);
  v_total NUMERIC(14, 2);
  v_contingency NUMERIC(14, 2);
  v_allocated NUMERIC(14, 2);
BEGIN
  SELECT total_budget, contingency_amount
    INTO v_total, v_contingency
  FROM public.room_budget_plans
  WHERE id = v_plan_id
  FOR UPDATE;

  IF NOT FOUND THEN
    RETURN NULL;
  END IF;

  SELECT COALESCE(SUM(allocated_amount), 0.00)
    INTO v_allocated
  FROM public.room_budget_allocations
  WHERE budget_plan_id = v_plan_id;

  IF v_allocated + v_contingency > v_total THEN
    RAISE EXCEPTION 'BUDGET_ALLOCATION_EXCEEDS_TOTAL';
  END IF;

  RETURN NEW;
END;
$$;

DROP TRIGGER IF EXISTS trg_rba_enforce_cap ON public.room_budget_allocations;
CREATE CONSTRAINT TRIGGER trg_rba_enforce_cap
  AFTER INSERT OR UPDATE ON public.room_budget_allocations
  DEFERRABLE INITIALLY DEFERRED
  FOR EACH ROW EXECUTE FUNCTION public.enforce_budget_allocation_cap();

-- ---------------------------------------------------------------------------
-- 3. `public.room_budget_items`
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS public.room_budget_items (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  budget_plan_id UUID NOT NULL REFERENCES public.room_budget_plans(id) ON DELETE CASCADE,
  category_id UUID NOT NULL REFERENCES public.furniture_categories(id) ON DELETE RESTRICT,
  product_id UUID NULL REFERENCES public.furniture_products(id) ON DELETE SET NULL,
  variant_id UUID NULL,
  retailer_offer_id UUID NULL,
  recognized_object_id UUID NULL REFERENCES public.recognized_furniture_objects(id) ON DELETE SET NULL,
  source_design_revision_id UUID NULL REFERENCES public.design_revisions(id) ON DELETE SET NULL,
  item_name TEXT NOT NULL,
  quantity INTEGER NOT NULL DEFAULT 1,
  estimated_unit_price NUMERIC(14, 2) NULL,
  actual_unit_price NUMERIC(14, 2) NULL,
  price_observed_at TIMESTAMPTZ NULL,
  price_source TEXT NOT NULL DEFAULT 'user_estimate',
  expense_status TEXT NOT NULL DEFAULT 'planned',
  created_at TIMESTAMPTZ NOT NULL DEFAULT pg_catalog.now(),
  updated_at TIMESTAMPTZ NOT NULL DEFAULT pg_catalog.now(),

  CONSTRAINT fk_rbi_variant_product
    FOREIGN KEY (variant_id, product_id)
    REFERENCES public.furniture_product_variants (id, product_id)
    ON DELETE SET NULL (variant_id),
  CONSTRAINT fk_rbi_offer_variant
    FOREIGN KEY (retailer_offer_id, variant_id)
    REFERENCES public.furniture_retailer_offers (id, variant_id)
    ON DELETE SET NULL (retailer_offer_id),
  CONSTRAINT rbi_variant_requires_product CHECK (variant_id IS NULL OR product_id IS NOT NULL),
  CONSTRAINT rbi_offer_requires_variant CHECK (retailer_offer_id IS NULL OR variant_id IS NOT NULL),
  CONSTRAINT rbi_name_len CHECK (pg_catalog.char_length(btrim(item_name)) BETWEEN 1 AND 160),
  CONSTRAINT rbi_qty_pos CHECK (quantity >= 1),
  CONSTRAINT rbi_est_nonneg CHECK (estimated_unit_price IS NULL OR estimated_unit_price >= 0),
  CONSTRAINT rbi_act_nonneg CHECK (actual_unit_price IS NULL OR actual_unit_price >= 0),
  CONSTRAINT rbi_price_source_valid CHECK (
    price_source IN ('catalogue_offer', 'user_estimate', 'user_actual', 'unknown')
  ),
  CONSTRAINT rbi_status_valid CHECK (expense_status IN ('planned', 'purchased', 'excluded'))
);

CREATE INDEX IF NOT EXISTS idx_rbi_plan_category
  ON public.room_budget_items (budget_plan_id, category_id, created_at DESC);

DROP TRIGGER IF EXISTS trg_rbi_set_updated_at ON public.room_budget_items;
CREATE TRIGGER trg_rbi_set_updated_at
  BEFORE UPDATE ON public.room_budget_items
  FOR EACH ROW EXECUTE FUNCTION public.set_updated_at();

-- ---------------------------------------------------------------------------
-- 4. Row Level Security (owner-scoped SELECT only; mutations via trusted RPC/API)
-- ---------------------------------------------------------------------------
ALTER TABLE public.room_budget_plans ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.room_budget_allocations ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.room_budget_items ENABLE ROW LEVEL SECURITY;

REVOKE ALL ON TABLE public.room_budget_plans, public.room_budget_allocations, public.room_budget_items
  FROM PUBLIC, anon, authenticated;
GRANT SELECT ON TABLE public.room_budget_plans, public.room_budget_allocations, public.room_budget_items
  TO authenticated;

DROP POLICY IF EXISTS rbp_owner_select ON public.room_budget_plans;
CREATE POLICY rbp_owner_select ON public.room_budget_plans
  FOR SELECT TO authenticated
  USING ((SELECT auth.uid()) = user_id);

DROP POLICY IF EXISTS rba_owner_select ON public.room_budget_allocations;
CREATE POLICY rba_owner_select ON public.room_budget_allocations
  FOR SELECT TO authenticated
  USING (
    EXISTS (
      SELECT 1 FROM public.room_budget_plans AS p
      WHERE p.id = budget_plan_id AND p.user_id = (SELECT auth.uid())
    )
  );

DROP POLICY IF EXISTS rbi_owner_select ON public.room_budget_items;
CREATE POLICY rbi_owner_select ON public.room_budget_items
  FOR SELECT TO authenticated
  USING (
    EXISTS (
      SELECT 1 FROM public.room_budget_plans AS p
      WHERE p.id = budget_plan_id AND p.user_id = (SELECT auth.uid())
    )
  );

-- Restrict trigger function execution strictly.
REVOKE ALL ON FUNCTION public.enforce_budget_allocation_cap() FROM PUBLIC, anon, authenticated;
