"""Reusable `CatalogueImportValidationService` with dry-run snapshots (PART 13.11).

Validates every row strictly without mutating any catalogue records:
  - Column mappings (auto + manual; rejects duplicate or arbitrary DB targets).
  - Duplicate identifiers within file AND across DB.
  - Cross-worksheet references (variants -> products, attributes -> products/variants, offers -> variants).
  - Effective category visibility, brand/retailer active status, verified destination domains.
  - Dynamic attribute data types, options, Decimal monetary precision, currency allowlist,
    availability states, ISO timestamps, and draft-only publication policy.
  - Binds snapshot hash to `(source_sha256, mapping_config, import_mode, validation_version)`.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal
import hashlib
import json
import re
from typing import Any
from uuid import UUID

from app.schemas.imports import (
    VALIDATION_POLICY_VERSION,
    ImportMode,
    ImportType,
    ProposedAction,
)
from app.schemas.rooms import ROOM_TYPES
from app.services.import_parser import SHEET_TYPE_MAP, TEMPLATE_SPECS, ParsedImportFile
from app.services.public_catalogue import is_category_effectively_active
from app.services.retailer_urls import ApprovedRetailerDomain, RetailerUrlValidator

_SLUG_RE = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")
_HEX_RE = re.compile(r"^#[0-9A-Fa-f]{6}$")
_MONEY_RE = re.compile(r"^\d{1,12}(\.\d{1,2})?$")
_CURRENCIES = frozenset({"INR", "USD", "EUR", "GBP"})
_AVAILABILITIES = frozenset({"in_stock", "out_of_stock", "preorder", "unknown"})
_REF_TYPES = frozenset({"unverified", "mrp_verified", "list_price_verified"})


def compute_validation_snapshot_hash(
    *,
    source_file_sha256: str,
    mapping_config: dict[str, dict[str, str]],
    import_mode: ImportMode,
    validation_version: str = VALIDATION_POLICY_VERSION,
) -> str:
    payload = json.dumps(
        {
            "sha256": source_file_sha256,
            "mapping": {s: dict(sorted(m.items())) for s, m in sorted(mapping_config.items())},
            "mode": import_mode,
            "validation_version": validation_version,
        },
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


@dataclass(frozen=True, slots=True)
class CatalogueReferenceSnapshot:
    categories_by_id: dict[str, dict[str, Any]]
    categories_by_slug: dict[str, dict[str, Any]]
    brands_by_slug: dict[str, dict[str, Any]]
    styles_by_slug: dict[str, dict[str, Any]]
    retailers_by_slug: dict[str, dict[str, Any]]
    domains_by_retailer_id: dict[str, list[ApprovedRetailerDomain]]
    products_by_slug: dict[str, dict[str, Any]]
    variants_by_sku: dict[str, dict[str, Any]]
    offers_by_key: dict[tuple[str, str], dict[str, Any]]  # (retailer_slug, external_product_identifier)
    attr_defs_by_code: dict[str, dict[str, Any]]


@dataclass(slots=True)
class ValidatedImportRow:
    sheet_name: str
    sheet_type: ImportType
    row_number: int
    logical_group_key: str
    normalized_payload: dict[str, Any]
    validation_status: str  # "valid" | "invalid"
    proposed_action: ProposedAction
    error_codes: list[str] = field(default_factory=list)
    error_messages: list[str] = field(default_factory=list)
    warning_messages: list[str] = field(default_factory=list)
    resource_id: UUID | None = None
    expected_updated_at: str | None = None


@dataclass(frozen=True, slots=True)
class ValidationOutcome:
    validation_snapshot_hash: str
    total_rows: int
    valid_rows: int
    invalid_rows: int
    warning_count: int
    proposed_creates: int
    proposed_updates: int
    conflicting_records: int
    unresolved_references: int
    rows: tuple[ValidatedImportRow, ...]


def resolve_sheet_type(import_type: ImportType, sheet_name: str) -> ImportType:
    if import_type == "workbook":
        return SHEET_TYPE_MAP.get(sheet_name.strip().lower(), "products")
    return import_type


def auto_map_headers(import_type: ImportType, sheet_name: str, headers: tuple[str, ...]) -> dict[str, str]:
    target_type = resolve_sheet_type(import_type, sheet_name)
    allowed = {f.name for f in TEMPLATE_SPECS[target_type].fields}
    mapping: dict[str, str] = {}
    for h in headers:
        norm = h.strip().lower().replace(" ", "_")
        if norm in allowed:
            mapping[h] = norm
    return mapping


def _parse_iso_dt(raw: str) -> datetime | None:
    if not raw:
        return None
    try:
        dt = datetime.fromisoformat(raw.replace("Z", "+00:00"))
        return dt if dt.tzinfo is not None else None
    except ValueError:
        return None


def _parse_pos_int(raw: str, *, min_v: int = 1, max_v: int = 50_000) -> int | None:
    if not raw or not raw.isdigit():
        return None
    val = int(raw)
    return val if min_v <= val <= max_v else None


def _parse_decimal(raw: str) -> Decimal | None:
    if not raw or not _MONEY_RE.match(raw):
        return None
    val = Decimal(raw)
    return val if val >= Decimal("0") and val.is_finite() else None


class CatalogueImportValidationService:
    """Pure, mutation-free dry-run validator reusable across API preview and worker."""

    @staticmethod
    def validate_mapping(
        *,
        import_type: ImportType,
        parsed: ParsedImportFile,
        mapping_config: dict[str, dict[str, str]],
    ) -> None:
        for ws in parsed.sheets:
            target_type = resolve_sheet_type(import_type, ws.sheet_name)
            allowed = {f.name for f in TEMPLATE_SPECS[target_type].fields}
            sheet_map = mapping_config.get(ws.sheet_name) or auto_map_headers(
                import_type, ws.sheet_name, ws.headers
            )
            seen_dests: set[str] = set()
            for src, dest in sheet_map.items():
                if not dest:
                    continue
                if dest not in allowed:
                    raise ValueError(
                        f"Unsupported destination field '{dest}' in sheet '{ws.sheet_name}' (mapped from '{src}')."
                    )
                if dest in seen_dests:
                    raise ValueError(f"Duplicate mapping to destination field '{dest}' in sheet '{ws.sheet_name}'.")
                seen_dests.add(dest)

    @staticmethod
    def validate(
        *,
        import_type: ImportType,
        import_mode: ImportMode,
        source_file_sha256: str,
        parsed: ParsedImportFile,
        mapping_config: dict[str, dict[str, str]],
        refs: CatalogueReferenceSnapshot,
    ) -> ValidationOutcome:
        CatalogueImportValidationService.validate_mapping(
            import_type=import_type, parsed=parsed, mapping_config=mapping_config
        )

        # Pass 1: normalize rows and collect same-file parent identifiers.
        staged: list[tuple[str, ImportType, int, dict[str, str], list[str]]] = []
        same_file_products: set[str] = set()
        same_file_skus: set[str] = set()
        dup_product_slugs: set[str] = set()
        dup_skus: set[str] = set()
        dup_offers: set[tuple[str, str]] = set()
        seen_offers: set[tuple[str, str]] = set()

        for ws in parsed.sheets:
            s_type = resolve_sheet_type(import_type, ws.sheet_name)
            s_map = mapping_config.get(ws.sheet_name) or auto_map_headers(
                import_type, ws.sheet_name, ws.headers
            )
            unmapped = [h for h in ws.headers if h and not s_map.get(h)]
            for r_num, raw_row in ws.rows:
                norm: dict[str, str] = {}
                for src, val in raw_row.items():
                    dest = s_map.get(src)
                    if dest:
                        norm[dest] = val.strip()
                warnings = [f"Unmapped column ignored: {u}" for u in unmapped[:5]]
                staged.append((ws.sheet_name, s_type, r_num, norm, warnings))
                if s_type == "products":
                    slug = norm.get("slug", "")
                    if slug:
                        if slug in same_file_products:
                            dup_product_slugs.add(slug)
                        same_file_products.add(slug)
                elif s_type == "variants":
                    sku = norm.get("sku", "")
                    if sku:
                        if sku in same_file_skus:
                            dup_skus.add(sku)
                        same_file_skus.add(sku)
                elif s_type == "offers":
                    key = (norm.get("retailer_slug", ""), norm.get("external_product_identifier", ""))
                    if key[0] and key[1]:
                        if key in seen_offers:
                            dup_offers.add(key)
                        seen_offers.add(key)

        validated_rows: list[ValidatedImportRow] = []
        valid_count = 0
        invalid_count = 0
        warning_count = 0
        creates = 0
        updates = 0
        conflicts = 0
        unresolved = 0

        for s_name, s_type, r_num, norm, warnings in staged:
            vr = ValidatedImportRow(
                sheet_name=s_name,
                sheet_type=s_type,
                row_number=r_num,
                logical_group_key="",
                normalized_payload=dict(norm),
                validation_status="valid",
                proposed_action="create",
                warning_messages=list(warnings),
            )

            def _err(code: str, msg: str, *, is_unresolved: bool = False, is_conflict: bool = False) -> None:
                nonlocal unresolved, conflicts
                vr.error_codes.append(code)
                vr.error_messages.append(msg)
                if is_unresolved:
                    unresolved += 1
                if is_conflict:
                    conflicts += 1

            if s_type == "products":
                slug = norm.get("slug", "")
                name = norm.get("name", "")
                cat_slug = norm.get("category_slug", "")
                brand_slug = norm.get("brand_slug", "")
                vr.logical_group_key = f"product:{slug or r_num}"

                if not slug or not _SLUG_RE.match(slug) or not (2 <= len(slug) <= 120):
                    _err("INVALID_SLUG", "Product slug must be lowercase hyphenated ASCII (2-120 chars).")
                if slug in dup_product_slugs:
                    _err("DUPLICATE_IN_FILE", f"Duplicate product slug '{slug}' in import file.", is_conflict=True)
                if not name or not (2 <= len(name) <= 160):
                    _err("INVALID_NAME", "Product name must be between 2 and 160 characters.")
                cat = refs.categories_by_slug.get(cat_slug)
                if not cat:
                    _err("CATEGORY_NOT_FOUND", f"Category '{cat_slug}' does not exist.", is_unresolved=True)
                elif not is_category_effectively_active(str(cat["id"]), refs.categories_by_id):
                    _err("CATEGORY_INACTIVE", f"Category '{cat_slug}' or an ancestor is inactive.", is_unresolved=True)
                if brand_slug:
                    brand = refs.brands_by_slug.get(brand_slug)
                    if not brand or not bool(brand.get("is_active", False)):
                        _err("BRAND_UNAVAILABLE", f"Brand '{brand_slug}' is missing or inactive.", is_unresolved=True)
                if norm.get("style_slugs"):
                    for ss in [x.strip() for x in norm["style_slugs"].split(",") if x.strip()]:
                        st = refs.styles_by_slug.get(ss)
                        if not st or not bool(st.get("is_active", False)):
                            _err("STYLE_NOT_FOUND", f"Interior style '{ss}' is missing or inactive.", is_unresolved=True)
                if norm.get("room_types"):
                    for rt in [x.strip() for x in norm["room_types"].split(",") if x.strip()]:
                        if rt not in ROOM_TYPES:
                            _err("INVALID_ROOM_TYPE", f"Unsupported room_type '{rt}'.")

                existing = refs.products_by_slug.get(slug)
                if existing:
                    vr.resource_id = UUID(str(existing["id"]))
                    vr.expected_updated_at = str(existing.get("updated_at") or "") or None
                    if import_mode == "CREATE_ONLY":
                        vr.proposed_action = "conflict"
                        _err("SLUG_ALREADY_EXISTS", f"Product slug '{slug}' already exists (CREATE_ONLY).", is_conflict=True)
                    else:
                        vr.proposed_action = "update"
                else:
                    if import_mode == "UPDATE_ONLY":
                        vr.proposed_action = "conflict"
                        _err("PRODUCT_NOT_FOUND", f"Product slug '{slug}' not found (UPDATE_ONLY).", is_unresolved=True)
                    else:
                        vr.proposed_action = "create"

            elif s_type == "variants":
                p_slug = norm.get("product_slug", "")
                sku = norm.get("sku", "")
                v_name = norm.get("variant_name", "")
                vr.logical_group_key = f"product:{p_slug or r_num}"

                if p_slug not in refs.products_by_slug and p_slug not in same_file_products:
                    _err("PARENT_PRODUCT_MISSING", f"Parent product '{p_slug}' not found in DB or file.", is_unresolved=True)
                if not sku or len(sku) > 80:
                    _err("INVALID_SKU", "Variant SKU is required (max 80 chars, preserved as text).")
                if sku in dup_skus:
                    _err("DUPLICATE_SKU_IN_FILE", f"Duplicate SKU '{sku}' in import file.", is_conflict=True)
                if not v_name or not (1 <= len(v_name) <= 120):
                    _err("INVALID_VARIANT_NAME", "variant_name is required (1-120 chars).")
                if norm.get("color_hex") and not _HEX_RE.match(norm["color_hex"]):
                    _err("INVALID_COLOR_HEX", "color_hex must use #RRGGBB format.")
                for df in ("width_mm", "depth_mm", "height_mm"):
                    if norm.get(df) and _parse_pos_int(norm[df], min_v=1, max_v=50_000) is None:
                        _err("INVALID_DIMENSION", f"{df} must be a positive integer in mm (1-50000).")
                if norm.get("weight_grams") and _parse_pos_int(norm["weight_grams"], min_v=1, max_v=5_000_000) is None:
                    _err("INVALID_WEIGHT", "weight_grams must be a positive integer (1-5000000).")

                existing_v = refs.variants_by_sku.get(sku)
                if existing_v:
                    vr.resource_id = UUID(str(existing_v["id"]))
                    vr.expected_updated_at = str(existing_v.get("updated_at") or "") or None
                    if import_mode == "CREATE_ONLY":
                        vr.proposed_action = "conflict"
                        _err("SKU_ALREADY_EXISTS", f"SKU '{sku}' already exists (CREATE_ONLY).", is_conflict=True)
                    else:
                        vr.proposed_action = "update"
                elif import_mode == "UPDATE_ONLY":
                    vr.proposed_action = "conflict"
                    _err("VARIANT_NOT_FOUND", f"SKU '{sku}' not found (UPDATE_ONLY).", is_unresolved=True)
                else:
                    vr.proposed_action = "create"

            elif s_type == "attributes":
                scope = norm.get("target_scope", "").lower()
                p_slug = norm.get("product_slug", "")
                sku = norm.get("variant_sku", "")
                code = norm.get("attribute_code", "").lower()
                val = norm.get("value", "")
                vr.logical_group_key = f"product:{p_slug or r_num}"

                if scope not in ("product", "variant"):
                    _err("INVALID_SCOPE", "target_scope must be 'product' or 'variant'.")
                if p_slug not in refs.products_by_slug and p_slug not in same_file_products:
                    _err("PARENT_PRODUCT_MISSING", f"Product '{p_slug}' not found.", is_unresolved=True)
                if scope == "variant" and sku not in refs.variants_by_sku and sku not in same_file_skus:
                    _err("PARENT_VARIANT_MISSING", f"Variant SKU '{sku}' not found.", is_unresolved=True)
                defn = refs.attr_defs_by_code.get(code)
                if not defn or not bool(defn.get("is_active", False)):
                    _err("ATTRIBUTE_NOT_FOUND", f"Attribute '{code}' does not exist or is inactive.", is_unresolved=True)
                else:
                    dt = str(defn.get("data_type") or "")
                    if not val:
                        _err("EMPTY_ATTRIBUTE_VALUE", f"Value required for attribute '{code}'.")
                    elif dt == "integer" and not re.match(r"^\d+$", val):
                        _err("INVALID_ATTRIBUTE_TYPE", f"Attribute '{code}' expects an integer.")
                    elif dt == "decimal" and _parse_decimal(val) is None:
                        _err("INVALID_ATTRIBUTE_TYPE", f"Attribute '{code}' expects a decimal.")
                    elif dt == "boolean" and val.lower() not in ("true", "false"):
                        _err("INVALID_ATTRIBUTE_TYPE", f"Attribute '{code}' expects true/false.")
                    elif dt == "enum":
                        allowed = defn.get("allowed_options") or []
                        if allowed and val not in allowed:
                            _err("INVALID_ENUM_OPTION", f"Value '{val}' not allowed for '{code}'.")
                    elif dt == "multi_enum":
                        allowed = defn.get("allowed_options") or []
                        parts = [x.strip() for x in val.split(",") if x.strip()]
                        if allowed and any(p not in allowed for p in parts):
                            _err("INVALID_ENUM_OPTION", f"One or more values not allowed for '{code}'.")
                vr.proposed_action = "update" if import_mode == "UPDATE_ONLY" else "create"

            elif s_type == "offers":
                sku = norm.get("variant_sku", "")
                r_slug = norm.get("retailer_slug", "")
                ext_id = norm.get("external_product_identifier", "")
                url = norm.get("product_url", "")
                curr = norm.get("currency", "").upper()
                cp_raw = norm.get("current_price", "")
                rp_raw = norm.get("reference_price", "")
                ref_type = norm.get("reference_price_type", "")
                avail = norm.get("availability_status", "").lower()
                p_obs_raw = norm.get("price_observed_at", "")
                a_obs_raw = norm.get("availability_observed_at", "")
                vr.logical_group_key = f"variant:{sku or r_num}"

                if sku not in refs.variants_by_sku and sku not in same_file_skus:
                    _err("PARENT_VARIANT_MISSING", f"Variant SKU '{sku}' not found.", is_unresolved=True)
                retailer = refs.retailers_by_slug.get(r_slug)
                if not retailer or not bool(retailer.get("is_active", False)):
                    _err("RETAILER_UNAVAILABLE", f"Retailer '{r_slug}' is missing or inactive.", is_unresolved=True)
                else:
                    domains = refs.domains_by_retailer_id.get(str(retailer["id"]), [])
                    try:
                        RetailerUrlValidator.validate_url(url, retailer_is_active=True, domains=domains)
                    except ValueError as exc:
                        _err("UNAPPROVED_RETAILER_URL", str(exc), is_unresolved=True)
                if not ext_id:
                    _err("INVALID_EXTERNAL_ID", "external_product_identifier is required.")
                if (r_slug, ext_id) in dup_offers:
                    _err("DUPLICATE_OFFER_IN_FILE", f"Duplicate offer '{r_slug}:{ext_id}' in file.", is_conflict=True)
                if curr not in _CURRENCIES:
                    _err("INVALID_CURRENCY", f"Unsupported currency '{curr}'.")
                if cp_raw:
                    if _parse_decimal(cp_raw) is None:
                        _err("INVALID_PRICE", "current_price must be a valid non-negative decimal (<= 2 dp).")
                    if _parse_iso_dt(p_obs_raw) is None:
                        _err("MISSING_PRICE_TIMESTAMP", "current_price requires a timezone-aware ISO-8601 price_observed_at.")
                if rp_raw and _parse_decimal(rp_raw) is None:
                    _err("INVALID_REFERENCE_PRICE", "reference_price must be a valid non-negative decimal.")
                if ref_type and ref_type not in _REF_TYPES:
                    _err("INVALID_REFERENCE_TYPE", f"Unsupported reference_price_type '{ref_type}'.")
                if ref_type and not rp_raw:
                    _err("MISSING_REFERENCE_PRICE", "reference_price_type requires reference_price.")
                if avail not in _AVAILABILITIES:
                    _err("INVALID_AVAILABILITY", f"Unsupported availability_status '{avail}'.")
                if a_obs_raw and _parse_iso_dt(a_obs_raw) is None:
                    _err("INVALID_TIMESTAMP", "availability_observed_at must be timezone-aware ISO-8601.")

                existing_o = refs.offers_by_key.get((r_slug, ext_id))
                if existing_o:
                    vr.resource_id = UUID(str(existing_o["id"]))
                    vr.expected_updated_at = str(existing_o.get("updated_at") or "") or None
                    if import_mode == "CREATE_ONLY":
                        vr.proposed_action = "conflict"
                        _err("OFFER_ALREADY_EXISTS", f"Offer '{r_slug}:{ext_id}' already exists (CREATE_ONLY).", is_conflict=True)
                    else:
                        vr.proposed_action = "update"
                elif import_mode == "UPDATE_ONLY":
                    vr.proposed_action = "conflict"
                    _err("OFFER_NOT_FOUND", f"Offer '{r_slug}:{ext_id}' not found (UPDATE_ONLY).", is_unresolved=True)
                else:
                    vr.proposed_action = "create"

            elif s_type == "price_availability":
                r_slug = norm.get("retailer_slug", "")
                ext_id = norm.get("external_product_identifier", "")
                curr = norm.get("currency", "").upper()
                cp_raw = norm.get("current_price", "")
                avail = norm.get("availability_status", "").lower()
                vr.logical_group_key = f"offer:{r_slug}:{ext_id or r_num}"

                if curr not in _CURRENCIES:
                    _err("INVALID_CURRENCY", f"Unsupported currency '{curr}'.")
                if cp_raw and _parse_decimal(cp_raw) is None:
                    _err("INVALID_PRICE", "current_price must be a valid non-negative decimal.")
                if cp_raw and _parse_iso_dt(norm.get("price_observed_at", "")) is None:
                    _err("MISSING_PRICE_TIMESTAMP", "current_price requires ISO-8601 price_observed_at.")
                if avail and avail not in _AVAILABILITIES:
                    _err("INVALID_AVAILABILITY", f"Unsupported availability_status '{avail}'.")
                existing_o = refs.offers_by_key.get((r_slug, ext_id))
                if not existing_o:
                    vr.proposed_action = "conflict"
                    _err("OFFER_NOT_FOUND", f"Offer '{r_slug}:{ext_id}' not found.", is_unresolved=True)
                else:
                    vr.resource_id = UUID(str(existing_o["id"]))
                    vr.expected_updated_at = str(existing_o.get("updated_at") or "") or None
                    vr.proposed_action = "update"

            warning_count += len(vr.warning_messages)
            if vr.error_codes:
                vr.validation_status = "invalid"
                invalid_count += 1
            else:
                vr.validation_status = "valid"
                valid_count += 1
                if vr.proposed_action == "create":
                    creates += 1
                elif vr.proposed_action == "update":
                    updates += 1

            validated_rows.append(vr)

        snap_hash = compute_validation_snapshot_hash(
            source_file_sha256=source_file_sha256,
            mapping_config=mapping_config,
            import_mode=import_mode,
        )
        return ValidationOutcome(
            validation_snapshot_hash=snap_hash,
            total_rows=len(validated_rows),
            valid_rows=valid_count,
            invalid_rows=invalid_count,
            warning_count=warning_count,
            proposed_creates=creates,
            proposed_updates=updates,
            conflicting_records=conflicts,
            unresolved_references=unresolved,
            rows=tuple(validated_rows),
        )
