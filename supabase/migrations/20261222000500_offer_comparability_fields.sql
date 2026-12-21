-- Ruumivo Smart Retailer Price Comparison Engine (PART 14.11)
-- Minimal additive forward-only migration adding nullable commercial comparability
-- fields to `public.furniture_retailer_offers` (unknown stays NULL, never fabricated)
-- plus an indexed active `(variant_id, currency)` lookup index.

ALTER TABLE public.furniture_retailer_offers
  ADD COLUMN IF NOT EXISTS package_quantity INTEGER NULL,
  ADD COLUMN IF NOT EXISTS product_condition TEXT NULL,
  ADD COLUMN IF NOT EXISTS pricing_basis TEXT NULL,
  ADD COLUMN IF NOT EXISTS shipping_charge NUMERIC(14, 2) NULL,
  ADD COLUMN IF NOT EXISTS mandatory_additional_charge NUMERIC(14, 2) NULL;

ALTER TABLE public.furniture_retailer_offers
  DROP CONSTRAINT IF EXISTS fro_package_qty_pos,
  ADD CONSTRAINT fro_package_qty_pos
    CHECK (package_quantity IS NULL OR package_quantity >= 1);

ALTER TABLE public.furniture_retailer_offers
  DROP CONSTRAINT IF EXISTS fro_condition_valid,
  ADD CONSTRAINT fro_condition_valid
    CHECK (
      product_condition IS NULL
      OR product_condition IN ('new', 'open_box', 'refurbished', 'floor_model', 'used')
    );

ALTER TABLE public.furniture_retailer_offers
  DROP CONSTRAINT IF EXISTS fro_pricing_basis_valid,
  ADD CONSTRAINT fro_pricing_basis_valid
    CHECK (
      pricing_basis IS NULL
      OR pricing_basis IN ('unit', 'set', 'pair', 'bundle')
    );

ALTER TABLE public.furniture_retailer_offers
  DROP CONSTRAINT IF EXISTS fro_shipping_nonneg,
  ADD CONSTRAINT fro_shipping_nonneg
    CHECK (shipping_charge IS NULL OR shipping_charge >= 0);

ALTER TABLE public.furniture_retailer_offers
  DROP CONSTRAINT IF EXISTS fro_mandatory_charge_nonneg,
  ADD CONSTRAINT fro_mandatory_charge_nonneg
    CHECK (mandatory_additional_charge IS NULL OR mandatory_additional_charge >= 0);

CREATE INDEX IF NOT EXISTS idx_fro_variant_currency_active
  ON public.furniture_retailer_offers (variant_id, currency, current_price ASC)
  WHERE offer_status = 'active';
