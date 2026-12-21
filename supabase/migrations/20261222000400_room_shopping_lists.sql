-- Ruumivo Room-Based Furniture Shopping List System (PART 14.10)
-- Forward-only migration:
--   1. Minimal compatible partial-purchase extension on `public.room_budget_items`
--   2. `public.room_shopping_lists`
--   3. `public.room_shopping_list_items`
--   4. `public.shopping_list_purchase_records` (authoritative purchase ledger)
--   5. Ownership/history triggers & SELECT-only owner RLS (zero anon/PUBLIC access)

-- ---------------------------------------------------------------------------
-- 1. Minimal partial-purchase extension on `public.room_budget_items`
-- ---------------------------------------------------------------------------
ALTER TABLE public.room_budget_items
  ADD COLUMN IF NOT EXISTS purchased_quantity INTEGER NOT NULL DEFAULT 0,
  ADD COLUMN IF NOT EXISTS confirmed_actual_total NUMERIC(14, 2) NULL;

ALTER TABLE public.room_budget_items
  DROP CONSTRAINT IF EXISTS rbi_status_valid,
  ADD CONSTRAINT rbi_status_valid
    CHECK (expense_status IN ('planned', 'partially_purchased', 'purchased', 'excluded'));

ALTER TABLE public.room_budget_items
  DROP CONSTRAINT IF EXISTS rbi_purchased_qty_bounds,
  ADD CONSTRAINT rbi_purchased_qty_bounds
    CHECK (purchased_quantity >= 0 AND purchased_quantity <= quantity);

ALTER TABLE public.room_budget_items
  DROP CONSTRAINT IF EXISTS rbi_confirmed_actual_nonneg,
  ADD CONSTRAINT rbi_confirmed_actual_nonneg
    CHECK (confirmed_actual_total IS NULL OR confirmed_actual_total >= 0);

-- ---------------------------------------------------------------------------
-- 2. `public.room_shopping_lists`
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS public.room_shopping_lists (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  user_id UUID NOT NULL REFERENCES auth.users(id) ON DELETE CASCADE,
  room_id UUID NOT NULL REFERENCES public.rooms(id) ON DELETE CASCADE,
  design_revision_id UUID NULL REFERENCES public.design_revisions(id) ON DELETE SET NULL,
  budget_plan_id UUID NULL REFERENCES public.room_budget_plans(id) ON DELETE SET NULL,
  name TEXT NOT NULL,
  description TEXT NULL,
  currency TEXT NOT NULL DEFAULT 'INR',
  status TEXT NOT NULL DEFAULT 'active',
  version INTEGER NOT NULL DEFAULT 1,
  created_at TIMESTAMPTZ NOT NULL DEFAULT pg_catalog.now(),
  updated_at TIMESTAMPTZ NOT NULL DEFAULT pg_catalog.now(),
  archived_at TIMESTAMPTZ NULL,

  CONSTRAINT rsl_name_len CHECK (pg_catalog.char_length(btrim(name)) BETWEEN 1 AND 120),
  CONSTRAINT rsl_desc_len CHECK (description IS NULL OR pg_catalog.char_length(description) <= 500),
  CONSTRAINT rsl_currency_valid CHECK (currency IN ('INR', 'USD', 'EUR', 'GBP', 'AED', 'SGD')),
  CONSTRAINT rsl_status_valid CHECK (status IN ('active', 'completed', 'archived')),
  CONSTRAINT rsl_version_pos CHECK (version >= 1)
);

CREATE INDEX IF NOT EXISTS idx_rsl_user_room_updated
  ON public.room_shopping_lists (user_id, room_id, updated_at DESC);

DROP TRIGGER IF EXISTS trg_rsl_set_updated_at ON public.room_shopping_lists;
CREATE TRIGGER trg_rsl_set_updated_at
  BEFORE UPDATE ON public.room_shopping_lists
  FOR EACH ROW EXECUTE FUNCTION public.set_updated_at();

