# Ruumivo — Product Attributes, Pricing & Availability Management (`PART 13.7`)

> **Status:** **`CONDITIONAL PASS` — Forward Migration, Observation History Table, Inherited Readiness Policy (`pub-policy-v1.1.0`), Decimal Pricing & Freshness Services, Admin APIs, `/admin/attributes`, `/admin/offers` & Product Editor Panels Complete; Live PostgreSQL/RLS/Concurrency, `PART 13.3` `AdminLayout` & `PART 13.8` Brand/Retailer Management Pending**

---

## 1. Attribute Architecture & Category Inheritance

- Reuses `PART 13.1` tables without competing schemas: `furniture_attribute_definitions` (`code`, `data_type`, `unit`, `scope`, `allowed_options`, `validation_rules`), `furniture_category_attributes`, `furniture_product_attribute_values`, and `furniture_variant_attribute_values`.
- Supported types: `text`, `integer`, `decimal`, `boolean`, `enum`, `multi_enum`. Unknown values remain omitted / `NULL` (never `0` or `false`).
- `code` and `data_type` are immutable after creation; removing `allowed_options` values still referenced by existing rows fails with `409 ATTRIBUTE_OPTION_IN_USE`.
- Deterministic inheritance (`public.get_effective_category_attributes(UUID)`): traverses category → parent up to depth `3`; **child bindings override parent bindings** on `(is_required, sort_order)`.
- `admin_check_product_readiness` (`pub-policy-v1.1.0`) enforces all inherited active required category attributes; `admin_replace_category_attributes`, `admin_replace_product_attributes`, and `admin_replace_variant_attributes` reject changes that invalidate already-published products (`409 PUBLISHED_INTEGRITY_VIOLATION`).
- No production attributes are auto-seeded.

---

## 2. Retailer Offers, Pricing, Discounts & Freshness

- Reuses `furniture_retailer_offers` and `furniture_retailers` (`Canonical Product → Product Variant → Retailer Offer`).
- Currency allowlist enforced in SQL & Pydantic: `INR` (default), `USD`, `EUR`, `GBP`. **No silent cross-currency aggregation or invented FX conversion.**
- Authoritative monetary math uses PostgreSQL `NUMERIC(14, 2)` and Python `Decimal` (`ROUND_HALF_UP`); binary `float` and `bool` are rejected. Frontend discount previews use exact `BigInt` scaled-by-100 integer math.
- **Verified Discounts Only (`compute_verified_discount`):** computed strictly when `current_price` and `reference_price` are known, same currency, `reference_price > 0`, `current_price < reference_price`, and `reference_price_type IN ('mrp_verified', 'list_price_verified')`. Never labels unverified prices as MRP.
- **Freshness Policy:** Price observations fresh for `24h`; availability observations fresh for `12h` (`fresh`, `stale`, `unknown`). Stale `in_stock` observations are never presented as confirmed current availability.
- **Retailer URL Security:** Reuses `is_safe_https_url` and `validate_retailer_destination_url` against `furniture_retailers.approved_hosts` with zero server-side fetching or scraping.
- **Append-Only Price History:** New `public.furniture_offer_observations` table (`prevent_append_only_ledger_mutation()`, RLS enabled, `service_role`-only) logs observations transactionally; out-of-order older timestamps fail with `409 STALE_OBSERVATION`.
- **Read-Only Summary:** `ProductPriceSummaryService.summarize()` groups strictly per currency, excludes inactive/expired offers, and distinguishes observed retailer prices from purchasability.

---

## 3. Administrative APIs & RBAC

All endpoints enforce `Cache-Control: private, no-store`:
- **Attributes (`api/app/api/v1/endpoints/admin_attributes.py`):**
  - `GET /api/v1/admin/attributes` (`catalogue.read`), `POST /api/v1/admin/attributes` (`catalogue.attributes.manage` + `catalogue.categories.update` in RPC)
  - `GET /api/v1/admin/attributes/{attribute_id}` (`catalogue.read`), `PATCH /api/v1/admin/attributes/{attribute_id}` (`catalogue.attributes.manage` + `catalogue.categories.update` in RPC)
  - `GET /api/v1/admin/categories/{category_id}/attributes` (`catalogue.read`), `PUT /api/v1/admin/categories/{category_id}/attributes` (replaces direct bindings; inherits ancestors)
  - `GET/PUT /api/v1/admin/products/{product_id}/attributes` (complete collection replace; draft-only for `PRODUCT_EDITOR`)
  - `GET/PUT /api/v1/admin/products/{product_id}/variants/{variant_id}/attributes` (complete collection replace; draft-only for `PRODUCT_EDITOR`)
- **Offers (`api/app/api/v1/endpoints/admin_offers.py`):**
  - `GET /api/v1/admin/products/{product_id}/variants/{variant_id}/offers` & `/price-summary` (`catalogue.read`)
  - `POST /api/v1/admin/products/{product_id}/variants/{variant_id}/offers` (`catalogue.offers.manage`, starts `inactive`)
  - `GET /api/v1/admin/offers` & `GET /api/v1/admin/offers/{offer_id}` & `/observations` (`catalogue.read`)
  - `PATCH /api/v1/admin/offers/{offer_id}` (`catalogue.offers.manage`; status changes disallowed via PATCH)
  - `POST /api/v1/admin/offers/{offer_id}/deactivate` & `/reactivate` (`catalogue.offers.manage`)

---

## 4. Administrative Frontend & Verification

- Pages: `/admin/attributes` (`AttributesManagementWorkspace`), `/admin/offers` (`OffersManagementWorkspace`), plus `<ProductSpecsOffersPanel />` inside `ProductEditorForm` and 11 CSRF-guarded Next.js proxy routes under `web/src/app/api/admin/`.
- Offline tests: `api/tests/test_attributes_offers.py` and `web/tests/attributes-offers.test.mjs`.
- Not executed / pending: live PostgreSQL execution of `supabase/tests/furniture_attributes_pricing_verification.sql`, RLS & concurrency tests, authenticated browser walkthrough (`320px–1440px`), `PART 13.3` `AdminLayout`, and `PART 13.8` Brand & Retailer Management.
