-- Ruumivo Furniture Wishlist & Favorites Management System (PART 14.9)
-- Forward-only migration creating normalized, owner-scoped wishlists and items with:
--   - At most one default Favorites collection per user
--   - Nullable-safe variant uniqueness within each collection
--   - Room and design-revision ownership triggers
--   - Strict NUMERIC(14,2) price snapshot integrity
--   - Default Favorites deletion protection
--   - SELECT-only RLS for `authenticated`, zero `anon`/`PUBLIC` access

-- ---------------------------------------------------------------------------
-- 1. `public.furniture_wishlists`
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS public.furniture_wishlists (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  user_id UUID NOT NULL REFERENCES auth.users(id) ON DELETE CASCADE,
  name TEXT NOT NULL,
  description TEXT NULL,
  room_id UUID NULL REFERENCES public.rooms(id) ON DELETE SET NULL,
  is_default BOOLEAN NOT NULL DEFAULT false,
  created_at TIMESTAMPTZ NOT NULL DEFAULT pg_catalog.now(),
  updated_at TIMESTAMPTZ NOT NULL DEFAULT pg_catalog.now(),

  CONSTRAINT fw_name_len CHECK (pg_catalog.char_length(btrim(name)) BETWEEN 1 AND 100),
  CONSTRAINT fw_desc_len CHECK (description IS NULL OR pg_catalog.char_length(description) <= 500)
);

CREATE UNIQUE INDEX IF NOT EXISTS uq_fw_one_default_per_user
  ON public.furniture_wishlists (user_id)
  WHERE is_default = true;

CREATE UNIQUE INDEX IF NOT EXISTS uq_fw_user_name_lower
  ON public.furniture_wishlists (user_id, pg_catalog.lower(pg_catalog.btrim(name)));

CREATE INDEX IF NOT EXISTS idx_fw_user_updated
  ON public.furniture_wishlists (user_id, is_default DESC, updated_at DESC);

DROP TRIGGER IF EXISTS trg_fw_set_updated_at ON public.furniture_wishlists;
CREATE TRIGGER trg_fw_set_updated_at
  BEFORE UPDATE ON public.furniture_wishlists
  FOR EACH ROW EXECUTE FUNCTION public.set_updated_at();

-- Verify optional room_id belongs to the same user via projects.
CREATE OR REPLACE FUNCTION public.enforce_wishlist_room_ownership()
RETURNS TRIGGER
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = ''
AS $$
BEGIN
  IF NEW.room_id IS NOT NULL THEN
    IF NOT EXISTS (
      SELECT 1
      FROM public.rooms r
      JOIN public.projects p ON p.id = r.project_id
      WHERE r.id = NEW.room_id
        AND p.user_id = NEW.user_id
    ) THEN
      RAISE EXCEPTION 'WISHLIST_ROOM_OWNERSHIP_VIOLATION';
    END IF;
  END IF;
  RETURN NEW;
END;
$$;

DROP TRIGGER IF EXISTS trg_fw_check_room_owner ON public.furniture_wishlists;
CREATE TRIGGER trg_fw_check_room_owner
  BEFORE INSERT OR UPDATE OF room_id, user_id ON public.furniture_wishlists
  FOR EACH ROW EXECUTE FUNCTION public.enforce_wishlist_room_ownership();

-- Protect default Favorites collection from accidental deletion.
CREATE OR REPLACE FUNCTION public.prevent_default_wishlist_delete()
RETURNS TRIGGER
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = ''
AS $$
BEGIN
  IF OLD.is_default THEN
    RAISE EXCEPTION 'DEFAULT_WISHLIST_PROTECTED';
  END IF;
  RETURN OLD;
END;
$$;

DROP TRIGGER IF EXISTS trg_fw_protect_default_delete ON public.furniture_wishlists;
CREATE TRIGGER trg_fw_protect_default_delete
  BEFORE DELETE ON public.furniture_wishlists
  FOR EACH ROW EXECUTE FUNCTION public.prevent_default_wishlist_delete();