CREATE OR REPLACE FUNCTION public.enforce_shopping_list_ownership()
RETURNS TRIGGER
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = ''
AS $$
BEGIN
  IF NOT EXISTS (
    SELECT 1
    FROM public.rooms r
    JOIN public.projects p ON p.id = r.project_id
    WHERE r.id = NEW.room_id AND p.user_id = NEW.user_id
  ) THEN
    RAISE EXCEPTION 'SHOPPING_LIST_ROOM_OWNERSHIP_VIOLATION';
  END IF;

  IF NEW.design_revision_id IS NOT NULL AND NOT EXISTS (
    SELECT 1
    FROM public.design_revisions dr
    JOIN public.customization_sessions cs ON cs.id = dr.session_id
    WHERE dr.id = NEW.design_revision_id AND cs.user_id = NEW.user_id
  ) THEN
    RAISE EXCEPTION 'SHOPPING_LIST_REVISION_OWNERSHIP_VIOLATION';
  END IF;

  IF NEW.budget_plan_id IS NOT NULL AND NOT EXISTS (
    SELECT 1
    FROM public.room_budget_plans bp
    WHERE bp.id = NEW.budget_plan_id
      AND bp.user_id = NEW.user_id
      AND bp.room_id = NEW.room_id
      AND bp.currency = NEW.currency
  ) THEN
    RAISE EXCEPTION 'SHOPPING_LIST_BUDGET_LINK_VIOLATION';
  END IF;

  RETURN NEW;
END;
$$;

DROP TRIGGER IF EXISTS trg_rsl_check_ownership ON public.room_shopping_lists;
CREATE TRIGGER trg_rsl_check_ownership
  BEFORE INSERT OR UPDATE OF user_id, room_id, design_revision_id, budget_plan_id, currency
  ON public.room_shopping_lists
  FOR EACH ROW EXECUTE FUNCTION public.enforce_shopping_list_ownership();

-- ---------------------------------------------------------------------------
-- 3. `public.room_shopping_list_items`
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS public.room_shopping_list_items (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  shopping_list_id UUID NOT NULL REFERENCES public.room_shopping_lists(id) ON DELETE CASCADE,
  product_id UUID NULL REFERENCES public.furniture_products(id) ON DELETE RESTRICT,
  variant_id UUID NULL,
  retailer_offer_id UUID NULL,
  budget_item_id UUID NULL REFERENCES public.room_budget_items(id) ON DELETE SET NULL,
  recognized_object_id UUID NULL REFERENCES public.recognized_furniture_objects(id) ON DELETE SET NULL,
  source_design_revision_id UUID NULL REFERENCES public.design_revisions(id) ON DELETE SET NULL,
  category_id UUID NULL REFERENCES public.furniture_categories(id) ON DELETE SET NULL,
  item_name TEXT NOT NULL,
  quantity INTEGER NOT NULL DEFAULT 1,
  purchased_quantity INTEGER NOT NULL DEFAULT 0,
  estimated_unit_price NUMERIC(14, 2) NULL,
  price_observed_at TIMESTAMPTZ NULL,
  priority TEXT NOT NULL DEFAULT 'normal',
  purchase_status TEXT NOT NULL DEFAULT 'planned',
  notes TEXT NULL,
  created_at TIMESTAMPTZ NOT NULL DEFAULT pg_catalog.now(),
  updated_at TIMESTAMPTZ NOT NULL DEFAULT pg_catalog.now(),

  CONSTRAINT fk_rsli_variant_product
    FOREIGN KEY (variant_id, product_id)
    REFERENCES public.furniture_product_variants (id, product_id)
    ON DELETE SET NULL (variant_id),
  CONSTRAINT fk_rsli_offer_variant
    FOREIGN KEY (retailer_offer_id, variant_id)
    REFERENCES public.furniture_retailer_offers (id, variant_id)
    ON DELETE SET NULL (retailer_offer_id),
  CONSTRAINT rsli_variant_requires_product CHECK (variant_id IS NULL OR product_id IS NOT NULL),
  CONSTRAINT rsli_offer_requires_variant CHECK (retailer_offer_id IS NULL OR variant_id IS NOT NULL),
  CONSTRAINT rsli_name_len CHECK (pg_catalog.char_length(btrim(item_name)) BETWEEN 1 AND 160),
  CONSTRAINT rsli_qty_pos CHECK (quantity >= 1),
  CONSTRAINT rsli_purchased_bounds CHECK (purchased_quantity >= 0 AND purchased_quantity <= quantity),
  CONSTRAINT rsli_est_nonneg CHECK (estimated_unit_price IS NULL OR estimated_unit_price >= 0),
  CONSTRAINT rsli_priority_valid CHECK (priority IN ('normal', 'high', 'low')),
  CONSTRAINT rsli_status_valid CHECK (
    purchase_status IN ('planned', 'partially_purchased', 'purchased', 'excluded')
  ),
  CONSTRAINT rsli_notes_len CHECK (notes IS NULL OR pg_catalog.char_length(notes) <= 1000)
);

