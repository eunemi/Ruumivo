"""Read-only Public Furniture Catalogue service & Supabase repository (PART 13.9).

Enforces strict fail-closed eligibility across:
  - Product publication lifecycle (`publication_status == 'published'`)
  - Effective category ancestor active status (depth <= 3)
  - Active variants & active brands
  - Ready media with explicitly approved rights (`licensed`, `manufacturer_authorized`, `owned`)
  - Active retailer offers with active retailers AND verified active destination domains
    validated through `RetailerUrlValidator` (no unverified host bypass)
  - Per-currency observed pricing summaries via `ProductPriceSummaryService` (no FX mixing)
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from decimal import Decimal
import math
from typing import Any, Protocol
from uuid import UUID

from fastapi import status
from supabase import AsyncClient

from app.core.errors import AppError
from app.schemas.attributes_offers import (
    AVAILABILITY_FRESHNESS_HOURS,
    PRICE_FRESHNESS_HOURS,
    CurrencyPriceSummary,
    ProductPriceSummaryService,
    RetailerOfferResponse,
    SupportedCurrency,
    classify_freshness,
    compute_verified_discount,
)
from app.schemas.media import (
    APPROVAL_RIGHTS_STATUSES,
    CATALOGUE_MEDIA_BUCKET,
    CATALOGUE_SIGNED_URL_TTL_SECONDS,
)
from app.schemas.public_catalogue import (
    INR_BUDGET_RANGE_MAP,
    ROOM_TYPE_LABELS,
    PublicAppliedFilters,
    PublicAttributeSummary,
    PublicAvailabilitySummary,
    PublicBrandListResponse,
    PublicBrandRef,
    PublicBrandSummary,
    PublicCatalogueCollectionsResponse,
    PublicCatalogueSort,
    PublicCategoryDetailResponse,
    PublicCategoryListResponse,
    PublicCategoryRef,
    PublicCategorySummary,
    PublicCollectionSummary,
    PublicMediaAsset,
    PublicProductCard,
    PublicProductListResponse,
    PublicProductSummaryResponse,
    PublicRetailerOfferSummary,
    PublicRetailerSummary,
    PublicRoomTypeSummary,
    PublicStyleListResponse,
    PublicStyleRef,
    PublicStyleSummary,
    PublicVariantSummary,
    PublicBudgetRangeKey,
)
from app.schemas.rooms import ROOM_TYPES, RoomType
from app.services.retailer_urls import ApprovedRetailerDomain, RetailerUrlValidator

_SMALL_SPACE_MAX_DIM_MM = 1600
_BUDGET_FRIENDLY_INR_MAX = Decimal("15000")
_COLLECTION_ITEM_LIMIT = 4


def _parse_dt(raw: Any) -> datetime | None:
    if raw is None:
        return None
    if isinstance(raw, datetime):
        return raw if raw.tzinfo is not None else raw.replace(tzinfo=timezone.utc)
    try:
        parsed = datetime.fromisoformat(str(raw).replace("Z", "+00:00"))
        return parsed if parsed.tzinfo is not None else parsed.replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def _parse_decimal(raw: Any) -> Decimal | None:
    if raw is None or isinstance(raw, bool):
        return None
    try:
        val = Decimal(str(raw))
        return val if val >= Decimal("0") and val.is_finite() else None
    except Exception:
        return None


def _safe_int(raw: Any) -> int | None:
    if raw is None or isinstance(raw, bool):
        return None
    try:
        val = int(raw)
        return val if val > 0 else None
    except (TypeError, ValueError):
        return None


def _not_found(code: str, message: str) -> AppError:
    return AppError(
        status_code=status.HTTP_404_NOT_FOUND,
        code=code,
        message=message,
        headers={"Cache-Control": "private, no-store"},
    )


def _bad_request(code: str, message: str) -> AppError:
    return AppError(
        status_code=status.HTTP_400_BAD_REQUEST,
        code=code,
        message=message,
        headers={"Cache-Control": "private, no-store"},
    )


def is_category_effectively_active(
    category_id: str,
    cat_map: dict[str, dict[str, Any]],
) -> bool:
    """Walks ancestor chain (bounded) to verify every ancestor is active with no cycle."""
    visited: set[str] = set()
    cur: str | None = category_id
    for _ in range(5):
        if not cur:
            return True
        if cur in visited:
            return False
        visited.add(cur)
        row = cat_map.get(cur)
        if not row or not bool(row.get("is_active", False)):
            return False
        parent = row.get("parent_id")
        cur = str(parent) if parent else None
    return False


def category_depth_and_breadcrumbs(
    category_id: str,
    cat_map: dict[str, dict[str, Any]],
) -> tuple[int, list[PublicCategoryRef]]:
    chain: list[dict[str, Any]] = []
    visited: set[str] = set()
    cur: str | None = category_id
    for _ in range(5):
        if not cur or cur in visited:
            break
        visited.add(cur)
        row = cat_map.get(cur)
        if not row:
            break
        chain.append(row)
        parent = row.get("parent_id")
        cur = str(parent) if parent else None
    chain.reverse()
    refs = [
        PublicCategoryRef(
            id=UUID(str(r["id"])),
            slug=str(r["slug"]),
            name=str(r["name"]),
        )
        for r in chain
    ]
    return min(max(len(chain), 1), 3), refs


def collect_active_descendant_ids(
    root_id: str,
    active_cat_map: dict[str, dict[str, Any]],
) -> set[str]:
    result = {root_id}
    children_by_parent: dict[str, list[str]] = {}
    for cid, row in active_cat_map.items():
        pid = row.get("parent_id")
        if pid and str(pid) in active_cat_map:
            children_by_parent.setdefault(str(pid), []).append(cid)
    stack = [root_id]
    while stack:
        node = stack.pop()
        for child_id in children_by_parent.get(node, ()):
            if child_id not in result:
                result.add(child_id)
                stack.append(child_id)
    return result


def format_attribute_value(
    defn: dict[str, Any],
    row: dict[str, Any],
) -> str | None:
    dt = str(defn.get("data_type") or "")
    if dt == "text" and row.get("value_text") is not None:
        val = str(row["value_text"]).strip()
        return val or None
    if dt == "integer" and row.get("value_integer") is not None and not isinstance(row["value_integer"], bool):
        return str(int(row["value_integer"]))
    if dt == "decimal" and row.get("value_decimal") is not None:
        return str(Decimal(str(row["value_decimal"])).normalize())
    if dt == "boolean" and isinstance(row.get("value_boolean"), bool):
        return "Yes" if row["value_boolean"] else "No"
    if dt == "enum" and row.get("value_enum") is not None:
        return str(row["value_enum"]).replace("_", " ").strip() or None
    if dt == "multi_enum" and isinstance(row.get("value_multi_enum"), list):
        items = [str(x).replace("_", " ").strip() for x in row["value_multi_enum"] if str(x).strip()]
        return ", ".join(items) if items else None
    return None


@dataclass(slots=True)
class _EligibleOfferRecord:
    public_offer: PublicRetailerOfferSummary
    price_eval: RetailerOfferResponse


@dataclass(slots=True)
class _Snapshot:
    now: datetime
    active_cats: dict[str, dict[str, Any]]
    active_brands: dict[str, dict[str, Any]]
    active_styles: dict[str, dict[str, Any]]
    active_retailers: dict[str, dict[str, Any]]
    domains_by_retailer: dict[str, list[ApprovedRetailerDomain]]
    products: list[dict[str, Any]]
    variants_by_product: dict[str, list[dict[str, Any]]]
    images_by_product: dict[str, list[dict[str, Any]]]
    offers_by_product: dict[str, list[_EligibleOfferRecord]]
    styles_by_product: dict[str, list[dict[str, Any]]]
    rooms_by_product: dict[str, list[RoomType]]
    attr_defs: dict[str, dict[str, Any]]
    prod_attrs_by_product: dict[str, list[dict[str, Any]]]
    var_attrs_by_variant: dict[str, list[dict[str, Any]]] = field(default_factory=dict)
    cat_attrs_by_category: dict[str, list[dict[str, Any]]] = field(default_factory=dict)


class PublicCatalogueBackend(Protocol):
    async def list_categories(self) -> PublicCategoryListResponse: ...
    async def get_category(self, slug: str) -> PublicCategoryDetailResponse: ...
    async def list_products(
        self,
        *,
        category: str | None = None,
        brand: str | None = None,
        style: str | None = None,
        room_type: RoomType | None = None,
        currency: SupportedCurrency = "INR",
        budget_range: PublicBudgetRangeKey | None = None,
        min_price: Decimal | None = None,
        max_price: Decimal | None = None,
        max_price_exclusive: bool = False,
        sort_by: PublicCatalogueSort = "newest",
        page: int = 1,
        limit: int = 24,
    ) -> PublicProductListResponse: ...
    async def get_product_summary(self, slug: str) -> PublicProductSummaryResponse: ...
    async def list_brands(self) -> PublicBrandListResponse: ...
    async def list_styles(self) -> PublicStyleListResponse: ...
    async def get_collections(
        self,
        *,
        currency: SupportedCurrency = "INR",
    ) -> PublicCatalogueCollectionsResponse: ...


class SupabasePublicCatalogueRepository:
    """Read-only repository enforcing server-side eligibility before signing Storage URLs."""

    def __init__(
        self,
        admin_client: AsyncClient,
        *,
        signed_url_ttl_seconds: int = CATALOGUE_SIGNED_URL_TTL_SECONDS,
    ) -> None:
        self._client = admin_client
        self._ttl = signed_url_ttl_seconds

    async def _sign_url(self, storage_path: Any, cache: dict[str, str | None]) -> str | None:
        if not storage_path:
            return None
        key = str(storage_path)
        if key in cache:
            return cache[key]
        try:
            signed = await self._client.storage.from_(CATALOGUE_MEDIA_BUCKET).create_signed_url(
                key,
                self._ttl,
            )
            url = (
                signed.get("signedURL") or signed.get("signedUrl")
                if isinstance(signed, dict)
                else None
            )
            cache[key] = str(url) if url else None
        except Exception:
            cache[key] = None
        return cache[key]

    async def _load_snapshot(self) -> _Snapshot:
        now = datetime.now(timezone.utc)
        cats_res = await self._client.table("furniture_categories").select(
            "id, slug, name, description, parent_id, sort_order, is_active, "
            "image_path, image_thumbnail_path, image_card_path, image_alt_text, "
            "image_width, image_height, image_is_public_eligible, "
            "image_media_status, image_rights_status"
        ).execute()
        all_cats = {
            str(r["id"]): r for r in (cats_res.data or []) if isinstance(r, dict)
        }
        active_cats = {
            cid: row
            for cid, row in all_cats.items()
            if is_category_effectively_active(cid, all_cats)
        }

        brands_res = await self._client.table("furniture_brands").select(
            "id, slug, name, description, country_code, is_active, "
            "logo_path, logo_alt_text, logo_width, logo_height, logo_rights_status"
        ).eq("is_active", True).execute()
        active_brands = {
            str(r["id"]): r for r in (brands_res.data or []) if isinstance(r, dict)
        }

        styles_res = await self._client.table("interior_styles").select(
            "id, slug, name, description, category, sort_order, is_active"
        ).eq("is_active", True).order("sort_order").order("name").execute()
        active_styles = {
            str(r["id"]): r for r in (styles_res.data or []) if isinstance(r, dict)
        }

        prods_res = await self._client.table("furniture_products").select(
            "id, category_id, brand_id, name, slug, short_description, description, "
            "manufacturer_model_number, publication_status, published_at, created_at, updated_at"
        ).eq("publication_status", "published").execute()
        products = [
            r
            for r in (prods_res.data or [])
            if isinstance(r, dict)
            and r.get("publication_status") == "published"
            and str(r.get("category_id") or "") in active_cats
        ]
        product_ids = {str(p["id"]) for p in products}

        if not product_ids:
            return _Snapshot(
                now=now,
                active_cats=active_cats,
                active_brands=active_brands,
                active_styles=active_styles,
                active_retailers={},
                domains_by_retailer={},
                products=[],
                variants_by_product={},
                images_by_product={},
                offers_by_product={},
                styles_by_product={},
                rooms_by_product={},
                attr_defs={},
                prod_attrs_by_product={},
            )

        retailers_res = await self._client.table("furniture_retailers").select(
            "id, slug, name, country_code, is_active, "
            "logo_path, logo_alt_text, logo_rights_status"
        ).eq("is_active", True).execute()
        active_retailers = {
            str(r["id"]): r for r in (retailers_res.data or []) if isinstance(r, dict)
        }

        domains_res = await self._client.table("furniture_retailer_domains").select(
            "retailer_id, hostname, allow_subdomains, verification_status, is_active"
        ).eq("is_active", True).eq("verification_status", "verified").execute()
        domains_by_retailer: dict[str, list[ApprovedRetailerDomain]] = {}
        for d in (domains_res.data or []):
            if not isinstance(d, dict):
                continue
            rid = str(d.get("retailer_id") or "")
            if rid in active_retailers and bool(d.get("is_active", False)) and d.get("verification_status") == "verified":
                domains_by_retailer.setdefault(rid, []).append(
                    ApprovedRetailerDomain(
                        hostname=str(d["hostname"]),
                        allow_subdomains=bool(d.get("allow_subdomains", False)),
                        verification_status="verified",
                        is_active=True,
                    )
                )

        vars_res = await self._client.table("furniture_product_variants").select(
            "id, product_id, sku, variant_name, is_default, is_active, "
            "color_name, color_hex, width_mm, depth_mm, height_mm, weight_grams"
        ).eq("is_active", True).execute()
        variants_by_product: dict[str, list[dict[str, Any]]] = {}
        variant_lookup: dict[str, dict[str, Any]] = {}
        for v in (vars_res.data or []):
            if not isinstance(v, dict) or not bool(v.get("is_active", False)):
                continue
            pid = str(v.get("product_id") or "")
            if pid not in product_ids:
                continue
            variants_by_product.setdefault(pid, []).append(v)
            variant_lookup[str(v["id"])] = v

        for vlist in variants_by_product.values():
            vlist.sort(key=lambda x: (0 if x.get("is_default") else 1, str(x.get("variant_name") or ""), str(x.get("id") or "")))

        imgs_res = await self._client.table("furniture_product_images").select(
            "id, product_id, variant_id, storage_path, thumbnail_path, card_path, detail_path, "
            "alt_text, image_role, sort_order, width, height, "
            "is_public_eligible, media_status, rights_status"
        ).eq("is_public_eligible", True).eq("media_status", "ready").execute()
        images_by_product: dict[str, list[dict[str, Any]]] = {}
        for img in (imgs_res.data or []):
            if not isinstance(img, dict):
                continue
            if not bool(img.get("is_public_eligible", False)):
                continue
            if img.get("media_status") != "ready":
                continue
            if img.get("rights_status") not in APPROVAL_RIGHTS_STATUSES:
                continue
            pid = str(img.get("product_id") or "")
            if pid not in product_ids:
                continue
            vid = img.get("variant_id")
            if vid is not None and str(vid) not in variant_lookup:
                continue
            images_by_product.setdefault(pid, []).append(img)

        for ilist in images_by_product.values():
            ilist.sort(
                key=lambda r: (
                    0 if r.get("variant_id") is None else 1,
                    0 if r.get("image_role") == "primary" else 1,
                    int(r.get("sort_order") or 0),
                    str(r.get("id") or ""),
                )
            )

        offers_res = await self._client.table("furniture_retailer_offers").select(
            "id, variant_id, retailer_id, product_url, currency, current_price, "
            "reference_price, reference_price_type, tax_included, delivery_included, "
            "installation_included, availability_status, offer_status, "
            "price_observed_at, availability_observed_at, created_at, updated_at"
        ).eq("offer_status", "active").execute()
        offers_by_product: dict[str, list[_EligibleOfferRecord]] = {}
        for raw_offer in (offers_res.data or []):
            if not isinstance(raw_offer, dict):
                continue
            if raw_offer.get("offer_status") != "active":
                continue
            vid = str(raw_offer.get("variant_id") or "")
            variant = variant_lookup.get(vid)
            if not variant:
                continue
            rid = str(raw_offer.get("retailer_id") or "")
            retailer = active_retailers.get(rid)
            if not retailer:
                continue
            domains = domains_by_retailer.get(rid)
            if not domains:
                continue
            url = str(raw_offer.get("product_url") or "")
            try:
                RetailerUrlValidator.validate_url(
                    url,
                    retailer_is_active=True,
                    domains=domains,
                )
            except ValueError:
                continue

            currency = str(raw_offer.get("currency") or "INR")
            if currency not in ("INR", "USD", "EUR", "GBP"):
                continue

            cp = _parse_decimal(raw_offer.get("current_price"))
            rp = _parse_decimal(raw_offer.get("reference_price"))
            ref_type = raw_offer.get("reference_price_type")
            d_amt, d_pct = compute_verified_discount(
                current_price=cp,
                reference_price=rp,
                reference_price_type=ref_type,
            )
            p_obs = _parse_dt(raw_offer.get("price_observed_at"))
            a_obs = _parse_dt(raw_offer.get("availability_observed_at"))
            p_fresh = classify_freshness(p_obs, max_age_hours=PRICE_FRESHNESS_HOURS, now=now)
            a_fresh = classify_freshness(a_obs, max_age_hours=AVAILABILITY_FRESHNESS_HOURS, now=now)
            avail = str(raw_offer.get("availability_status") or "unknown")
            if avail not in ("in_stock", "out_of_stock", "preorder", "unknown"):
                avail = "unknown"

            # Zero internal credentials or identifiers passed to public offer contract.
            public_offer = PublicRetailerOfferSummary(
                id=UUID(str(raw_offer["id"])),
                variant_id=UUID(vid),
                variant_name=str(variant.get("variant_name") or "Standard"),
                retailer=PublicRetailerSummary(
                    id=UUID(rid),
                    slug=str(retailer["slug"]),
                    name=str(retailer["name"]),
                    country_code=retailer.get("country_code"),
                    logo_url=None,
                    logo_alt_text=None,
                ),
                product_url=url,
                currency=currency,  # type: ignore[arg-type]
                current_price=cp,
                reference_price=rp,
                reference_price_type=ref_type,  # type: ignore[arg-type]
                discount_amount=d_amt,
                discount_percentage=d_pct,
                availability_status=avail,  # type: ignore[arg-type]
                price_observed_at=p_obs,
                availability_observed_at=a_obs,
                price_freshness=p_fresh,
                availability_freshness=a_fresh,
                tax_included=raw_offer.get("tax_included") if isinstance(raw_offer.get("tax_included"), bool) else None,
                delivery_included=raw_offer.get("delivery_included") if isinstance(raw_offer.get("delivery_included"), bool) else None,
                installation_included=raw_offer.get("installation_included") if isinstance(raw_offer.get("installation_included"), bool) else None,
            )
            # Bridge safely into existing `ProductPriceSummaryService` without exposing internal IDs.
            price_eval = RetailerOfferResponse(
                id=public_offer.id,
                variant_id=public_offer.variant_id,
                retailer_id=UUID(rid),
                external_product_identifier="redacted",
                product_url=url,
                currency=currency,  # type: ignore[arg-type]
                current_price=cp,
                reference_price=rp,
                reference_price_type=ref_type,  # type: ignore[arg-type]
                discount_amount=d_amt,
                discount_percentage=d_pct,
                availability_status=avail,  # type: ignore[arg-type]
                offer_status="active",
                price_observed_at=p_obs,
                availability_observed_at=a_obs,
                price_freshness=p_fresh,
                availability_freshness=a_fresh,
                created_at=_parse_dt(raw_offer.get("created_at")) or now,
                updated_at=_parse_dt(raw_offer.get("updated_at")) or now,
            )
            pid = str(variant["product_id"])
            offers_by_product.setdefault(pid, []).append(
                _EligibleOfferRecord(public_offer=public_offer, price_eval=price_eval)
            )

        ps_res = await self._client.table("furniture_product_styles").select(
            "product_id, style_id"
        ).execute()
        styles_by_product: dict[str, list[dict[str, Any]]] = {}
        for row in (ps_res.data or []):
            if not isinstance(row, dict):
                continue
            pid = str(row.get("product_id") or "")
            sid = str(row.get("style_id") or "")
            if pid in product_ids and sid in active_styles:
                styles_by_product.setdefault(pid, []).append(active_styles[sid])
        for slist in styles_by_product.values():
            slist.sort(key=lambda r: (int(r.get("sort_order") or 0), str(r.get("name") or "")))

        pr_res = await self._client.table("furniture_product_room_types").select(
            "product_id, room_type"
        ).execute()
        rooms_by_product: dict[str, list[RoomType]] = {}
        for row in (pr_res.data or []):
            if not isinstance(row, dict):
                continue
            pid = str(row.get("product_id") or "")
            rt = str(row.get("room_type") or "")
            if pid in product_ids and rt in ROOM_TYPES:
                rooms_by_product.setdefault(pid, []).append(rt)  # type: ignore[arg-type]
        for rlist in rooms_by_product.values():
            rlist.sort()

        attr_defs_res = await self._client.table("furniture_attribute_definitions").select(
            "id, code, name, data_type, unit, scope, is_filterable, sort_order, is_active"
        ).eq("is_active", True).execute()
        attr_defs = {
            str(r["id"]): r for r in (attr_defs_res.data or []) if isinstance(r, dict)
        }
        prod_attrs_res = await self._client.table("furniture_product_attribute_values").select(
            "product_id, attribute_id, value_text, value_integer, value_decimal, "
            "value_boolean, value_enum, value_multi_enum"
        ).execute()
        prod_attrs_by_product: dict[str, list[dict[str, Any]]] = {}
        for row in (prod_attrs_res.data or []):
            if not isinstance(row, dict):
                continue
            pid = str(row.get("product_id") or "")
            aid = str(row.get("attribute_id") or "")
            if pid in product_ids and aid in attr_defs:
                prod_attrs_by_product.setdefault(pid, []).append(row)

        var_attrs_res = await self._client.table("furniture_variant_attribute_values").select(
            "variant_id, attribute_id, value_text, value_integer, value_decimal, "
            "value_boolean, value_enum, value_multi_enum"
        ).execute()
        var_attrs_by_variant: dict[str, list[dict[str, Any]]] = {}
        for row in (var_attrs_res.data or []):
            if not isinstance(row, dict):
                continue
            vid = str(row.get("variant_id") or "")
            aid = str(row.get("attribute_id") or "")
            if vid in variant_lookup and aid in attr_defs:
                var_attrs_by_variant.setdefault(vid, []).append(row)

        cat_attrs_res = await self._client.table("furniture_category_attributes").select(
            "category_id, attribute_id, is_required, sort_order"
        ).execute()
        cat_attrs_by_category: dict[str, list[dict[str, Any]]] = {}
        for row in (cat_attrs_res.data or []):
            if not isinstance(row, dict):
                continue
            cid = str(row.get("category_id") or "")
            aid = str(row.get("attribute_id") or "")
            if cid in active_cats and aid in attr_defs:
                cat_attrs_by_category.setdefault(cid, []).append(row)

        return _Snapshot(
            now=now,
            active_cats=active_cats,
            active_brands=active_brands,
            active_styles=active_styles,
            active_retailers=active_retailers,
            domains_by_retailer=domains_by_retailer,
            products=products,
            variants_by_product=variants_by_product,
            images_by_product=images_by_product,
            offers_by_product=offers_by_product,
            styles_by_product=styles_by_product,
            rooms_by_product=rooms_by_product,
            attr_defs=attr_defs,
            prod_attrs_by_product=prod_attrs_by_product,
            var_attrs_by_variant=var_attrs_by_variant,
            cat_attrs_by_category=cat_attrs_by_category,
        )

    def _summarize_currency(
        self,
        snap: _Snapshot,
        pid: str,
        currency: SupportedCurrency,
    ) -> CurrencyPriceSummary | None:
        evals = [
            o.price_eval
            for o in snap.offers_by_product.get(pid, ())
            if o.price_eval.currency == currency
        ]
        if not evals:
            return None
        summaries = ProductPriceSummaryService.summarize(evals, now=snap.now)
        return summaries[0] if summaries else None

    def _availability_summary(
        self,
        snap: _Snapshot,
        pid: str,
        currency: SupportedCurrency,
    ) -> PublicAvailabilitySummary:
        records = [
            o.price_eval
            for o in snap.offers_by_product.get(pid, ())
            if o.price_eval.currency == currency
        ]
        if not records:
            records = [o.price_eval for o in snap.offers_by_product.get(pid, ())]
        if not records:
            return PublicAvailabilitySummary(
                status="unknown",
                freshness="unknown",
                eligible_offer_count=0,
                eligible_retailer_count=0,
                last_observed_at=None,
            )
        obs = [r.availability_observed_at for r in records if r.availability_observed_at is not None]
        latest = max(obs) if obs else None
        status_pick: Any = "unknown"
        if any(r.availability_status == "in_stock" and r.availability_freshness == "fresh" for r in records):
            status_pick = "in_stock"
        elif any(r.availability_status == "preorder" and r.availability_freshness == "fresh" for r in records):
            status_pick = "preorder"
        elif any(r.availability_status == "in_stock" for r in records):
            status_pick = "in_stock"
        elif any(r.availability_status == "preorder" for r in records):
            status_pick = "preorder"
        elif any(r.availability_status == "out_of_stock" for r in records):
            status_pick = "out_of_stock"
        return PublicAvailabilitySummary(
            status=status_pick,
            freshness=classify_freshness(latest, max_age_hours=AVAILABILITY_FRESHNESS_HOURS, now=snap.now),
            eligible_offer_count=len(records),
            eligible_retailer_count=len({r.retailer_id for r in records}),
            last_observed_at=latest,
        )

    async def _build_signed_image(
        self,
        img: dict[str, Any],
        sign_cache: dict[str, str | None],
    ) -> PublicMediaAsset | None:
        full_url = await self._sign_url(img.get("storage_path"), sign_cache)
        if not full_url:
            return None
        return PublicMediaAsset(
            id=UUID(str(img["id"])),
            alt_text=str(img.get("alt_text") or "Furniture product photograph"),
            width=_safe_int(img.get("width")),
            height=_safe_int(img.get("height")),
            thumbnail_url=await self._sign_url(img.get("thumbnail_path"), sign_cache),
            card_url=await self._sign_url(img.get("card_path"), sign_cache),
            detail_url=await self._sign_url(img.get("detail_path"), sign_cache),
            full_url=full_url,
            expires_in=self._ttl,
        )

    async def _build_card(
        self,
        snap: _Snapshot,
        prod: dict[str, Any],
        *,
        currency: SupportedCurrency,
        sign_cache: dict[str, str | None],
    ) -> PublicProductCard:
        pid = str(prod["id"])
        cat = snap.active_cats[str(prod["category_id"])]
        brand_row = snap.active_brands.get(str(prod.get("brand_id") or ""))
        brand_ref = (
            PublicBrandRef(
                id=UUID(str(brand_row["id"])),
                slug=str(brand_row["slug"]),
                name=str(brand_row["name"]),
                country_code=brand_row.get("country_code"),
            )
            if brand_row
            else None
        )
        primary_image: PublicMediaAsset | None = None
        for img in snap.images_by_product.get(pid, ()):
            primary_image = await self._build_signed_image(img, sign_cache)
            if primary_image is not None:
                break

        variants = snap.variants_by_product.get(pid, [])
        default_variant = (
            PublicVariantSummary(
                id=UUID(str(variants[0]["id"])),
                sku=str(variants[0]["sku"]) if variants[0].get("sku") else None,
                variant_name=str(variants[0].get("variant_name") or "Standard"),
                is_default=bool(variants[0].get("is_default", False)),
                color_name=variants[0].get("color_name"),
                color_hex=variants[0].get("color_hex"),
                width_mm=_safe_int(variants[0].get("width_mm")),
                depth_mm=_safe_int(variants[0].get("depth_mm")),
                height_mm=_safe_int(variants[0].get("height_mm")),
                weight_grams=_safe_int(variants[0].get("weight_grams")),
            )
            if variants
            else None
        )

        price_summary = self._summarize_currency(snap, pid, currency)
        avail_summary = self._availability_summary(snap, pid, currency)

        # Pick best eligible offer in requested currency (lowest priced first, then fresh).
        currency_offers = [
            o.public_offer
            for o in snap.offers_by_product.get(pid, ())
            if o.public_offer.currency == currency
        ]
        currency_offers.sort(
            key=lambda o: (
                0 if o.current_price is not None else 1,
                o.current_price if o.current_price is not None else Decimal("999999999999"),
                0 if o.price_freshness == "fresh" else 1,
                str(o.id),
            )
        )
        primary_offer = currency_offers[0] if currency_offers else None
        if primary_offer is not None:
            ret_row = snap.active_retailers.get(str(primary_offer.retailer.id))
            if ret_row and ret_row.get("logo_path") and ret_row.get("logo_rights_status") in APPROVAL_RIGHTS_STATUSES:
                logo_url = await self._sign_url(ret_row.get("logo_path"), sign_cache)
                if logo_url:
                    primary_offer = primary_offer.model_copy(
                        update={
                            "retailer": primary_offer.retailer.model_copy(
                                update={
                                    "logo_url": logo_url,
                                    "logo_alt_text": ret_row.get("logo_alt_text") or primary_offer.retailer.name,
                                }
                            )
                        }
                    )

        styles = [
            PublicStyleRef(id=UUID(str(s["id"])), slug=str(s["slug"]), name=str(s["name"]))
            for s in snap.styles_by_product.get(pid, ())
        ]
        return PublicProductCard(
            id=UUID(pid),
            slug=str(prod["slug"]),
            name=str(prod["name"]),
            short_description=prod.get("short_description"),
            category=PublicCategoryRef(
                id=UUID(str(cat["id"])),
                slug=str(cat["slug"]),
                name=str(cat["name"]),
            ),
            brand=brand_ref,
            primary_image=primary_image,
            price_summary=price_summary,
            availability_summary=avail_summary,
            eligible_variant_count=len(variants),
            default_variant=default_variant,
            primary_offer=primary_offer,
            styles=styles,
            room_types=list(snap.rooms_by_product.get(pid, ())),
            updated_at=_parse_dt(prod.get("updated_at")) or snap.now,
        )

    def _category_product_counts(self, snap: _Snapshot) -> dict[str, int]:
        direct: dict[str, int] = {}
        for p in snap.products:
            cid = str(p["category_id"])
            direct[cid] = direct.get(cid, 0) + 1
        totals: dict[str, int] = {}
        for cid in snap.active_cats:
            desc = collect_active_descendant_ids(cid, snap.active_cats)
            totals[cid] = sum(direct.get(d, 0) for d in desc)
        return totals

    async def _build_category_summary(
        self,
        snap: _Snapshot,
        cid: str,
        counts: dict[str, int],
        sign_cache: dict[str, str | None],
        *,
        include_children: bool,
    ) -> PublicCategorySummary:
        row = snap.active_cats[cid]
        depth, _ = category_depth_and_breadcrumbs(cid, snap.active_cats)
        image: PublicMediaAsset | None = None
        if (
            row.get("image_path")
            and bool(row.get("image_is_public_eligible", False))
            and row.get("image_media_status") == "ready"
            and row.get("image_rights_status") in APPROVAL_RIGHTS_STATUSES
        ):
            full_url = await self._sign_url(row.get("image_path"), sign_cache)
            if full_url:
                image = PublicMediaAsset(
                    alt_text=str(row.get("image_alt_text") or row.get("name") or "Category image"),
                    width=_safe_int(row.get("image_width")),
                    height=_safe_int(row.get("image_height")),
                    thumbnail_url=await self._sign_url(row.get("image_thumbnail_path"), sign_cache),
                    card_url=await self._sign_url(row.get("image_card_path"), sign_cache),
                    full_url=full_url,
                    expires_in=self._ttl,
                )
        children: list[PublicCategorySummary] = []
        if include_children:
            child_ids = [
                k for k, v in snap.active_cats.items() if str(v.get("parent_id") or "") == cid
            ]
            child_ids.sort(
                key=lambda k: (int(snap.active_cats[k].get("sort_order") or 0), str(snap.active_cats[k].get("name") or ""), k)
            )
            for child_id in child_ids:
                children.append(
                    await self._build_category_summary(
                        snap, child_id, counts, sign_cache, include_children=True
                    )
                )
        return PublicCategorySummary(
            id=UUID(cid),
            slug=str(row["slug"]),
            name=str(row["name"]),
            description=row.get("description"),
            parent_id=UUID(str(row["parent_id"])) if row.get("parent_id") else None,
            depth=depth,
            sort_order=max(int(row.get("sort_order") or 0), 0),
            eligible_product_count=counts.get(cid, 0),
            image=image,
            children=children,
        )

    async def list_categories(self) -> PublicCategoryListResponse:
        snap = await self._load_snapshot()
        counts = self._category_product_counts(snap)
        sign_cache: dict[str, str | None] = {}
        root_ids = [
            cid
            for cid, row in snap.active_cats.items()
            if not row.get("parent_id") or str(row.get("parent_id")) not in snap.active_cats
        ]
        root_ids.sort(
            key=lambda k: (int(snap.active_cats[k].get("sort_order") or 0), str(snap.active_cats[k].get("name") or ""), k)
        )
        items = [
            await self._build_category_summary(snap, cid, counts, sign_cache, include_children=True)
            for cid in root_ids
        ]
        return PublicCategoryListResponse(items=items)

    async def get_category(self, slug: str) -> PublicCategoryDetailResponse:
        snap = await self._load_snapshot()
        matched_id = next(
            (cid for cid, row in snap.active_cats.items() if str(row.get("slug")) == slug),
            None,
        )
        if not matched_id:
            raise _not_found("CATEGORY_NOT_FOUND", "Category was not found or is unavailable.")
        counts = self._category_product_counts(snap)
        sign_cache: dict[str, str | None] = {}
        _, breadcrumbs = category_depth_and_breadcrumbs(matched_id, snap.active_cats)
        summary = await self._build_category_summary(
            snap, matched_id, counts, sign_cache, include_children=True
        )
        return PublicCategoryDetailResponse(
            category=summary,
            breadcrumbs=breadcrumbs,
            children=summary.children,
        )

    def _room_type_summaries(self, snap: _Snapshot) -> list[PublicRoomTypeSummary]:
        counts: dict[RoomType, int] = {}
        for p in snap.products:
            for rt in set(snap.rooms_by_product.get(str(p["id"]), ())):
                counts[rt] = counts.get(rt, 0) + 1
        return [
            PublicRoomTypeSummary(
                room_type=rt,
                label=ROOM_TYPE_LABELS[rt],
                eligible_product_count=counts[rt],
            )
            for rt in ROOM_TYPES
            if counts.get(rt, 0) > 0
        ]

    def _sort_products(
        self,
        snap: _Snapshot,
        products: list[dict[str, Any]],
        *,
        currency: SupportedCurrency,
        sort_by: PublicCatalogueSort,
    ) -> list[dict[str, Any]]:
        if sort_by == "name_asc":
            return sorted(products, key=lambda p: (str(p.get("name") or "").lower(), str(p["id"])))
        if sort_by == "price_asc":
            def _key_asc(p: dict[str, Any]) -> tuple[int, Decimal, str, str]:
                s = self._summarize_currency(snap, str(p["id"]), currency)
                mp = s.minimum_eligible_price if s else None
                return (0 if mp is not None else 1, mp if mp is not None else Decimal("0"), str(p.get("name") or "").lower(), str(p["id"]))
            return sorted(products, key=_key_asc)
        if sort_by == "price_desc":
            def _key_desc(p: dict[str, Any]) -> tuple[int, Decimal, str, str]:
                s = self._summarize_currency(snap, str(p["id"]), currency)
                mp = s.minimum_eligible_price if s else None
                return (0 if mp is not None else 1, -mp if mp is not None else Decimal("0"), str(p.get("name") or "").lower(), str(p["id"]))
            return sorted(products, key=_key_desc)
        # Default: newest (published_at desc, created_at desc, id desc).
        def _ts(raw: Any) -> float:
            dt = _parse_dt(raw)
            return dt.timestamp() if dt else 0.0
        return sorted(
            products,
            key=lambda p: (-_ts(p.get("published_at")), -_ts(p.get("created_at")), str(p["id"])),
        )

    async def list_products(
        self,
        *,
        category: str | None = None,
        brand: str | None = None,
        style: str | None = None,
        room_type: RoomType | None = None,
        currency: SupportedCurrency = "INR",
        budget_range: PublicBudgetRangeKey | None = None,
        min_price: Decimal | None = None,
        max_price: Decimal | None = None,
        max_price_exclusive: bool = False,
        sort_by: PublicCatalogueSort = "newest",
        page: int = 1,
        limit: int = 24,
    ) -> PublicProductListResponse:
        if budget_range is not None:
            if currency != "INR":
                raise _bad_request(
                    "BUDGET_RANGE_CURRENCY_MISMATCH",
                    "Preset INR budget ranges apply strictly to INR prices.",
                )
            preset = INR_BUDGET_RANGE_MAP[budget_range]
            eff_min: Decimal | None = preset.min_price
            eff_max: Decimal | None = preset.max_price_exclusive
            eff_excl = preset.max_price_exclusive is not None
        else:
            if min_price is not None and max_price is not None and max_price < min_price:
                raise _bad_request(
                    "INVALID_PRICE_RANGE",
                    "max_price must be greater than or equal to min_price.",
                )
            eff_min = min_price
            eff_max = max_price
            eff_excl = max_price_exclusive

        snap = await self._load_snapshot()
        filtered = list(snap.products)

        if category:
            cat_id = next(
                (cid for cid, row in snap.active_cats.items() if str(row.get("slug")) == category),
                None,
            )
            if not cat_id:
                filtered = []
            else:
                allowed_cats = collect_active_descendant_ids(cat_id, snap.active_cats)
                filtered = [p for p in filtered if str(p["category_id"]) in allowed_cats]

        if brand:
            brand_id = next(
                (bid for bid, row in snap.active_brands.items() if str(row.get("slug")) == brand),
                None,
            )
            if not brand_id:
                filtered = []
            else:
                filtered = [p for p in filtered if str(p.get("brand_id") or "") == brand_id]

        if style:
            style_id = next(
                (sid for sid, row in snap.active_styles.items() if str(row.get("slug")) == style),
                None,
            )
            if not style_id:
                filtered = []
            else:
                filtered = [
                    p
                    for p in filtered
                    if any(str(s["id"]) == style_id for s in snap.styles_by_product.get(str(p["id"]), ()))
                ]

        if room_type:
            filtered = [
                p
                for p in filtered
                if room_type in snap.rooms_by_product.get(str(p["id"]), ())
            ]

        if eff_min is not None or eff_max is not None:
            price_matched: list[dict[str, Any]] = []
            for p in filtered:
                summary = self._summarize_currency(snap, str(p["id"]), currency)
                mp = summary.minimum_eligible_price if summary else None
                # Exclude unknown/ineligible/other-currency prices from numeric budget filters.
                if mp is None:
                    continue
                if eff_min is not None and mp < eff_min:
                    continue
                if eff_max is not None:
                    if eff_excl and mp >= eff_max:
                        continue
                    if not eff_excl and mp > eff_max:
                        continue
                price_matched.append(p)
            filtered = price_matched

        sorted_rows = self._sort_products(snap, filtered, currency=currency, sort_by=sort_by)
        total = len(sorted_rows)
        total_pages = math.ceil(total / limit) if total else 0
        offset = (page - 1) * limit
        page_rows = sorted_rows[offset : offset + limit]

        sign_cache: dict[str, str | None] = {}
        items = [
            await self._build_card(snap, p, currency=currency, sign_cache=sign_cache)
            for p in page_rows
        ]
        return PublicProductListResponse(
            items=items,
            total=total,
            page=page,
            limit=limit,
            total_pages=total_pages,
            currency=currency,
            sort_by=sort_by,
            applied_filters=PublicAppliedFilters(
                category=category,
                brand=brand,
                style=style,
                room_type=room_type,
                currency=currency,
                budget_range=budget_range,
                min_price=eff_min,
                max_price=eff_max,
                max_price_exclusive=eff_excl,
            ),
            available_room_types=self._room_type_summaries(snap),
        )

    async def get_product_summary(self, slug: str) -> PublicProductSummaryResponse:
        snap = await self._load_snapshot()
        prod = next((p for p in snap.products if str(p.get("slug")) == slug), None)
        if not prod:
            raise _not_found("PRODUCT_NOT_FOUND", "Product was not found or is unavailable.")
        pid = str(prod["id"])
        cat = snap.active_cats[str(prod["category_id"])]
        brand_row = snap.active_brands.get(str(prod.get("brand_id") or ""))
        brand_ref = (
            PublicBrandRef(
                id=UUID(str(brand_row["id"])),
                slug=str(brand_row["slug"]),
                name=str(brand_row["name"]),
                country_code=brand_row.get("country_code"),
            )
            if brand_row
            else None
        )
        sign_cache: dict[str, str | None] = {}
        gallery: list[PublicMediaAsset] = []
        for img in snap.images_by_product.get(pid, ()):
            asset = await self._build_signed_image(img, sign_cache)
            if asset is not None:
                gallery.append(asset)

        variants = [
            PublicVariantSummary(
                id=UUID(str(v["id"])),
                variant_name=str(v.get("variant_name") or "Standard"),
                is_default=bool(v.get("is_default", False)),
                color_name=v.get("color_name"),
                color_hex=v.get("color_hex"),
                width_mm=_safe_int(v.get("width_mm")),
                depth_mm=_safe_int(v.get("depth_mm")),
                height_mm=_safe_int(v.get("height_mm")),
                weight_grams=_safe_int(v.get("weight_grams")),
            )
            for v in snap.variants_by_product.get(pid, ())
        ]

        specs_raw: list[tuple[int, str, PublicAttributeSummary]] = []
        for row in snap.prod_attrs_by_product.get(pid, ()):
            defn = snap.attr_defs.get(str(row.get("attribute_id") or ""))
            if not defn:
                continue
            disp = format_attribute_value(defn, row)
            if disp is None:
                continue
            specs_raw.append((
                int(defn.get("sort_order") or 0),
                str(defn.get("name") or ""),
                PublicAttributeSummary(
                    code=str(defn["code"]),
                    name=str(defn["name"]),
                    unit=defn.get("unit"),
                    display_value=disp,
                ),
            ))
        specs_raw.sort(key=lambda x: (x[0], x[1]))

        offer_records = snap.offers_by_product.get(pid, [])
        price_summaries = ProductPriceSummaryService.summarize(
            [r.price_eval for r in offer_records],
            now=snap.now,
        )

        offers: list[PublicRetailerOfferSummary] = []
        for rec in sorted(
            offer_records,
            key=lambda r: (
                str(r.public_offer.currency),
                0 if r.public_offer.current_price is not None else 1,
                r.public_offer.current_price if r.public_offer.current_price is not None else Decimal("999999999999"),
                str(r.public_offer.id),
            ),
        ):
            pub = rec.public_offer
            ret_row = snap.active_retailers.get(str(pub.retailer.id))
            if ret_row and ret_row.get("logo_path") and ret_row.get("logo_rights_status") in APPROVAL_RIGHTS_STATUSES:
                logo_url = await self._sign_url(ret_row.get("logo_path"), sign_cache)
                if logo_url:
                    pub = pub.model_copy(
                        update={
                            "retailer": pub.retailer.model_copy(
                                update={
                                    "logo_url": logo_url,
                                    "logo_alt_text": ret_row.get("logo_alt_text") or pub.retailer.name,
                                }
                            )
                        }
                    )
            offers.append(pub)

        styles = [
            PublicStyleRef(id=UUID(str(s["id"])), slug=str(s["slug"]), name=str(s["name"]))
            for s in snap.styles_by_product.get(pid, ())
        ]
        return PublicProductSummaryResponse(
            id=UUID(pid),
            slug=str(prod["slug"]),
            name=str(prod["name"]),
            short_description=prod.get("short_description"),
            description=prod.get("description"),
            category=PublicCategoryRef(
                id=UUID(str(cat["id"])),
                slug=str(cat["slug"]),
                name=str(cat["name"]),
            ),
            brand=brand_ref,
            gallery=gallery,
            variants=variants,
            specifications=[s[2] for s in specs_raw],
            price_summaries=price_summaries,
            offers=offers,
            styles=styles,
            room_types=list(snap.rooms_by_product.get(pid, ())),
            updated_at=_parse_dt(prod.get("updated_at")) or snap.now,
        )

    async def list_brands(self) -> PublicBrandListResponse:
        snap = await self._load_snapshot()
        counts: dict[str, int] = {}
        for p in snap.products:
            bid = p.get("brand_id")
            if bid and str(bid) in snap.active_brands:
                counts[str(bid)] = counts.get(str(bid), 0) + 1
        sign_cache: dict[str, str | None] = {}
        items: list[PublicBrandSummary] = []
        for bid, row in sorted(
            snap.active_brands.items(),
            key=lambda kv: (str(kv[1].get("name") or "").lower(), kv[0]),
        ):
            logo_url: str | None = None
            logo_expires: int | None = None
            if row.get("logo_path") and row.get("logo_rights_status") in APPROVAL_RIGHTS_STATUSES:
                logo_url = await self._sign_url(row.get("logo_path"), sign_cache)
                if logo_url:
                    logo_expires = self._ttl
            items.append(
                PublicBrandSummary(
                    id=UUID(bid),
                    slug=str(row["slug"]),
                    name=str(row["name"]),
                    description=row.get("description"),
                    country_code=row.get("country_code"),
                    logo_url=logo_url,
                    logo_alt_text=(row.get("logo_alt_text") or str(row["name"])) if logo_url else None,
                    logo_width=_safe_int(row.get("logo_width")) if logo_url else None,
                    logo_height=_safe_int(row.get("logo_height")) if logo_url else None,
                    logo_expires_in=logo_expires,
                    eligible_product_count=counts.get(bid, 0),
                )
            )
        return PublicBrandListResponse(items=items)

    async def list_styles(self) -> PublicStyleListResponse:
        snap = await self._load_snapshot()
        counts: dict[str, int] = {}
        for p in snap.products:
            for s in snap.styles_by_product.get(str(p["id"]), ()):
                sid = str(s["id"])
                counts[sid] = counts.get(sid, 0) + 1
        items = [
            PublicStyleSummary(
                id=UUID(sid),
                slug=str(row["slug"]),
                name=str(row["name"]),
                description=str(row.get("description") or ""),
                category=str(row.get("category") or ""),
                sort_order=max(int(row.get("sort_order") or 0), 0),
                eligible_product_count=counts.get(sid, 0),
            )
            for sid, row in sorted(
                snap.active_styles.items(),
                key=lambda kv: (int(kv[1].get("sort_order") or 0), str(kv[1].get("name") or ""), kv[0]),
            )
        ]
        return PublicStyleListResponse(items=items)

    async def get_collections(
        self,
        *,
        currency: SupportedCurrency = "INR",
    ) -> PublicCatalogueCollectionsResponse:
        snap = await self._load_snapshot()
        sign_cache: dict[str, str | None] = {}
        newest = self._sort_products(snap, snap.products, currency=currency, sort_by="newest")

        def _is_small_space(p: dict[str, Any]) -> bool:
            for v in snap.variants_by_product.get(str(p["id"]), ()):
                w = _safe_int(v.get("width_mm"))
                d = _safe_int(v.get("depth_mm"))
                if w is not None and d is not None and w <= _SMALL_SPACE_MAX_DIM_MM and d <= _SMALL_SPACE_MAX_DIM_MM:
                    return True
            return False

        def _is_budget_friendly(p: dict[str, Any]) -> bool:
            if currency != "INR":
                return False
            s = self._summarize_currency(snap, str(p["id"]), "INR")
            return bool(s and s.minimum_eligible_price is not None and s.minimum_eligible_price < _BUDGET_FRIENDLY_INR_MAX)

        def _has_style(p: dict[str, Any], style_slug: str) -> bool:
            return any(str(s.get("slug")) == style_slug for s in snap.styles_by_product.get(str(p["id"]), ()))

        specs: list[tuple[str, str, str, str, str, list[dict[str, Any]]]] = [
            (
                "recently-added",
                "Recently Added",
                "The newest published pieces added to the Ruumivo catalogue.",
                "Published products sorted by most recent publication date.",
                "/furniture?sort_by=newest#catalogue-grid",
                newest[:_COLLECTION_ITEM_LIMIT],
            ),
            (
                "living-room-essentials",
                "Living Room Essentials",
                "Published furniture associated with living room spaces.",
                "Products tagged with room_type = living_room.",
                "/furniture?room_type=living_room#catalogue-grid",
                [p for p in newest if "living_room" in snap.rooms_by_product.get(str(p["id"]), ())][:_COLLECTION_ITEM_LIMIT],
            ),
            (
                "small-space-furniture",
                "Small Space Furniture",
                "Compact pieces suited to apartments and tighter floor plans.",
                f"Active variants with verified width and depth at or below {_SMALL_SPACE_MAX_DIM_MM} mm.",
                "/furniture#catalogue-grid",
                [p for p in newest if _is_small_space(p)][:_COLLECTION_ITEM_LIMIT],
            ),
            (
                "minimalist-furniture",
                "Minimalist Furniture",
                "Clean-lined pieces tagged with the Minimalist interior style.",
                "Products associated with active interior style slug 'minimalist'.",
                "/furniture/style/minimalist",
                [p for p in newest if _has_style(p, "minimalist")][:_COLLECTION_ITEM_LIMIT],
            ),
            (
                "bedroom-essentials",
                "Bedroom Essentials",
                "Published furniture associated with bedroom layouts.",
                "Products tagged with room_type = bedroom.",
                "/furniture?room_type=bedroom#catalogue-grid",
                [p for p in newest if "bedroom" in snap.rooms_by_product.get(str(p["id"]), ())][:_COLLECTION_ITEM_LIMIT],
            ),
            (
                "budget-friendly-furniture",
                "Budget-Friendly Furniture",
                "INR-priced pieces with observed offers under ₹15,000.",
                "Active verified-domain INR offers with observed current_price < ₹15,000.",
                "/furniture?currency=INR&budget_range=5000-15000#catalogue-grid",
                [p for p in newest if _is_budget_friendly(p)][:_COLLECTION_ITEM_LIMIT],
            ),
        ]

        collections: list[PublicCollectionSummary] = []
        for slug, title, desc, criteria, href, rows in specs:
            if not rows:
                continue
            cards = [
                await self._build_card(snap, p, currency=currency, sign_cache=sign_cache)
                for p in rows
            ]
            collections.append(
                PublicCollectionSummary(
                    slug=slug,
                    title=title,
                    description=desc,
                    selection_criteria=criteria,
                    filter_href=href,
                    items=cards,
                )
            )

        return PublicCatalogueCollectionsResponse(
            currency=currency,
            items=collections,
            room_types=self._room_type_summaries(snap),
        )