-- ---------------------------------------------------------------------------
-- 2. `public.furniture_wishlist_items`
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS public.furniture_wishlist_items (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  wishlist_id UUID NOT NULL REFERENCES public.furniture_wishlists(id) ON DELETE CASCADE,
  product_id UUID NOT NULL REFERENCES public.furniture_products(id) ON DELETE RESTRICT,
  variant_id UUID NULL,
  preferred_retailer_offer_id UUID NULL,
  source_design_revision_id UUID NULL REFERENCES public.design_revisions(id) ON DELETE SET NULL,
  saved_price NUMERIC(14, 2) NULL,
  saved_currency TEXT NULL,
  price_observed_at TIMESTAMPTZ NULL,
  priority TEXT NOT NULL DEFAULT 'normal',
  notes TEXT NULL,
  created_at TIMESTAMPTZ NOT NULL DEFAULT pg_catalog.now(),
  updated_at TIMESTAMPTZ NOT NULL DEFAULT pg_catalog.now(),

  CONSTRAINT fk_fwi_variant_product
    FOREIGN KEY (variant_id, product_id)
    REFERENCES public.furniture_product_variants (id, product_id)
    ON DELETE SET NULL (variant_id),
  CONSTRAINT fk_fwi_offer_variant
    FOREIGN KEY (preferred_retailer_offer_id, variant_id)
    REFERENCES public.furniture_retailer_offers (id, variant_id)
    ON DELETE SET NULL (preferred_retailer_offer_id),
  CONSTRAINT fwi_offer_requires_variant
    CHECK (preferred_retailer_offer_id IS NULL OR variant_id IS NOT NULL),
  CONSTRAINT fwi_saved_price_nonneg
    CHECK (saved_price IS NULL OR saved_price >= 0),
  CONSTRAINT fwi_currency_valid
    CHECK (saved_currency IS NULL OR saved_currency IN ('INR', 'USD', 'EUR', 'GBP', 'AED', 'SGD')),
  CONSTRAINT fwi_price_currency_pair
    CHECK ((saved_price IS NULL) = (saved_currency IS NULL)),
  CONSTRAINT fwi_priority_valid
    CHECK (priority IN ('normal', 'high', 'low')),
  CONSTRAINT fwi_notes_len
    CHECK (notes IS NULL OR pg_catalog.char_length(notes) <= 1000)
);

-- Nullable-safe uniqueness per collection so NULL variant_id cannot duplicate silently.
CREATE UNIQUE INDEX IF NOT EXISTS uq_fwi_wishlist_product_variant
  ON public.furniture_wishlist_items (
    wishlist_id,
    product_id,
    COALESCE(variant_id, '00000000-0000-0000-0000-000000000000'::uuid)
  );

CREATE INDEX IF NOT EXISTS idx_fwi_wishlist_created
  ON public.furniture_wishlist_items (wishlist_id, created_at DESC);

CREATE INDEX IF NOT EXISTS idx_fwi_product_variant
  ON public.furniture_wishlist_items (product_id, variant_id);

DROP TRIGGER IF EXISTS trg_fwi_set_updated_at ON public.furniture_wishlist_items;
CREATE TRIGGER trg_fwi_set_updated_at
  BEFORE UPDATE ON public.furniture_wishlist_items
  FOR EACH ROW EXECUTE FUNCTION public.set_updated_at();

-- Verify optional source_design_revision_id belongs to the wishlist owner.
CREATE OR REPLACE FUNCTION public.enforce_wishlist_item_design_ownership()
RETURNS TRIGGER
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = ''
AS $$
DECLARE
  v_owner UUID;
BEGIN
  IF NEW.source_design_revision_id IS NOT NULL THEN
    SELECT user_id INTO v_owner
    FROM public.furniture_wishlists
    WHERE id = NEW.wishlist_id;

    IF v_owner IS NULL OR NOT EXISTS (
      SELECT 1
      FROM public.design_revisions dr
      JOIN public.customization_sessions cs ON cs.id = dr.session_id
      WHERE dr.id = NEW.source_design_revision_id
        AND cs.user_id = v_owner
    ) THEN
      RAISE EXCEPTION 'WISHLIST_DESIGN_OWNERSHIP_VIOLATION';
    END IF;
  END IF;
  RETURN NEW;
END;
$$;

DROP TRIGGER IF EXISTS trg_fwi_check_design_owner ON public.furniture_wishlist_items;
CREATE TRIGGER trg_fwi_check_design_owner
  BEFORE INSERT OR UPDATE OF wishlist_id, source_design_revision_id ON public.furniture_wishlist_items
  FOR EACH ROW EXECUTE FUNCTION public.enforce_wishlist_item_design_ownership();

-- ---------------------------------------------------------------------------
-- 3. Row Level Security (SELECT-only owner policies; mutations via trusted API/RPC)
-- ---------------------------------------------------------------------------
ALTER TABLE public.furniture_wishlists ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.furniture_wishlist_items ENABLE ROW LEVEL SECURITY;

REVOKE ALL ON TABLE public.furniture_wishlists, public.furniture_wishlist_items
  FROM PUBLIC, anon, authenticated;
GRANT SELECT ON TABLE public.furniture_wishlists, public.furniture_wishlist_items
  TO authenticated;

DROP POLICY IF EXISTS fw_owner_select ON public.furniture_wishlists;
CREATE POLICY fw_owner_select ON public.furniture_wishlists
  FOR SELECT TO authenticated
  USING ((SELECT auth.uid()) = user_id);

DROP POLICY IF EXISTS fwi_owner_select ON public.furniture_wishlist_items;
CREATE POLICY fwi_owner_select ON public.furniture_wishlist_items
  FOR SELECT TO authenticated
  USING (
    EXISTS (
      SELECT 1
      FROM public.furniture_wishlists AS w
      WHERE w.id = wishlist_id AND w.user_id = (SELECT auth.uid())
    )
  );

REVOKE ALL ON FUNCTION public.enforce_wishlist_room_ownership() FROM PUBLIC, anon, authenticated;
REVOKE ALL ON FUNCTION public.prevent_default_wishlist_delete() FROM PUBLIC, anon, authenticated;
REVOKE ALL ON FUNCTION public.enforce_wishlist_item_design_ownership() FROM PUBLIC, anon, authenticated;