-- Nullable-safe uniqueness for catalogue-linked items per shopping list.
CREATE UNIQUE INDEX IF NOT EXISTS uq_rsli_list_catalogue_tuple
  ON public.room_shopping_list_items (
    shopping_list_id,
    product_id,
    COALESCE(variant_id, '00000000-0000-0000-0000-000000000000'::uuid),
    COALESCE(retailer_offer_id, '00000000-0000-0000-0000-000000000000'::uuid)
  )
  WHERE product_id IS NOT NULL;

CREATE INDEX IF NOT EXISTS idx_rsli_list_status
  ON public.room_shopping_list_items (shopping_list_id, purchase_status, priority);

CREATE INDEX IF NOT EXISTS idx_rsli_budget_item
  ON public.room_shopping_list_items (budget_item_id)
  WHERE budget_item_id IS NOT NULL;

DROP TRIGGER IF EXISTS trg_rsli_set_updated_at ON public.room_shopping_list_items;
CREATE TRIGGER trg_rsli_set_updated_at
  BEFORE UPDATE ON public.room_shopping_list_items
  FOR EACH ROW EXECUTE FUNCTION public.set_updated_at();

-- ---------------------------------------------------------------------------
-- 4. `public.shopping_list_purchase_records` (authoritative purchase ledger)
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS public.shopping_list_purchase_records (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  shopping_list_item_id UUID NOT NULL REFERENCES public.room_shopping_list_items(id) ON DELETE RESTRICT,
  quantity INTEGER NOT NULL,
  actual_unit_price NUMERIC(14, 2) NULL,
  additional_cost NUMERIC(14, 2) NULL,
  idempotency_key TEXT NULL,
  purchased_at TIMESTAMPTZ NOT NULL DEFAULT pg_catalog.now(),
  notes TEXT NULL,
  created_at TIMESTAMPTZ NOT NULL DEFAULT pg_catalog.now(),
  updated_at TIMESTAMPTZ NOT NULL DEFAULT pg_catalog.now(),

  CONSTRAINT slpr_qty_pos CHECK (quantity >= 1),
  CONSTRAINT slpr_unit_nonneg CHECK (actual_unit_price IS NULL OR actual_unit_price >= 0),
  CONSTRAINT slpr_addl_nonneg CHECK (additional_cost IS NULL OR additional_cost >= 0),
  CONSTRAINT slpr_notes_len CHECK (notes IS NULL OR pg_catalog.char_length(notes) <= 500)
);

CREATE UNIQUE INDEX IF NOT EXISTS uq_slpr_item_idempotency
  ON public.shopping_list_purchase_records (shopping_list_item_id, idempotency_key)
  WHERE idempotency_key IS NOT NULL;

CREATE INDEX IF NOT EXISTS idx_slpr_item_purchased_at
  ON public.shopping_list_purchase_records (shopping_list_item_id, purchased_at DESC);

DROP TRIGGER IF EXISTS trg_slpr_set_updated_at ON public.shopping_list_purchase_records;
CREATE TRIGGER trg_slpr_set_updated_at
  BEFORE UPDATE ON public.shopping_list_purchase_records
  FOR EACH ROW EXECUTE FUNCTION public.set_updated_at();

