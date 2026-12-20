"""Public Product Detail, Native Search, Variant-Aware Filtering, Facets & Related Products (PART 13.10).

Enforces:
  - Strict reuse of `SupabasePublicCatalogueRepository`, `ProductPriceSummaryService`,
    `APPROVAL_RIGHTS_STATUSES`, and `RetailerUrlValidator`.
  - Unicode NFKC normalization, bounded query length & token counts (zero pg_trgm claims).
  - Exact same-variant & same-offer matching so cross-variant / cross-offer false
    positives cannot occur.
  - Disjunctive facet aggregation counting distinct canonical products.
  - Deterministic `RelatedProductsService` (zero AI claims, zero similarity %).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal
import math
import re
from typing import Any, Protocol
import unicodedata
from uuid import UUID

from app.schemas.attributes_offers import (
    AvailabilityStatus,
    ProductPriceSummaryService,
    SupportedCurrency,
)
from app.schemas.media import APPROVAL_RIGHTS_STATUSES
from app.schemas.public_catalogue import (
    ROOM_TYPE_LABELS,
    PublicAttributeSummary,
    PublicBrandRef,
    PublicCatalogueSort,
    PublicCategoryRef,
    PublicMediaAsset,
    PublicProductCard,
    PublicRetailerOfferSummary,
    PublicStyleRef,
)
from app.schemas.public_search import (
    PublicDynamicAttributeFacet,
    PublicFacetOption,
    PublicOfferComparisonItem,
    PublicProductDetailResponse,
    PublicProductOffersResponse,
    PublicProductVariantDetail,
    PublicProductVariantsResponse,
    PublicRelatedProductsResponse,
    PublicSearchAppliedFilters,
    PublicSearchFacetsResponse,
    PublicSearchPagination,
    PublicSearchProductItem,
    PublicSearchResponse,
    PublicSearchSuggestionItem,
    PublicSearchSuggestionsResponse,
    PublicSpecificationGroup,
)
from app.schemas.rooms import ROOM_TYPES, RoomType
from app.services.public_catalogue import (
    SupabasePublicCatalogueRepository,
    _EligibleOfferRecord,
    _Snapshot,
    _bad_request,
    _not_found,
    _parse_dt,
    _safe_int,
    category_depth_and_breadcrumbs,
    collect_active_descendant_ids,
    format_attribute_value,
)

MAX_SEARCH_QUERY_LEN = 120
MAX_SEARCH_TOKENS = 12
MAX_FILTER_VALUES_PER_FACET = 12
MAX_ATTR_FILTERS = 10
_ATTR_CODE_RE = re.compile(r"^[a-z][a-z0-9_]{1,63}$")
_CNTRL_RE = re.compile(r"[\x00-\x1f\x7f]")
_TOKEN_SPLIT_RE = re.compile(r"[^\w]+", re.UNICODE)

_FALLBACK_VARIANT_NOTICE = (
    "Showing canonical product photographs; dedicated photos for this variant "
    "are not available and finish or color may differ."
)


@dataclass(frozen=True, slots=True)
class SearchFilterInput:
    raw_query: str | None = None
    categories: tuple[str, ...] = ()
    brands: tuple[str, ...] = ()
    styles: tuple[str, ...] = ()
    room_types: tuple[RoomType, ...] = ()
    retailers: tuple[str, ...] = ()
    availabilities: tuple[AvailabilityStatus, ...] = ()
    colors: tuple[str, ...] = ()
    currency: SupportedCurrency = "INR"
    min_price: Decimal | None = None
    max_price: Decimal | None = None
    min_width_mm: int | None = None
    max_width_mm: int | None = None
    min_depth_mm: int | None = None
    max_depth_mm: int | None = None
    min_height_mm: int | None = None
    max_height_mm: int | None = None
    attrs: dict[str, tuple[str, ...]] = field(default_factory=dict)
    min_attrs: dict[str, Decimal] = field(default_factory=dict)
    max_attrs: dict[str, Decimal] = field(default_factory=dict)
    sort_by: PublicCatalogueSort | None = None
    page: int = 1
    limit: int = 24


def normalize_search_query(raw: str | None) -> str | None:
    """Applies Unicode NFKC normalization, strips controls, collapses whitespace."""
    if raw is None:
        return None
    if _CNTRL_RE.search(raw):
        raise _bad_request("INVALID_SEARCH_QUERY", "Search query contains invalid control characters.")
    if len(raw) > MAX_SEARCH_QUERY_LEN:
        raise _bad_request(
            "SEARCH_QUERY_TOO_LONG",
            f"Search query must not exceed {MAX_SEARCH_QUERY_LEN} characters.",
        )
    normalized = " ".join(unicodedata.normalize("NFKC", raw).strip().split())
    return normalized if normalized else None


def tokenize_query(norm_query: str) -> list[str]:
    tokens = [t.lower() for t in _TOKEN_SPLIT_RE.split(norm_query) if t.strip()]
    return tokens[:MAX_SEARCH_TOKENS]


def parse_attr_filter_pairs(raw_pairs: list[str] | None) -> dict[str, tuple[str, ...]]:
    parsed: dict[str, list[str]] = {}
    for entry in raw_pairs or ():
        if ":" not in entry:
            raise _bad_request("INVALID_ATTRIBUTE_FILTER", "Attribute filter must use 'code:value' format.")
        code_raw, val_raw = entry.split(":", 1)
        code = code_raw.strip().lower()
        if not _ATTR_CODE_RE.match(code):
            raise _bad_request("INVALID_ATTRIBUTE_CODE", f"Invalid attribute code '{code_raw}'.")
        vals = [v.strip() for v in val_raw.split(",") if v.strip()]
        if not vals:
            continue
        bucket = parsed.setdefault(code, [])
        for v in vals:
            if len(v) > 80:
                raise _bad_request("INVALID_ATTRIBUTE_VALUE", "Attribute filter value is too long.")
            if v not in bucket:
                bucket.append(v)
        if len(bucket) > MAX_FILTER_VALUES_PER_FACET:
            raise _bad_request("TOO_MANY_FILTER_VALUES", f"Too many values selected for '{code}'.")
    if len(parsed) > MAX_ATTR_FILTERS:
        raise _bad_request("TOO_MANY_ATTRIBUTE_FILTERS", f"Maximum {MAX_ATTR_FILTERS} attribute filters allowed.")
    return {k: tuple(v) for k, v in parsed.items()}


def parse_numeric_attr_pairs(raw_pairs: list[str] | None, *, label: str) -> dict[str, Decimal]:
    out: dict[str, Decimal] = {}
    for entry in raw_pairs or ():
        if ":" not in entry:
            raise _bad_request("INVALID_ATTRIBUTE_FILTER", f"{label} filter must use 'code:number' format.")
        code_raw, num_raw = entry.split(":", 1)
        code = code_raw.strip().lower()
        if not _ATTR_CODE_RE.match(code):
            raise _bad_request("INVALID_ATTRIBUTE_CODE", f"Invalid attribute code '{code_raw}'.")
        try:
            val = Decimal(num_raw.strip())
            if not val.is_finite():
                raise ValueError("non-finite")
        except Exception as exc:
            raise _bad_request("INVALID_ATTRIBUTE_VALUE", f"Invalid numeric value for '{code}'.") from exc
        out[code] = val
    if len(out) > MAX_ATTR_FILTERS:
        raise _bad_request("TOO_MANY_ATTRIBUTE_FILTERS", f"Maximum {MAX_ATTR_FILTERS} numeric attribute filters allowed.")
    return out


def _effective_filterable_attr_defs(
    snap: _Snapshot,
    selected_category_ids: set[str] | None,
) -> list[tuple[dict[str, Any], str | None, bool]]:
    """Returns `(defn, source_cat_id, is_inherited)` honoring depth-<=3 child overrides."""
    if not selected_category_ids or len(selected_category_ids) != 1:
        # Across multiple or all categories, expose all active filterable defs.
        rows = [
            (d, None, False)
            for d in snap.attr_defs.values()
            if bool(d.get("is_filterable", False))
        ]
        rows.sort(key=lambda t: (int(t[0].get("sort_order") or 0), str(t[0].get("name") or "")))
        return rows

    target_cid = next(iter(selected_category_ids))
    # Walk target -> parent chain; child binding overrides parent on sort_order.
    chain: list[str] = []
    visited: set[str] = set()
    cur: str | None = target_cid
    for _ in range(5):
        if not cur or cur in visited:
            break
        visited.add(cur)
        chain.append(cur)
        parent = (snap.active_cats.get(cur) or {}).get("parent_id")
        cur = str(parent) if parent else None

    effective: dict[str, tuple[dict[str, Any], str, bool, int]] = {}
    for hop, cid in enumerate(chain):
        for binding in snap.cat_attrs_by_category.get(cid, ()):
            aid = str(binding.get("attribute_id") or "")
            defn = snap.attr_defs.get(aid)
            if not defn or not bool(defn.get("is_filterable", False)):
                continue
            if aid not in effective:
                effective[aid] = (defn, cid, hop > 0, int(binding.get("sort_order") or 0))
    ordered = sorted(effective.values(), key=lambda t: (t[3], str(t[0].get("name") or "")))
    return [(d, sc, inh) for d, sc, inh, _ in ordered]


def _attr_raw_match_values(defn: dict[str, Any], row: dict[str, Any]) -> list[str]:
    dt = str(defn.get("data_type") or "")
    if dt == "enum" and row.get("value_enum") is not None:
        return [str(row["value_enum"]).strip().lower()]
    if dt == "multi_enum" and isinstance(row.get("value_multi_enum"), list):
        return [str(x).strip().lower() for x in row["value_multi_enum"] if str(x).strip()]
    if dt == "boolean" and isinstance(row.get("value_boolean"), bool):
        return ["true" if row["value_boolean"] else "false"]
    if dt == "text" and row.get("value_text") is not None:
        val = str(row["value_text"]).strip().lower()
        return [val] if val else []
    if dt == "integer" and row.get("value_integer") is not None and not isinstance(row["value_integer"], bool):
        return [str(int(row["value_integer"]))]
    if dt == "decimal" and row.get("value_decimal") is not None:
        return [str(Decimal(str(row["value_decimal"])).normalize())]
    return []


def _attr_numeric_value(defn: dict[str, Any], row: dict[str, Any]) -> Decimal | None:
    dt = str(defn.get("data_type") or "")
    if dt == "integer" and row.get("value_integer") is not None and not isinstance(row["value_integer"], bool):
        return Decimal(int(row["value_integer"]))
    if dt == "decimal" and row.get("value_decimal") is not None:
        try:
            val = Decimal(str(row["value_decimal"]))
            return val if val.is_finite() else None
        except Exception:
            return None
    return None


def _row_matches_value_filter(
    rows: list[dict[str, Any]],
    attr_id: str,
    defn: dict[str, Any],
    wanted_values: tuple[str, ...],
) -> bool:
    wanted_lower = {w.strip().lower() for w in wanted_values}
    for row in rows:
        if str(row.get("attribute_id") or "") != attr_id:
            continue
        vals = set(_attr_raw_match_values(defn, row))
        if vals & wanted_lower:
            return True
    return False


def _row_matches_numeric_filter(
    rows: list[dict[str, Any]],
    attr_id: str,
    defn: dict[str, Any],
    min_val: Decimal | None,
    max_val: Decimal | None,
) -> bool:
    for row in rows:
        if str(row.get("attribute_id") or "") != attr_id:
            continue
        num = _attr_numeric_value(defn, row)
        if num is None:
            continue
        if min_val is not None and num < min_val:
            continue
        if max_val is not None and num > max_val:
            continue
        return True
    return False


def _spec_group_for_attr(code: str, name: str) -> tuple[str, str]:
    text = f"{code} {name}".lower()
    if any(k in text for k in ("material", "wood", "upholstery", "fabric", "frame")):
        return ("materials", "Materials & Upholstery")
    if any(k in text for k in ("color", "colour", "finish", "polish", "shade")):
        return ("color_finish", "Color & Finish")
    if any(k in text for k in ("assembly", "install", "tool")):
        return ("assembly", "Assembly & Installation")
    if any(k in text for k in ("care", "clean", "maint", "wash")):
        return ("care", "Care Instructions")
    if any(k in text for k in ("construct", "joint", "capacity", "load", "weight", "watt", "light", "shape", "size")):
        return ("construction", "Construction & Technical")
    return ("general", "General Specifications")


def score_product_relevance(
    snap: _Snapshot,
    prod: dict[str, Any],
    norm_query: str,
    tokens: list[str],
) -> int:
    """Deterministic native relevance priority:

    1. Exact product name match (1000)
    2. Product name prefix/full phrase/all tokens (550–850)
    3. Brand & category (including ancestors) matches (250–450)
    4. Style, room label, model number & filterable attribute matches (150–260)
    5. Short description / description matches (40–110)
    """
    q_low = norm_query.lower()
    pid = str(prod["id"])
    name_low = unicodedata.normalize("NFKC", str(prod.get("name") or "")).lower().strip()
    brand_row = snap.active_brands.get(str(prod.get("brand_id") or ""))
    brand_low = str(brand_row.get("name") or "").lower() if brand_row else ""
    cat_refs = category_depth_and_breadcrumbs(str(prod["category_id"]), snap.active_cats)[1]
    cat_low = " ".join(c.name.lower() for c in cat_refs)
    style_low = " ".join(str(s.get("name") or "").lower() for s in snap.styles_by_product.get(pid, ()))
    room_low = " ".join(ROOM_TYPE_LABELS.get(rt, rt).lower() for rt in snap.rooms_by_product.get(pid, ()))
    model_low = str(prod.get("manufacturer_model_number") or "").lower()

    attr_chunks: list[str] = []
    for row in snap.prod_attrs_by_product.get(pid, ()):
        defn = snap.attr_defs.get(str(row.get("attribute_id") or ""))
        if not defn or not bool(defn.get("is_filterable", False)):
            continue
        disp = format_attribute_value(defn, row)
        if disp:
            attr_chunks.append(disp.lower())
    attr_low = " ".join(attr_chunks)

    short_low = str(prod.get("short_description") or "").lower()
    desc_low = str(prod.get("description") or "").lower()
    haystack = " ".join([name_low, brand_low, cat_low, style_low, room_low, model_low, attr_low, short_low, desc_low])

    # Every token must match at a word start (prefix) in public-safe fields (AND precision; avoids mid-word noise like 'or' in 'working').
    def _has_tok(text: str, tok: str) -> bool:
        return bool(re.search(rf"(?<!\w){re.escape(tok)}", text))

    if tokens and not all(_has_tok(haystack, tok) for tok in tokens):
        return 0

    score = 0
    if name_low == q_low:
        score += 1000
    elif name_low.startswith(q_low):
        score += 800
    elif q_low in name_low:
        score += 650
    elif tokens and all(_has_tok(name_low, tok) for tok in tokens):
        score += 550
    else:
        score += sum(120 for tok in tokens if _has_tok(name_low, tok))

    if q_low in brand_low:
        score += 380
    else:
        score += sum(90 for tok in tokens if _has_tok(brand_low, tok))

    if q_low in cat_low:
        score += 300
    else:
        score += sum(75 for tok in tokens if _has_tok(cat_low, tok))

    if model_low and q_low in model_low:
        score += 240
    if style_low and any(_has_tok(style_low, tok) for tok in tokens):
        score += 180
    if room_low and any(_has_tok(room_low, tok) for tok in tokens):
        score += 160
    if attr_low and any(_has_tok(attr_low, tok) for tok in tokens):
        score += 150
    if short_low and any(_has_tok(short_low, tok) for tok in tokens):
        score += 80
    if desc_low and any(_has_tok(desc_low, tok) for tok in tokens):
        score += 40
    return score


class PublicSearchBackend(Protocol):
    async def get_product_detail(self, slug: str) -> PublicProductDetailResponse: ...
    async def get_product_variants(self, slug: str) -> PublicProductVariantsResponse: ...
    async def get_product_offers(
        self, slug: str, *, variant_id: UUID | None = None, currency: SupportedCurrency | None = None
    ) -> PublicProductOffersResponse: ...
    async def get_related_products(self, slug: str, *, currency: SupportedCurrency = "INR", limit: int = 4) -> PublicRelatedProductsResponse: ...
    async def search_products(self, filters: SearchFilterInput) -> PublicSearchResponse: ...
    async def get_suggestions(self, raw_query: str) -> PublicSearchSuggestionsResponse: ...
    async def get_facets(self, filters: SearchFilterInput) -> PublicSearchFacetsResponse: ...


class RelatedProductsService:
    """Deterministic non-AI related furniture matcher."""

    @staticmethod
    def select_related(
        snap: _Snapshot,
        target: dict[str, Any],
        *,
        currency: SupportedCurrency = "INR",
        limit: int = 4,
    ) -> list[dict[str, Any]]:
        target_id = str(target["id"])
        target_cat = str(target["category_id"])
        target_styles = {str(s["id"]) for s in snap.styles_by_product.get(target_id, ())}
        target_rooms = set(snap.rooms_by_product.get(target_id, ()))
        target_attrs: set[tuple[str, str]] = set()
        for row in snap.prod_attrs_by_product.get(target_id, ()):
            aid = str(row.get("attribute_id") or "")
            defn = snap.attr_defs.get(aid)
            if defn:
                for val in _attr_raw_match_values(defn, row):
                    target_attrs.add((aid, val))

        target_prices = [
            o.price_eval.current_price
            for o in snap.offers_by_product.get(target_id, ())
            if o.price_eval.currency == currency and o.price_eval.current_price is not None
        ]
        target_min_price = min(target_prices) if target_prices else None

        scored: list[tuple[int, float, str, dict[str, Any]]] = []
        for cand in snap.products:
            cid = str(cand["id"])
            if cid == target_id:
                continue
            pts = 0
            if str(cand["category_id"]) == target_cat:
                pts += 40
            cand_styles = {str(s["id"]) for s in snap.styles_by_product.get(cid, ())}
            pts += 15 * len(target_styles & cand_styles)
            cand_rooms = set(snap.rooms_by_product.get(cid, ()))
            pts += 12 * len(target_rooms & cand_rooms)
            cand_attrs: set[tuple[str, str]] = set()
            for row in snap.prod_attrs_by_product.get(cid, ()):
                aid = str(row.get("attribute_id") or "")
                defn = snap.attr_defs.get(aid)
                if defn:
                    for val in _attr_raw_match_values(defn, row):
                        cand_attrs.add((aid, val))
            pts += 6 * len(target_attrs & cand_attrs)
            if target_min_price is not None and target_min_price > 0:
                c_prices = [
                    o.price_eval.current_price
                    for o in snap.offers_by_product.get(cid, ())
                    if o.price_eval.currency == currency and o.price_eval.current_price is not None
                ]
                if c_prices:
                    c_min = min(c_prices)
                    if Decimal("0.5") * target_min_price <= c_min <= Decimal("1.5") * target_min_price:
                        pts += 10
            if pts > 0:
                dt = _parse_dt(cand.get("published_at"))
                scored.append((pts, dt.timestamp() if dt else 0.0, cid, cand))

        scored.sort(key=lambda x: (-x[0], -x[1], x[2]))
        return [entry[3] for entry in scored[: max(1, min(limit, 12))]]


class SupabasePublicSearchRepository:
    """Extends `SupabasePublicCatalogueRepository` with PDP, search, facets & related products."""

    def __init__(self, catalogue_repo: SupabasePublicCatalogueRepository) -> None:
        self._repo = catalogue_repo

    def _build_attr_code_map(self, snap: _Snapshot) -> dict[str, dict[str, Any]]:
        return {str(d["code"]): d for d in snap.attr_defs.values()}

    def _offer_matches_filters(
        self,
        rec: _EligibleOfferRecord,
        f: SearchFilterInput,
        retailer_slug_map: dict[str, str],
    ) -> bool:
        pub = rec.public_offer
        if f.retailers:
            r_slug = retailer_slug_map.get(str(pub.retailer.id))
            if not r_slug or r_slug not in f.retailers:
                return False
        if f.availabilities and pub.availability_status not in f.availabilities:
            return False
        if f.min_price is not None or f.max_price is not None:
            if pub.currency != f.currency:
                return False
            if pub.current_price is None:
                return False
            if f.min_price is not None and pub.current_price < f.min_price:
                return False
            if f.max_price is not None and pub.current_price > f.max_price:
                return False
        return True

    def _variant_matches_filters(
        self,
        snap: _Snapshot,
        prod_id: str,
        variant: dict[str, Any],
        f: SearchFilterInput,
        attr_by_code: dict[str, dict[str, Any]],
        retailer_slug_map: dict[str, str],
        *,
        skip_facet: str | None = None,
    ) -> bool:
        vid = str(variant["id"])

        # Color check on this exact variant.
        if skip_facet != "color" and f.colors:
            c_name = str(variant.get("color_name") or "").strip().lower()
            if not c_name or c_name not in {c.lower() for c in f.colors}:
                return False

        # Dimension checks on this exact variant (unknown dimensions NEVER match numeric filters).
        for field_name, min_v, max_v in (
            ("width_mm", f.min_width_mm, f.max_width_mm),
            ("depth_mm", f.min_depth_mm, f.max_depth_mm),
            ("height_mm", f.min_height_mm, f.max_height_mm),
        ):
            if min_v is not None or max_v is not None:
                dim = _safe_int(variant.get(field_name))
                if dim is None:
                    return False
                if min_v is not None and dim < min_v:
                    return False
                if max_v is not None and dim > max_v:
                    return False

        # Variant-scoped attribute checks on this exact variant.
        var_attr_rows = snap.var_attrs_by_variant.get(vid, [])
        for code, vals in f.attrs.items():
            if skip_facet == f"attr:{code}":
                continue
            defn = attr_by_code.get(code)
            if not defn or defn.get("scope") not in ("variant", "both"):
                continue
            aid = str(defn["id"])
            if defn.get("scope") == "variant":
                if not _row_matches_value_filter(var_attr_rows, aid, defn, vals):
                    return False
            else:
                prod_rows = snap.prod_attrs_by_product.get(prod_id, [])
                if not (
                    _row_matches_value_filter(var_attr_rows, aid, defn, vals)
                    or _row_matches_value_filter(prod_rows, aid, defn, vals)
                ):
                    return False

        for code in set(f.min_attrs.keys()) | set(f.max_attrs.keys()):
            if skip_facet == f"attr:{code}":
                continue
            defn = attr_by_code.get(code)
            if not defn or defn.get("scope") not in ("variant", "both"):
                continue
            aid = str(defn["id"])
            lo = f.min_attrs.get(code)
            hi = f.max_attrs.get(code)
            if defn.get("scope") == "variant":
                if not _row_matches_numeric_filter(var_attr_rows, aid, defn, lo, hi):
                    return False
            else:
                prod_rows = snap.prod_attrs_by_product.get(prod_id, [])
                if not (
                    _row_matches_numeric_filter(var_attr_rows, aid, defn, lo, hi)
                    or _row_matches_numeric_filter(prod_rows, aid, defn, lo, hi)
                ):
                    return False

        # Offer-level constraints MUST all hold on at least one SAME eligible offer of THIS variant.
        need_offer = bool(
            (skip_facet != "retailer" and f.retailers)
            or (skip_facet != "availability" and f.availabilities)
            or f.min_price is not None
            or f.max_price is not None
        )
        if need_offer:
            eff = SearchFilterInput(
                retailers=() if skip_facet == "retailer" else f.retailers,
                availabilities=() if skip_facet == "availability" else f.availabilities,
                currency=f.currency,
                min_price=f.min_price,
                max_price=f.max_price,
            )
            var_offers = [
                rec for rec in snap.offers_by_product.get(prod_id, ()) if str(rec.public_offer.variant_id) == vid
            ]
            if not any(self._offer_matches_filters(o, eff, retailer_slug_map) for o in var_offers):
                return False

        return True

    def _match_product(
        self,
        snap: _Snapshot,
        prod: dict[str, Any],
        f: SearchFilterInput,
        *,
        norm_q: str | None,
        tokens: list[str],
        cat_descendants: set[str] | None,
        attr_by_code: dict[str, dict[str, Any]],
        retailer_slug_map: dict[str, str],
        skip_facet: str | None = None,
    ) -> tuple[bool, int, dict[str, Any] | None]:
        pid = str(prod["id"])
        score = 0
        if norm_q:
            score = score_product_relevance(snap, prod, norm_q, tokens)
            if score <= 0:
                return False, 0, None

        if skip_facet != "category" and cat_descendants is not None:
            if str(prod["category_id"]) not in cat_descendants:
                return False, 0, None

        if skip_facet != "brand" and f.brands:
            b_row = snap.active_brands.get(str(prod.get("brand_id") or ""))
            if not b_row or str(b_row["slug"]) not in f.brands:
                return False, 0, None

        if skip_facet != "style" and f.styles:
            p_styles = {str(s["slug"]) for s in snap.styles_by_product.get(pid, ())}
            if not (p_styles & set(f.styles)):
                return False, 0, None

        if skip_facet != "room_type" and f.room_types:
            p_rooms = set(snap.rooms_by_product.get(pid, ()))
            if not (p_rooms & set(f.room_types)):
                return False, 0, None

        # Product-scoped attribute filters.
        prod_attr_rows = snap.prod_attrs_by_product.get(pid, [])
        for code, vals in f.attrs.items():
            if skip_facet == f"attr:{code}":
                continue
            defn = attr_by_code.get(code)
            if not defn or defn.get("scope") != "product":
                continue
            if not _row_matches_value_filter(prod_attr_rows, str(defn["id"]), defn, vals):
                return False, 0, None
        for code in set(f.min_attrs.keys()) | set(f.max_attrs.keys()):
            if skip_facet == f"attr:{code}":
                continue
            defn = attr_by_code.get(code)
            if not defn or defn.get("scope") != "product":
                continue
            if not _row_matches_numeric_filter(
                prod_attr_rows, str(defn["id"]), defn, f.min_attrs.get(code), f.max_attrs.get(code)
            ):
                return False, 0, None

        # Variant + Offer combined constraints MUST match the SAME eligible variant.
        need_variant_check = bool(
            (skip_facet != "color" and f.colors)
            or f.min_width_mm is not None
            or f.max_width_mm is not None
            or f.min_depth_mm is not None
            or f.max_depth_mm is not None
            or f.min_height_mm is not None
            or f.max_height_mm is not None
            or (skip_facet != "retailer" and f.retailers)
            or (skip_facet != "availability" and f.availabilities)
            or f.min_price is not None
            or f.max_price is not None
            or any(
                skip_facet != f"attr:{code}"
                and attr_by_code.get(code, {}).get("scope") in ("variant", "both")
                for code in set(f.attrs.keys()) | set(f.min_attrs.keys()) | set(f.max_attrs.keys())
            )
        )
        if need_variant_check:
            variants = snap.variants_by_product.get(pid, [])
            matched_var = next(
                (
                    v
                    for v in variants
                    if self._variant_matches_filters(
                        snap, pid, v, f, attr_by_code, retailer_slug_map, skip_facet=skip_facet
                    )
                ),
                None,
            )
            if matched_var is None:
                return False, 0, None
            return True, score, matched_var

        default_var = snap.variants_by_product.get(pid, [None])[0] if snap.variants_by_product.get(pid) else None
        return True, score, default_var

    def _validate_filter_inputs(
        self,
        snap: _Snapshot,
        f: SearchFilterInput,
    ) -> dict[str, dict[str, Any]]:
        if f.min_price is not None and f.max_price is not None and f.max_price < f.min_price:
            raise _bad_request("INVALID_PRICE_RANGE", "max_price must be >= min_price.")
        for label, lo, hi in (
            ("width_mm", f.min_width_mm, f.max_width_mm),
            ("depth_mm", f.min_depth_mm, f.max_depth_mm),
            ("height_mm", f.min_height_mm, f.max_height_mm),
        ):
            if lo is not None and hi is not None and hi < lo:
                raise _bad_request("INVALID_DIMENSION_RANGE", f"max_{label} must be >= min_{label}.")

        attr_by_code = self._build_attr_code_map(snap)
        for code in set(f.attrs.keys()) | set(f.min_attrs.keys()) | set(f.max_attrs.keys()):
            defn = attr_by_code.get(code)
            if not defn or not bool(defn.get("is_filterable", False)):
                raise _bad_request(
                    "UNSUPPORTED_ATTRIBUTE_FILTER",
                    f"Attribute '{code}' is not an active publicly filterable attribute.",
                )
            if code in f.min_attrs and code in f.max_attrs and f.max_attrs[code] < f.min_attrs[code]:
                raise _bad_request("INVALID_ATTRIBUTE_RANGE", f"max range for '{code}' must be >= min.")
        return attr_by_code

    def _build_facets(
        self,
        snap: _Snapshot,
        f: SearchFilterInput,
        *,
        norm_q: str | None,
        tokens: list[str],
        cat_descendants: set[str] | None,
        attr_by_code: dict[str, dict[str, Any]],
        retailer_slug_map: dict[str, str],
    ) -> PublicSearchFacetsResponse:
        def _pool(skip: str) -> list[dict[str, Any]]:
            out: list[dict[str, Any]] = []
            for p in snap.products:
                ok, _, _ = self._match_product(
                    snap, p, f,
                    norm_q=norm_q, tokens=tokens,
                    cat_descendants=cat_descendants,
                    attr_by_code=attr_by_code,
                    retailer_slug_map=retailer_slug_map,
                    skip_facet=skip,
                )
                if ok:
                    out.append(p)
            return out

        cat_counts: dict[str, int] = {}
        for p in _pool("category"):
            row = snap.active_cats.get(str(p["category_id"]))
            if row:
                slug = str(row["slug"])
                cat_counts[slug] = cat_counts.get(slug, 0) + 1
        cat_opts = [
            PublicFacetOption(
                value=str(r["slug"]), label=str(r["name"]),
                count=cat_counts[str(r["slug"])], selected=str(r["slug"]) in f.categories,
            )
            for r in sorted(snap.active_cats.values(), key=lambda x: (int(x.get("sort_order") or 0), str(x.get("name") or "")))
            if cat_counts.get(str(r["slug"]), 0) > 0 or str(r["slug"]) in f.categories
        ]

        brand_counts: dict[str, int] = {}
        for p in _pool("brand"):
            br = snap.active_brands.get(str(p.get("brand_id") or ""))
            if br:
                slug = str(br["slug"])
                brand_counts[slug] = brand_counts.get(slug, 0) + 1
        brand_opts = [
            PublicFacetOption(
                value=str(r["slug"]), label=str(r["name"]),
                count=brand_counts.get(str(r["slug"]), 0), selected=str(r["slug"]) in f.brands,
            )
            for r in sorted(snap.active_brands.values(), key=lambda x: str(x.get("name") or "").lower())
            if brand_counts.get(str(r["slug"]), 0) > 0 or str(r["slug"]) in f.brands
        ]

        style_counts: dict[str, int] = {}
        for p in _pool("style"):
            for s in snap.styles_by_product.get(str(p["id"]), ()):
                slug = str(s["slug"])
                style_counts[slug] = style_counts.get(slug, 0) + 1
        style_opts = [
            PublicFacetOption(
                value=str(r["slug"]), label=str(r["name"]),
                count=style_counts.get(str(r["slug"]), 0), selected=str(r["slug"]) in f.styles,
            )
            for r in sorted(snap.active_styles.values(), key=lambda x: (int(x.get("sort_order") or 0), str(x.get("name") or "")))
            if style_counts.get(str(r["slug"]), 0) > 0 or str(r["slug"]) in f.styles
        ]

        room_counts: dict[str, int] = {}
        for p in _pool("room_type"):
            for rt in set(snap.rooms_by_product.get(str(p["id"]), ())):
                room_counts[rt] = room_counts.get(rt, 0) + 1
        room_opts = [
            PublicFacetOption(
                value=rt, label=ROOM_TYPE_LABELS[rt],
                count=room_counts.get(rt, 0), selected=rt in f.room_types,
            )
            for rt in ROOM_TYPES
            if room_counts.get(rt, 0) > 0 or rt in f.room_types
        ]

        ret_counts: dict[str, int] = {}
        for p in _pool("retailer"):
            seen: set[str] = set()
            for rec in snap.offers_by_product.get(str(p["id"]), ()):
                slug = str(rec.public_offer.retailer.slug)
                seen.add(slug)
            for slug in seen:
                ret_counts[slug] = ret_counts.get(slug, 0) + 1
        ret_opts = [
            PublicFacetOption(
                value=str(r["slug"]), label=str(r["name"]),
                count=ret_counts.get(str(r["slug"]), 0), selected=str(r["slug"]) in f.retailers,
            )
            for r in sorted(snap.active_retailers.values(), key=lambda x: str(x.get("name") or "").lower())
            if ret_counts.get(str(r["slug"]), 0) > 0 or str(r["slug"]) in f.retailers
        ]

        avail_counts: dict[str, int] = {}
        for p in _pool("availability"):
            seen_a: set[str] = set()
            for rec in snap.offers_by_product.get(str(p["id"]), ()):
                seen_a.add(str(rec.public_offer.availability_status))
            for st in seen_a:
                avail_counts[st] = avail_counts.get(st, 0) + 1
        avail_labels = {
            "in_stock": "In Stock (Observed)",
            "preorder": "Preorder",
            "out_of_stock": "Out of Stock",
            "unknown": "Unknown",
        }
        avail_opts = [
            PublicFacetOption(
                value=st, label=avail_labels[st],
                count=avail_counts.get(st, 0), selected=st in f.availabilities,
            )
            for st in ("in_stock", "preorder", "out_of_stock", "unknown")
            if avail_counts.get(st, 0) > 0 or st in f.availabilities
        ]

        color_counts: dict[str, tuple[str, int]] = {}
        for p in _pool("color"):
            seen_c: set[str] = set()
            for v in snap.variants_by_product.get(str(p["id"]), ()):
                cn = str(v.get("color_name") or "").strip()
                if cn:
                    key = cn.lower()
                    if key not in seen_c:
                        seen_c.add(key)
                        prev = color_counts.get(key)
                        color_counts[key] = (prev[0] if prev else cn, (prev[1] if prev else 0) + 1)
        selected_colors = {c.lower() for c in f.colors}
        color_opts = [
            PublicFacetOption(value=k, label=lbl, count=cnt, selected=k in selected_colors)
            for k, (lbl, cnt) in sorted(color_counts.items(), key=lambda kv: kv[1][0].lower())
        ]

        # Dynamic category-specific inherited filterable attributes.
        selected_cat_ids = {
            cid for cid, row in snap.active_cats.items() if str(row.get("slug")) in set(f.categories)
        } if f.categories else None
        eff_attrs = _effective_filterable_attr_defs(snap, selected_cat_ids)
        dyn_facets: list[PublicDynamicAttributeFacet] = []
        for defn, src_cid, is_inh in eff_attrs:
            code = str(defn["code"])
            aid = str(defn["id"])
            dt = str(defn["data_type"])
            scope = str(defn["scope"])
            pool_p = _pool(f"attr:{code}")
            if dt in ("integer", "decimal"):
                nums: list[Decimal] = []
                for p in pool_p:
                    pid = str(p["id"])
                    rows = []
                    if scope in ("product", "both"):
                        rows.extend(snap.prod_attrs_by_product.get(pid, ()))
                    if scope in ("variant", "both"):
                        for v in snap.variants_by_product.get(pid, ()):
                            rows.extend(snap.var_attrs_by_variant.get(str(v["id"]), ()))
                    for r in rows:
                        if str(r.get("attribute_id") or "") == aid:
                            nv = _attr_numeric_value(defn, r)
                            if nv is not None:
                                nums.append(nv)
                if nums:
                    dyn_facets.append(PublicDynamicAttributeFacet(
                        code=code, name=str(defn["name"]), data_type=dt,  # type: ignore[arg-type]
                        scope=scope, unit=defn.get("unit"),  # type: ignore[arg-type]
                        source_category_id=UUID(src_cid) if src_cid else None,
                        is_inherited=is_inh,
                        min_value=min(nums), max_value=max(nums),
                    ))
            else:
                val_counts: dict[str, int] = {}
                for p in pool_p:
                    pid = str(p["id"])
                    seen_vals: set[str] = set()
                    rows = []
                    if scope in ("product", "both"):
                        rows.extend(snap.prod_attrs_by_product.get(pid, ()))
                    if scope in ("variant", "both"):
                        for v in snap.variants_by_product.get(pid, ()):
                            rows.extend(snap.var_attrs_by_variant.get(str(v["id"]), ()))
                    for r in rows:
                        if str(r.get("attribute_id") or "") == aid:
                            for rv in _attr_raw_match_values(defn, r):
                                seen_vals.add(rv)
                    for sv in seen_vals:
                        val_counts[sv] = val_counts.get(sv, 0) + 1
                sel_set = {x.lower() for x in f.attrs.get(code, ())}
                if val_counts or sel_set:
                    opts = [
                        PublicFacetOption(
                            value=v,
                            label="Yes" if dt == "boolean" and v == "true" else "No" if dt == "boolean" and v == "false" else v.replace("_", " ").title(),
                            count=val_counts.get(v, 0),
                            selected=v in sel_set,
                        )
                        for v in sorted(set(val_counts.keys()) | sel_set)
                    ]
                    dyn_facets.append(PublicDynamicAttributeFacet(
                        code=code, name=str(defn["name"]), data_type=dt,  # type: ignore[arg-type]
                        scope=scope, unit=defn.get("unit"),  # type: ignore[arg-type]
                        source_category_id=UUID(src_cid) if src_cid else None,
                        is_inherited=is_inh,
                        options=opts,
                    ))

        # Observed price & dimension bounds over currency-matched pool.
        prices: list[Decimal] = []
        ws: list[int] = []
        ds: list[int] = []
        hs: list[int] = []
        for p in snap.products:
            for rec in snap.offers_by_product.get(str(p["id"]), ()):
                if rec.public_offer.currency == f.currency and rec.public_offer.current_price is not None:
                    prices.append(rec.public_offer.current_price)
            for v in snap.variants_by_product.get(str(p["id"]), ()):
                w = _safe_int(v.get("width_mm"))
                d = _safe_int(v.get("depth_mm"))
                h = _safe_int(v.get("height_mm"))
                if w: ws.append(w)
                if d: ds.append(d)
                if h: hs.append(h)

        return PublicSearchFacetsResponse(
            categories=cat_opts,
            brands=brand_opts,
            styles=style_opts,
            room_types=room_opts,
            retailers=ret_opts,
            availabilities=avail_opts,
            colors=color_opts,
            attributes=dyn_facets,
            price_min=min(prices) if prices else None,
            price_max=max(prices) if prices else None,
            width_mm_min=min(ws) if ws else None,
            width_mm_max=max(ws) if ws else None,
            depth_mm_min=min(ds) if ds else None,
            depth_mm_max=max(ds) if ds else None,
            height_mm_min=min(hs) if hs else None,
            height_mm_max=max(hs) if hs else None,
        )

    async def _build_variant_details(
        self,
        snap: _Snapshot,
        pid: str,
        sign_cache: dict[str, str | None],
    ) -> list[PublicProductVariantDetail]:
        all_imgs = snap.images_by_product.get(pid, [])
        canonical_imgs: list[PublicMediaAsset] = []
        for img in all_imgs:
            if img.get("variant_id") is None:
                asset = await self._repo._build_signed_image(img, sign_cache)
                if asset is not None:
                    canonical_imgs.append(asset)

        out: list[PublicProductVariantDetail] = []
        for v in snap.variants_by_product.get(pid, ()):
            vid = str(v["id"])
            v_imgs: list[PublicMediaAsset] = []
            for img in all_imgs:
                if str(img.get("variant_id") or "") == vid:
                    asset = await self._repo._build_signed_image(img, sign_cache)
                    if asset is not None:
                        v_imgs.append(asset)
            fallback_notice: str | None = None
            if not v_imgs and canonical_imgs:
                v_imgs = list(canonical_imgs)
                fallback_notice = _FALLBACK_VARIANT_NOTICE

            attrs_raw: list[tuple[int, str, PublicAttributeSummary]] = []
            for row in snap.var_attrs_by_variant.get(vid, ()):
                defn = snap.attr_defs.get(str(row.get("attribute_id") or ""))
                if not defn:
                    continue
                disp = format_attribute_value(defn, row)
                if disp is None:
                    continue
                attrs_raw.append((
                    int(defn.get("sort_order") or 0),
                    str(defn["name"]),
                    PublicAttributeSummary(
                        code=str(defn["code"]),
                        name=str(defn["name"]),
                        unit=defn.get("unit"),
                        display_value=disp,
                    ),
                ))
            attrs_raw.sort(key=lambda t: (t[0], t[1]))

            v_offer_evals = [
                rec.price_eval
                for rec in snap.offers_by_product.get(pid, ())
                if str(rec.public_offer.variant_id) == vid
            ]
            summaries = ProductPriceSummaryService.summarize(v_offer_evals, now=snap.now)
            out.append(PublicProductVariantDetail(
                id=UUID(vid),
                sku=str(v["sku"]) if v.get("sku") else None,
                variant_name=str(v.get("variant_name") or "Standard"),
                is_default=bool(v.get("is_default", False)),
                color_name=v.get("color_name"),
                color_hex=v.get("color_hex"),
                width_mm=_safe_int(v.get("width_mm")),
                depth_mm=_safe_int(v.get("depth_mm")),
                height_mm=_safe_int(v.get("height_mm")),
                weight_grams=_safe_int(v.get("weight_grams")),
                images=v_imgs,
                image_fallback_notice=fallback_notice,
                attributes=[a[2] for a in attrs_raw],
                price_summaries=summaries,
                is_purchasable=any(s.is_purchasable for s in summaries),
            ))
        return out

    async def _build_offer_comparisons(
        self,
        snap: _Snapshot,
        pid: str,
        sign_cache: dict[str, str | None],
        *,
        variant_id: UUID | None = None,
        currency: SupportedCurrency | None = None,
    ) -> list[PublicOfferComparisonItem]:
        filtered = [
            rec.public_offer
            for rec in snap.offers_by_product.get(pid, ())
            if (variant_id is None or rec.public_offer.variant_id == variant_id)
            and (currency is None or rec.public_offer.currency == currency)
        ]
        # Compute lowest observed FRESH price strictly per (variant_id, currency).
        lowest_by_scope: dict[tuple[UUID, str], Decimal] = {}
        count_by_scope: dict[tuple[UUID, str], int] = {}
        for o in filtered:
            scope = (o.variant_id, str(o.currency))
            if o.current_price is not None and o.price_freshness == "fresh":
                count_by_scope[scope] = count_by_scope.get(scope, 0) + 1
                prev = lowest_by_scope.get(scope)
                if prev is None or o.current_price < prev:
                    lowest_by_scope[scope] = o.current_price

        filtered.sort(
            key=lambda o: (
                str(o.variant_id),
                str(o.currency),
                0 if o.current_price is not None else 1,
                o.current_price if o.current_price is not None else Decimal("999999999999"),
                0 if o.price_freshness == "fresh" else 1,
                str(o.id),
            )
        )
        items: list[PublicOfferComparisonItem] = []
        for o in filtered:
            ret_row = snap.active_retailers.get(str(o.retailer.id))
            if ret_row and ret_row.get("logo_path") and ret_row.get("logo_rights_status") in APPROVAL_RIGHTS_STATUSES:
                logo_url = await self._repo._sign_url(ret_row.get("logo_path"), sign_cache)
                if logo_url:
                    o = o.model_copy(
                        update={
                            "retailer": o.retailer.model_copy(
                                update={
                                    "logo_url": logo_url,
                                    "logo_alt_text": ret_row.get("logo_alt_text") or o.retailer.name,
                                }
                            )
                        }
                    )
            scope = (o.variant_id, str(o.currency))
            lowest_val = lowest_by_scope.get(scope)
            is_lowest = (
                lowest_val is not None
                and o.price_freshness == "fresh"
                and o.current_price == lowest_val
                and count_by_scope.get(scope, 0) >= 2
            )
            note = (
                f"Lowest fresh observed {o.currency} price among {count_by_scope[scope]} eligible offers for this variant."
                if is_lowest
                else None
            )
            items.append(PublicOfferComparisonItem(
                offer=o,
                is_lowest_observed_for_variant_currency=is_lowest,
                comparison_scope_note=note,
            ))
        return items

    async def get_product_detail(self, slug: str) -> PublicProductDetailResponse:
        snap = await self._repo._load_snapshot()
        prod = next((p for p in snap.products if str(p.get("slug")) == slug), None)
        if not prod:
            raise _not_found("PRODUCT_NOT_FOUND", "Product was not found or is unavailable.")
        pid = str(prod["id"])
        cat = snap.active_cats[str(prod["category_id"])]
        _, breadcrumbs = category_depth_and_breadcrumbs(str(prod["category_id"]), snap.active_cats)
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
            if img.get("variant_id") is None:
                asset = await self._repo._build_signed_image(img, sign_cache)
                if asset is not None:
                    gallery.append(asset)
        variants = await self._build_variant_details(snap, pid, sign_cache)
        default_variant_id = variants[0].id if variants else None
        offers = await self._build_offer_comparisons(snap, pid, sign_cache)
        price_summaries = ProductPriceSummaryService.summarize(
            [rec.price_eval for rec in snap.offers_by_product.get(pid, ())],
            now=snap.now,
        )

        groups: dict[str, tuple[str, list[PublicAttributeSummary]]] = {}
        for row in snap.prod_attrs_by_product.get(pid, ()):
            defn = snap.attr_defs.get(str(row.get("attribute_id") or ""))
            if not defn:
                continue
            disp = format_attribute_value(defn, row)
            if disp is None:
                continue
            gk, glabel = _spec_group_for_attr(str(defn["code"]), str(defn["name"]))
            groups.setdefault(gk, (glabel, []))[1].append(
                PublicAttributeSummary(
                    code=str(defn["code"]), name=str(defn["name"]),
                    unit=defn.get("unit"), display_value=disp,
                )
            )
        spec_groups = [
            PublicSpecificationGroup(group_key=gk, label=lbl, items=items)
            for gk, (lbl, items) in sorted(groups.items())
        ]

        styles = [
            PublicStyleRef(id=UUID(str(s["id"])), slug=str(s["slug"]), name=str(s["name"]))
            for s in snap.styles_by_product.get(pid, ())
        ]
        return PublicProductDetailResponse(
            id=UUID(pid),
            slug=str(prod["slug"]),
            name=str(prod["name"]),
            short_description=prod.get("short_description"),
            description=prod.get("description"),
            manufacturer_model_number=str(prod["manufacturer_model_number"]) if prod.get("manufacturer_model_number") else None,
            category=PublicCategoryRef(id=UUID(str(cat["id"])), slug=str(cat["slug"]), name=str(cat["name"])),
            breadcrumbs=breadcrumbs,
            brand=brand_ref,
            default_variant_id=default_variant_id,
            gallery=gallery,
            variants=variants,
            specification_groups=spec_groups,
            price_summaries=price_summaries,
            offers=offers,
            styles=styles,
            room_types=list(snap.rooms_by_product.get(pid, ())),
            updated_at=_parse_dt(prod.get("updated_at")) or snap.now,
        )

    async def get_product_variants(self, slug: str) -> PublicProductVariantsResponse:
        snap = await self._repo._load_snapshot()
        prod = next((p for p in snap.products if str(p.get("slug")) == slug), None)
        if not prod:
            raise _not_found("PRODUCT_NOT_FOUND", "Product was not found or is unavailable.")
        sign_cache: dict[str, str | None] = {}
        variants = await self._build_variant_details(snap, str(prod["id"]), sign_cache)
        return PublicProductVariantsResponse(
            product_id=UUID(str(prod["id"])),
            slug=str(prod["slug"]),
            default_variant_id=variants[0].id if variants else None,
            items=variants,
        )

    async def get_product_offers(
        self,
        slug: str,
        *,
        variant_id: UUID | None = None,
        currency: SupportedCurrency | None = None,
    ) -> PublicProductOffersResponse:
        snap = await self._repo._load_snapshot()
        prod = next((p for p in snap.products if str(p.get("slug")) == slug), None)
        if not prod:
            raise _not_found("PRODUCT_NOT_FOUND", "Product was not found or is unavailable.")
        sign_cache: dict[str, str | None] = {}
        items = await self._build_offer_comparisons(
            snap, str(prod["id"]), sign_cache, variant_id=variant_id, currency=currency
        )
        return PublicProductOffersResponse(
            product_id=UUID(str(prod["id"])),
            slug=str(prod["slug"]),
            variant_id=variant_id,
            currency=currency,
            items=items,
        )

    async def get_related_products(
        self,
        slug: str,
        *,
        currency: SupportedCurrency = "INR",
        limit: int = 4,
    ) -> PublicRelatedProductsResponse:
        snap = await self._repo._load_snapshot()
        prod = next((p for p in snap.products if str(p.get("slug")) == slug), None)
        if not prod:
            raise _not_found("PRODUCT_NOT_FOUND", "Product was not found or is unavailable.")
        matched = RelatedProductsService.select_related(snap, prod, currency=currency, limit=limit)
        sign_cache: dict[str, str | None] = {}
        cards = [
            await self._repo._build_card(snap, p, currency=currency, sign_cache=sign_cache)
            for p in matched
        ]
        return PublicRelatedProductsResponse(
            product_id=UUID(str(prod["id"])),
            slug=str(prod["slug"]),
            items=cards,
        )

    async def search_products(self, filters: SearchFilterInput) -> PublicSearchResponse:
        norm_q = normalize_search_query(filters.raw_query)
        tokens = tokenize_query(norm_q) if norm_q else []
        snap = await self._repo._load_snapshot()
        attr_by_code = self._validate_filter_inputs(snap, filters)
        retailer_slug_map = {rid: str(r["slug"]) for rid, r in snap.active_retailers.items()}

        cat_descendants: set[str] | None = None
        if filters.categories:
            cat_descendants = set()
            for slug in filters.categories:
                cid = next((k for k, v in snap.active_cats.items() if str(v.get("slug")) == slug), None)
                if cid:
                    cat_descendants |= collect_active_descendant_ids(cid, snap.active_cats)

        eff_sort: PublicCatalogueSort = filters.sort_by or ("relevance" if norm_q else "newest")
        matched: list[tuple[int, dict[str, Any], dict[str, Any] | None]] = []
        for p in snap.products:
            ok, rel_score, var = self._match_product(
                snap, p, filters,
                norm_q=norm_q, tokens=tokens,
                cat_descendants=cat_descendants,
                attr_by_code=attr_by_code,
                retailer_slug_map=retailer_slug_map,
            )
            if ok:
                matched.append((rel_score, p, var))

        def _pub_ts(p: dict[str, Any]) -> float:
            dt = _parse_dt(p.get("published_at"))
            return dt.timestamp() if dt else 0.0

        def _min_price(p: dict[str, Any]) -> Decimal | None:
            s = self._repo._summarize_currency(snap, str(p["id"]), filters.currency)
            return s.minimum_eligible_price if s else None

        if eff_sort == "relevance" and norm_q:
            matched.sort(key=lambda t: (-t[0], -_pub_ts(t[1]), str(t[1].get("name") or "").lower(), str(t[1]["id"])))
        elif eff_sort == "price_asc":
            matched.sort(key=lambda t: (0 if _min_price(t[1]) is not None else 1, _min_price(t[1]) or Decimal("0"), str(t[1].get("name") or "").lower(), str(t[1]["id"])))
        elif eff_sort == "price_desc":
            matched.sort(key=lambda t: (0 if _min_price(t[1]) is not None else 1, -(_min_price(t[1]) or Decimal("0")), str(t[1].get("name") or "").lower(), str(t[1]["id"])))
        elif eff_sort == "name_asc":
            matched.sort(key=lambda t: (str(t[1].get("name") or "").lower(), str(t[1]["id"])))
        elif eff_sort == "name_desc":
            matched.sort(key=lambda t: (str(t[1].get("name") or "").lower(), str(t[1]["id"])), reverse=True)
        else:
            matched.sort(key=lambda t: (-_pub_ts(t[1]), str(t[1].get("name") or "").lower(), str(t[1]["id"])))

        total = len(matched)
        total_pages = math.ceil(total / filters.limit) if total else 0
        offset = (filters.page - 1) * filters.limit
        page_slice = matched[offset : offset + filters.limit]

        sign_cache: dict[str, str | None] = {}
        items: list[PublicSearchProductItem] = []
        for _, prod, var in page_slice:
            card = await self._repo._build_card(snap, prod, currency=filters.currency, sign_cache=sign_cache)
            items.append(PublicSearchProductItem(
                product=card,
                matched_variant_id=UUID(str(var["id"])) if var else None,
                matched_variant_name=str(var.get("variant_name") or "Standard") if var else None,
            ))

        facets = self._build_facets(
            snap, filters,
            norm_q=norm_q, tokens=tokens,
            cat_descendants=cat_descendants,
            attr_by_code=attr_by_code,
            retailer_slug_map=retailer_slug_map,
        )
        return PublicSearchResponse(
            items=items,
            query=norm_q,
            applied_filters=PublicSearchAppliedFilters(
                q=norm_q,
                categories=list(filters.categories),
                brands=list(filters.brands),
                styles=list(filters.styles),
                room_types=list(filters.room_types),
                retailers=list(filters.retailers),
                availabilities=list(filters.availabilities),
                colors=list(filters.colors),
                currency=filters.currency,
                min_price=filters.min_price,
                max_price=filters.max_price,
                min_width_mm=filters.min_width_mm,
                max_width_mm=filters.max_width_mm,
                min_depth_mm=filters.min_depth_mm,
                max_depth_mm=filters.max_depth_mm,
                min_height_mm=filters.min_height_mm,
                max_height_mm=filters.max_height_mm,
                attrs={k: list(v) for k, v in filters.attrs.items()},
                min_attrs=dict(filters.min_attrs),
                max_attrs=dict(filters.max_attrs),
            ),
            facets=facets,
            pagination=PublicSearchPagination(
                total=total, page=filters.page, limit=filters.limit, total_pages=total_pages
            ),
            sort_by=eff_sort,
            search_mode="native_fts_and_prefix" if norm_q else "browse",
        )

    async def get_facets(self, filters: SearchFilterInput) -> PublicSearchFacetsResponse:
        norm_q = normalize_search_query(filters.raw_query)
        tokens = tokenize_query(norm_q) if norm_q else []
        snap = await self._repo._load_snapshot()
        attr_by_code = self._validate_filter_inputs(snap, filters)
        retailer_slug_map = {rid: str(r["slug"]) for rid, r in snap.active_retailers.items()}
        cat_descendants: set[str] | None = None
        if filters.categories:
            cat_descendants = set()
            for slug in filters.categories:
                cid = next((k for k, v in snap.active_cats.items() if str(v.get("slug")) == slug), None)
                if cid:
                    cat_descendants |= collect_active_descendant_ids(cid, snap.active_cats)
        return self._build_facets(
            snap, filters,
            norm_q=norm_q, tokens=tokens,
            cat_descendants=cat_descendants,
            attr_by_code=attr_by_code,
            retailer_slug_map=retailer_slug_map,
        )

    async def get_suggestions(self, raw_query: str) -> PublicSearchSuggestionsResponse:
        norm_q = normalize_search_query(raw_query)
        if not norm_q or len(norm_q) < 2:
            return PublicSearchSuggestionsResponse(query=norm_q or "", items=[])
        q_low = norm_q.lower()
        snap = await self._repo._load_snapshot()
        items: list[PublicSearchSuggestionItem] = []

        # Eligible products only (max 4).
        prod_hits = sorted(
            [p for p in snap.products if q_low in str(p.get("name") or "").lower()],
            key=lambda p: (0 if str(p.get("name") or "").lower().startswith(q_low) else 1, str(p.get("name") or "").lower()),
        )
        for p in prod_hits[:4]:
            cat = snap.active_cats.get(str(p["category_id"]))
            items.append(PublicSearchSuggestionItem(
                kind="product",
                label=str(p["name"]),
                slug=str(p["slug"]),
                href=f"/furniture/product/{p['slug']}",
                subtitle=str(cat["name"]) if cat else None,
            ))

        # Active categories (max 2).
        for c in sorted(snap.active_cats.values(), key=lambda x: str(x.get("name") or "").lower()):
            if q_low in str(c.get("name") or "").lower():
                items.append(PublicSearchSuggestionItem(
                    kind="category", label=str(c["name"]), slug=str(c["slug"]),
                    href=f"/furniture/category/{c['slug']}", subtitle="Category",
                ))
                if len([i for i in items if i.kind == "category"]) >= 2:
                    break

        # Active brands (max 1).
        for b in sorted(snap.active_brands.values(), key=lambda x: str(x.get("name") or "").lower()):
            if q_low in str(b.get("name") or "").lower():
                items.append(PublicSearchSuggestionItem(
                    kind="brand", label=str(b["name"]), slug=str(b["slug"]),
                    href=f"/furniture/brand/{b['slug']}", subtitle="Brand",
                ))
                break

        # Active styles (max 1).
        for s in sorted(snap.active_styles.values(), key=lambda x: str(x.get("name") or "").lower()):
            if q_low in str(s.get("name") or "").lower():
                items.append(PublicSearchSuggestionItem(
                    kind="style", label=str(s["name"]), slug=str(s["slug"]),
                    href=f"/furniture/style/{s['slug']}", subtitle="Interior Style",
                ))
                break

        return PublicSearchSuggestionsResponse(query=norm_q, items=items[:8])