-- Derive item purchased_quantity & purchase_status strictly from purchase records.
CREATE OR REPLACE FUNCTION public.sync_shopping_list_item_from_purchases()
RETURNS TRIGGER
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = ''
AS $$
DECLARE
  v_item_id UUID := COALESCE(NEW.shopping_list_item_id, OLD.shopping_list_item_id);
  v_req_qty INTEGER;
  v_cur_status TEXT;
  v_sum_qty INTEGER;
BEGIN
  SELECT quantity, purchase_status
    INTO v_req_qty, v_cur_status
  FROM public.room_shopping_list_items
  WHERE id = v_item_id
  FOR UPDATE;

  IF NOT FOUND THEN
    RETURN NULL;
  END IF;

  SELECT COALESCE(SUM(quantity), 0)
    INTO v_sum_qty
  FROM public.shopping_list_purchase_records
  WHERE shopping_list_item_id = v_item_id;

  IF v_sum_qty > v_req_qty THEN
    RAISE EXCEPTION 'PURCHASE_QTY_EXCEEDS_REQUESTED';
  END IF;

  UPDATE public.room_shopping_list_items
  SET
    purchased_quantity = v_sum_qty,
    purchase_status = CASE
      WHEN v_cur_status = 'excluded' THEN 'excluded'
      WHEN v_sum_qty = 0 THEN 'planned'
      WHEN v_sum_qty < v_req_qty THEN 'partially_purchased'
      ELSE 'purchased'
    END
  WHERE id = v_item_id;

  RETURN COALESCE(NEW, OLD);
END;
$$;

DROP TRIGGER IF EXISTS trg_slpr_sync_item ON public.shopping_list_purchase_records;
CREATE TRIGGER trg_slpr_sync_item
  AFTER INSERT OR UPDATE OR DELETE ON public.shopping_list_purchase_records
  FOR EACH ROW EXECUTE FUNCTION public.sync_shopping_list_item_from_purchases();

-- ---------------------------------------------------------------------------
-- 5. Row Level Security (SELECT-only owner policies; mutations via trusted API/RPC)
-- ---------------------------------------------------------------------------
ALTER TABLE public.room_shopping_lists ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.room_shopping_list_items ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.shopping_list_purchase_records ENABLE ROW LEVEL SECURITY;

REVOKE ALL ON TABLE
  public.room_shopping_lists,
  public.room_shopping_list_items,
  public.shopping_list_purchase_records
  FROM PUBLIC, anon, authenticated;

GRANT SELECT ON TABLE
  public.room_shopping_lists,
  public.room_shopping_list_items,
  public.shopping_list_purchase_records
  TO authenticated;

DROP POLICY IF EXISTS rsl_owner_select ON public.room_shopping_lists;
CREATE POLICY rsl_owner_select ON public.room_shopping_lists
  FOR SELECT TO authenticated
  USING ((SELECT auth.uid()) = user_id);

DROP POLICY IF EXISTS rsli_owner_select ON public.room_shopping_list_items;
CREATE POLICY rsli_owner_select ON public.room_shopping_list_items
  FOR SELECT TO authenticated
  USING (
    EXISTS (
      SELECT 1 FROM public.room_shopping_lists l
      WHERE l.id = shopping_list_id AND l.user_id = (SELECT auth.uid())
    )
  );

DROP POLICY IF EXISTS slpr_owner_select ON public.shopping_list_purchase_records;
CREATE POLICY slpr_owner_select ON public.shopping_list_purchase_records
  FOR SELECT TO authenticated
  USING (
    EXISTS (
      SELECT 1
      FROM public.room_shopping_list_items i
      JOIN public.room_shopping_lists l ON l.id = i.shopping_list_id
      WHERE i.id = shopping_list_item_id AND l.user_id = (SELECT auth.uid())
    )
  );

REVOKE ALL ON FUNCTION public.enforce_shopping_list_ownership() FROM PUBLIC, anon, authenticated;
REVOKE ALL ON FUNCTION public.sync_shopping_list_item_from_purchases() FROM PUBLIC, anon, authenticated;
