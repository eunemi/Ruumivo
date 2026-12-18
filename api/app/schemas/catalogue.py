"""Typed Pydantic v2 contracts for the Ruumivo Furniture Catalogue (PART 13.1).

Strictly separates:
  - Internal database record representations (`*Record`)
  - Future administrative write contracts (`*AdminCreate`, `*AdminUpdate`)
  - Future public catalogue response contracts (`Public*Response`)

Zero database I/O, zero network fetches, zero product CRUD endpoints (PART 13.5),
and zero unverified commercial data or currency conversion.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
import ipaddress
import re
from typing import Annotated, Any, Literal
from urllib.parse import urlsplit
from uuid import UUID

from pydantic import (
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    field_validator,
    model_validator,
)

from app.schemas.rooms import RoomType

# ---------------------------------------------------------------------------
# Canonical Enums & Constants
# ---------------------------------------------------------------------------
PublicationStatus = Literal["draft", "published", "archived"]
VerificationStatus = Literal["unverified", "verified", "disputed"]
ImageRole = Literal[
    "primary",
    "gallery",
    "detail",
    "lifestyle",
    "dimension_reference",
]
ImageRightsStatus = Literal[
    "pending_verification",
    "licensed",
    "manufacturer_authorized",
    "owned",
    "restricted",
    "rejected",
]
ImageContentType = Literal["image/jpeg", "image/png", "image/webp"]
AttributeDataType = Literal[
    "text",
    "integer",
    "decimal",
    "boolean",
    "enum",
    "multi_enum",
]
AttributeScope = Literal["product", "variant", "both"]
AssociationSourceType = Literal["manual_curated", "manufacturer_spec", "import_review"]
AvailabilityStatus = Literal["in_stock", "out_of_stock", "preorder", "unknown"]
OfferStatus = Literal["active", "inactive", "expired"]
ReferencePriceType = Literal["unverified", "mrp_verified", "list_price_verified"]

PUBLIC_ELIGIBLE_RIGHTS_STATUSES: frozenset[ImageRightsStatus] = frozenset(
    {"licensed", "manufacturer_authorized", "owned"}
)

DEFAULT_DISPLAY_CURRENCY = "INR"
MAX_DIMENSION_MM = 50_000
MAX_WEIGHT_GRAMS = 5_000_000
MAX_IMAGE_PIXEL_SIZE = 20_000
MAX_MONETARY_AMOUNT = Decimal("999999999999.99")

_SLUG_RE = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")
_ATTR_CODE_RE = re.compile(r"^[a-z][a-z0-9_]{1,63}$")
_SKU_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:/-]{1,99}$")
_HEX_COLOR_RE = re.compile(r"^#[0-9A-Fa-f]{6}$")
_COUNTRY_RE = re.compile(r"^[A-Z]{2}$")
_CURRENCY_RE = re.compile(r"^[A-Z]{3}$")
_DNS_HOST_RE = re.compile(
    r"^[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?(\.[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?)*\.[a-z]{2,63}$"
)
_BLOCKED_HOST_SUFFIX_RE = re.compile(r"(^|\.)(localhost|local|internal|arpa|home\.arpa)$")
_CNTRL_RE = re.compile(r"[\x00-\x1f\x7f]")
_SPACE_OR_CNTRL_RE = re.compile(r"[\s\x00-\x1f\x7f]")
_URL_SCHEME_PREFIX_RE = re.compile(r"^(https?|data|javascript|file):", re.IGNORECASE)


# ---------------------------------------------------------------------------
# Pure Validation Helpers (No Network Fetches)
# ---------------------------------------------------------------------------
def _validate_clean_text(value: Any, *, field_name: str, min_len: int, max_len: int) -> str:
    if not isinstance(value, str):
        raise ValueError(f"{field_name} must be a string.")
    if _CNTRL_RE.search(value):
        raise ValueError(f"{field_name} contains invalid control characters.")
    trimmed = value.strip()
    if len(trimmed) < min_len:
        raise ValueError(f"{field_name} must be at least {min_len} characters.")
    if len(trimmed) > max_len:
        raise ValueError(f"{field_name} must not exceed {max_len} characters.")
    return trimmed


def _validate_optional_bounded_text(
    value: Any, *, field_name: str, max_len: int
) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise ValueError(f"{field_name} must be a string.")
    if "\x00" in value:
        raise ValueError(f"{field_name} contains invalid NUL characters.")
    if len(value) > max_len:
        raise ValueError(f"{field_name} must not exceed {max_len} characters.")
    trimmed = value.strip()
    return trimmed if trimmed else None


def _validate_slug(value: Any, *, max_len: int = 80) -> str:
    if not isinstance(value, str):
        raise ValueError("Slug must be a string.")
    cleaned = value.strip()
    if len(cleaned) < 2 or len(cleaned) > max_len or not _SLUG_RE.match(cleaned):
        raise ValueError(f"Slug must be lowercase kebab-case (2..{max_len} chars).")
    return cleaned


def validate_safe_relative_asset_path(value: Any) -> str:
    """Matches PostgreSQL `public.is_safe_relative_asset_path`."""
    if not isinstance(value, str):
        raise ValueError("Asset path must be a string.")
    if (
        value != value.strip()
        or not (1 <= len(value) <= 512)
        or ".." in value
        or "\\" in value
        or "//" in value
        or value.startswith("/")
        or _URL_SCHEME_PREFIX_RE.match(value)
        or _CNTRL_RE.search(value)
    ):
        raise ValueError("Asset path must be a safe relative storage key.")
    return value


def validate_dns_hostname(host: str) -> str:
    """Validates a normalized lowercase public DNS hostname (rejects IPs/internal hosts)."""
    if not isinstance(host, str):
        raise ValueError("Hostname must be a string.")
    normalized = host.strip().lower()
    if host != normalized or not _DNS_HOST_RE.match(normalized):
        raise ValueError("Hostname must be a normalized lowercase public DNS name.")
    if _BLOCKED_HOST_SUFFIX_RE.search(normalized):
        raise ValueError("Internal or loopback hostnames are not permitted.")
    try:
        ipaddress.ip_address(normalized)
    except ValueError:
        return normalized
    raise ValueError("IP literal hostnames are not permitted.")


def validate_safe_https_url(value: Any) -> str:
    """Validates a public HTTPS URL without performing any outbound network requests."""
    if not isinstance(value, str):
        raise ValueError("URL must be a string.")
    if not (12 <= len(value) <= 2048):
        raise ValueError("URL length must be between 12 and 2048 characters.")
    if _SPACE_OR_CNTRL_RE.search(value) or "\\" in value:
        raise ValueError("URL contains whitespace, backslashes, or control characters.")
    if not value.lower().startswith("https://"):
        raise ValueError("Only HTTPS destination URLs are permitted.")
    parts = urlsplit(value)
    if parts.scheme.lower() != "https":
        raise ValueError("Only HTTPS destination URLs are permitted.")
    if parts.username is not None or parts.password is not None or "@" in parts.netloc:
        raise ValueError("Embedded credentials in URLs are not permitted.")
    if ":" in parts.netloc or "[" in parts.netloc:
        raise ValueError("Explicit ports and IPv6 literals in URLs are not permitted.")
    if not parts.hostname:
        raise ValueError("URL must include a valid hostname.")
    validate_dns_hostname(parts.hostname)
    return value


def validate_retailer_destination_url(url: str, approved_hosts: list[str] | tuple[str, ...]) -> str:
    """Validates an HTTPS offer URL and ensures its host matches the retailer allowlist."""
    validated = validate_safe_https_url(url)
    host = (urlsplit(validated).hostname or "").lower()
    if not approved_hosts:
        raise ValueError("Retailer has no approved_hosts configured.")
    for raw_allowed in approved_hosts:
        allowed = validate_dns_hostname(raw_allowed)
        if host == allowed or host.endswith(f".{allowed}"):
            return validated
    raise ValueError(f"Destination host '{host}' is not in the retailer's approved_hosts.")


def _validate_money_decimal(value: Any) -> Decimal | None:
    """Strict non-negative NUMERIC(14, 2) validator rejecting bool and binary float."""
    if value is None:
        return None
    if isinstance(value, (bool, float)):
        raise ValueError("Monetary values must use Decimal, int, or decimal string (never float or bool).")
    try:
        parsed = value if isinstance(value, Decimal) else Decimal(str(value).strip())
    except (InvalidOperation, ValueError) as exc:
        raise ValueError("Monetary value must be a valid finite decimal.") from exc
    if not parsed.is_finite():
        raise ValueError("Monetary value must be finite.")
    if parsed < Decimal("0"):
        raise ValueError("Monetary value must be non-negative.")
    if parsed > MAX_MONETARY_AMOUNT:
        raise ValueError(f"Monetary value must not exceed {MAX_MONETARY_AMOUNT}.")
    exponent = parsed.as_tuple().exponent
    if isinstance(exponent, int) and exponent < -2:
        raise ValueError("Monetary value must have at most 2 decimal places.")
    return parsed.quantize(Decimal("0.01"))


def _validate_attr_decimal(value: Any) -> Decimal | None:
    if value is None:
        return None
    if isinstance(value, (bool, float)):
        raise ValueError("Attribute decimal must use Decimal, int, or string (never float or bool).")
    try:
        parsed = value if isinstance(value, Decimal) else Decimal(str(value).strip())
    except (InvalidOperation, ValueError) as exc:
        raise ValueError("Attribute decimal must be finite.") from exc
    if not parsed.is_finite():
        raise ValueError("Attribute decimal must be finite.")
    exponent = parsed.as_tuple().exponent
    if isinstance(exponent, int) and exponent < -4:
        raise ValueError("Attribute decimal must have at most 4 decimal places.")
    return parsed


def _validate_iso_code(value: Any, *, pattern: re.Pattern[str], label: str) -> str:
    if not isinstance(value, str):
        raise ValueError(f"{label} must be a string.")
    cleaned = value.strip().upper()
    if not pattern.match(cleaned):
        raise ValueError(f"{label} format is invalid.")
    return cleaned


Slug80 = Annotated[str, BeforeValidator(lambda v: _validate_slug(v, max_len=80))]
Slug120 = Annotated[str, BeforeValidator(lambda v: _validate_slug(v, max_len=120))]
RelativeAssetPath = Annotated[str, BeforeValidator(validate_safe_relative_asset_path)]
SafeHttpsUrl = Annotated[str, BeforeValidator(validate_safe_https_url)]
CurrencyCode = Annotated[str, BeforeValidator(lambda v: _validate_iso_code(v, pattern=_CURRENCY_RE, label="Currency code"))]
CountryCode = Annotated[str, BeforeValidator(lambda v: _validate_iso_code(v, pattern=_COUNTRY_RE, label="Country code"))]
MoneyAmount = Annotated[Decimal | None, BeforeValidator(_validate_money_decimal)]
AttributeDecimal = Annotated[Decimal | None, BeforeValidator(_validate_attr_decimal)]
PositiveDimensionMm = Annotated[int, Field(strict=True, ge=1, le=MAX_DIMENSION_MM)]
PositiveWeightGrams = Annotated[int, Field(strict=True, ge=1, le=MAX_WEIGHT_GRAMS)]
PositivePixelDim = Annotated[int, Field(strict=True, ge=1, le=MAX_IMAGE_PIXEL_SIZE)]


# ---------------------------------------------------------------------------
# Offer Freshness Policy (Pure UTC Evaluation)
# ---------------------------------------------------------------------------
class OfferFreshnessPolicy(BaseModel):
    """Configurable staleness thresholds for external merchant observations."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    price_max_age_hours: int = Field(default=24, ge=1, le=24 * 30)
    availability_max_age_hours: int = Field(default=24, ge=1, le=24 * 30)


class OfferFreshnessResult(BaseModel):
    """Explicit staleness report so stale prices are never presented as verified current."""

    model_config = ConfigDict(frozen=True)

    is_price_stale: bool
    is_availability_stale: bool


def evaluate_offer_freshness(
    *,
    price_observed_at: datetime | None,
    availability_observed_at: datetime | None,
    policy: OfferFreshnessPolicy = OfferFreshnessPolicy(),
    now: datetime | None = None,
) -> OfferFreshnessResult:
    reference_now = now or datetime.now(timezone.utc)
    if reference_now.tzinfo is None:
        reference_now = reference_now.replace(tzinfo=timezone.utc)

    def _is_stale(ts: datetime | None, max_hours: int) -> bool:
        if ts is None:
            return True
        aware = ts if ts.tzinfo is not None else ts.replace(tzinfo=timezone.utc)
        return (reference_now - aware) > timedelta(hours=max_hours)

    return OfferFreshnessResult(
        is_price_stale=_is_stale(price_observed_at, policy.price_max_age_hours),
        is_availability_stale=_is_stale(availability_observed_at, policy.availability_max_age_hours),
    )


# ---------------------------------------------------------------------------
# 1. Categories
# ---------------------------------------------------------------------------
class FurnitureCategoryRecord(BaseModel):
    model_config = ConfigDict(frozen=True)

    id: UUID
    parent_id: UUID | None = None
    name: str
    slug: Slug80
    description: str | None = None
    image_path: RelativeAssetPath | None = None
    sort_order: int = Field(ge=0)
    is_active: bool
    created_at: datetime
    updated_at: datetime


class FurnitureCategoryAdminCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    parent_id: UUID | None = None
    name: str
    slug: Slug80
    description: str | None = None
    image_path: RelativeAssetPath | None = None
    sort_order: int = Field(default=0, ge=0)
    is_active: bool = True

    @field_validator("name", mode="before")
    @classmethod
    def _v_name(cls, v: Any) -> str:
        return _validate_clean_text(v, field_name="Category name", min_len=2, max_len=100)

    @field_validator("description", mode="before")
    @classmethod
    def _v_desc(cls, v: Any) -> str | None:
        return _validate_optional_bounded_text(v, field_name="Category description", max_len=1000)


class PublicFurnitureCategoryResponse(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    id: UUID
    parent_id: UUID | None = None
    name: str
    slug: Slug80
    description: str | None = None
    image_path: RelativeAssetPath | None = None
    sort_order: int = Field(ge=0)


# ---------------------------------------------------------------------------
# 2. Brands (Internal provenance separated from public responses)
# ---------------------------------------------------------------------------
class FurnitureBrandRecord(BaseModel):
    model_config = ConfigDict(frozen=True)

    id: UUID
    name: str
    slug: Slug80
    description: str | None = None
    logo_path: RelativeAssetPath | None = None
    website_url: SafeHttpsUrl | None = None
    country_code: CountryCode | None = None
    verification_status: VerificationStatus
    source_reference: str | None = None
    last_verified_at: datetime | None = None
    is_active: bool
    created_at: datetime
    updated_at: datetime


class FurnitureBrandAdminCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str
    slug: Slug80
    description: str | None = None
    logo_path: RelativeAssetPath | None = None
    website_url: SafeHttpsUrl | None = None
    country_code: CountryCode | None = None
    verification_status: VerificationStatus = "unverified"
    source_reference: str | None = Field(default=None, max_length=512)
    is_active: bool = True

    @field_validator("name", mode="before")
    @classmethod
    def _v_name(cls, v: Any) -> str:
        return _validate_clean_text(v, field_name="Brand name", min_len=2, max_len=120)

    @field_validator("description", mode="before")
    @classmethod
    def _v_desc(cls, v: Any) -> str | None:
        return _validate_optional_bounded_text(v, field_name="Brand description", max_len=2000)


class PublicFurnitureBrandResponse(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    id: UUID
    name: str
    slug: Slug80
    description: str | None = None
    logo_path: RelativeAssetPath | None = None
    website_url: SafeHttpsUrl | None = None
    country_code: CountryCode | None = None


# ---------------------------------------------------------------------------
# 3. Retailers (External Merchants — Zero Credentials / No `approved_hosts` Publicly)
# ---------------------------------------------------------------------------
class FurnitureRetailerRecord(BaseModel):
    model_config = ConfigDict(frozen=True)

    id: UUID
    name: str
    slug: Slug80
    website_url: SafeHttpsUrl | None = None
    logo_path: RelativeAssetPath | None = None
    country_code: CountryCode | None = None
    approved_hosts: list[str]
    is_active: bool
    created_at: datetime
    updated_at: datetime

    @field_validator("approved_hosts")
    @classmethod
    def _v_hosts(cls, hosts: list[str]) -> list[str]:
        return [validate_dns_hostname(h) for h in hosts]


class FurnitureRetailerAdminCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str
    slug: Slug80
    website_url: SafeHttpsUrl | None = None
    logo_path: RelativeAssetPath | None = None
    country_code: CountryCode | None = None
    approved_hosts: list[str] = Field(default_factory=list)
    is_active: bool = True

    @field_validator("name", mode="before")
    @classmethod
    def _v_name(cls, v: Any) -> str:
        return _validate_clean_text(v, field_name="Retailer name", min_len=2, max_len=120)

    @field_validator("approved_hosts")
    @classmethod
    def _v_hosts(cls, hosts: list[str]) -> list[str]:
        return [validate_dns_hostname(h) for h in hosts]


class PublicFurnitureRetailerResponse(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    id: UUID
    name: str
    slug: Slug80
    website_url: SafeHttpsUrl | None = None
    logo_path: RelativeAssetPath | None = None
    country_code: CountryCode | None = None


# ---------------------------------------------------------------------------
# 4. Canonical Products
# ---------------------------------------------------------------------------
class FurnitureProductRecord(BaseModel):
    model_config = ConfigDict(frozen=True)

    id: UUID
    category_id: UUID
    brand_id: UUID | None = None
    name: str
    slug: Slug120
    short_description: str | None = None
    description: str | None = None
    manufacturer_model_number: str | None = None
    publication_status: PublicationStatus
    spec_source_reference: str | None = None
    spec_verification_status: VerificationStatus
    last_verified_at: datetime | None = None
    internal_notes: str | None = None
    created_at: datetime
    updated_at: datetime
    published_at: datetime | None = None
    archived_at: datetime | None = None

    @model_validator(mode="after")
    def _validate_lifecycle(self) -> FurnitureProductRecord:
        if self.publication_status == "published" and self.published_at is None:
            raise ValueError("Published products must include published_at.")
        if self.publication_status == "archived" and self.archived_at is None:
            raise ValueError("Archived products must include archived_at.")
        if self.publication_status == "draft" and self.archived_at is not None:
            raise ValueError("Draft products cannot have archived_at set.")
        return self


class FurnitureProductAdminCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    category_id: UUID
    brand_id: UUID | None = None
    name: str
    slug: Slug120
    short_description: str | None = None
    description: str | None = None
    manufacturer_model_number: str | None = None
    publication_status: PublicationStatus = "draft"
    spec_source_reference: str | None = Field(default=None, max_length=512)
    spec_verification_status: VerificationStatus = "unverified"
    internal_notes: str | None = Field(default=None, max_length=2000)

    @field_validator("name", mode="before")
    @classmethod
    def _v_name(cls, v: Any) -> str:
        return _validate_clean_text(v, field_name="Product name", min_len=2, max_len=180)

    @field_validator("short_description", mode="before")
    @classmethod
    def _v_short(cls, v: Any) -> str | None:
        return _validate_optional_bounded_text(v, field_name="Short description", max_len=320)

    @field_validator("description", mode="before")
    @classmethod
    def _v_desc(cls, v: Any) -> str | None:
        return _validate_optional_bounded_text(v, field_name="Description", max_len=5000)

    @field_validator("manufacturer_model_number", mode="before")
    @classmethod
    def _v_mfg(cls, v: Any) -> str | None:
        if v is None:
            return None
        return _validate_clean_text(v, field_name="Manufacturer model number", min_len=1, max_len=120)


class PublicFurnitureProductResponse(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    id: UUID
    category_id: UUID
    brand_id: UUID | None = None
    name: str
    slug: Slug120
    short_description: str | None = None
    description: str | None = None
    manufacturer_model_number: str | None = None
    published_at: datetime | None = None
    updated_at: datetime


# ---------------------------------------------------------------------------
# 5. Product Variants (Canonical mm & grams; NULL = unknown, never 0)
# ---------------------------------------------------------------------------
class FurnitureProductVariantRecord(BaseModel):
    model_config = ConfigDict(frozen=True)

    id: UUID
    product_id: UUID
    sku: str
    variant_name: str
    is_default: bool = False
    manufacturer_variant_identifier: str | None = None
    color_name: str | None = None
    color_hex: str | None = None
    width_mm: PositiveDimensionMm | None = None
    depth_mm: PositiveDimensionMm | None = None
    height_mm: PositiveDimensionMm | None = None
    weight_grams: PositiveWeightGrams | None = None
    is_active: bool
    created_at: datetime
    updated_at: datetime

    @field_validator("sku")
    @classmethod
    def _v_sku(cls, v: str) -> str:
        if not _SKU_RE.match(v):
            raise ValueError("SKU format is invalid.")
        return v

    @field_validator("color_hex")
    @classmethod
    def _v_hex(cls, v: str | None) -> str | None:
        if v is not None and not _HEX_COLOR_RE.match(v):
            raise ValueError("color_hex must be #RRGGBB.")
        return v


class FurnitureProductVariantAdminCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    product_id: UUID
    sku: str
    variant_name: str
    is_default: bool = False
    manufacturer_variant_identifier: str | None = None
    color_name: str | None = None
    color_hex: str | None = None
    width_mm: PositiveDimensionMm | None = None
    depth_mm: PositiveDimensionMm | None = None
    height_mm: PositiveDimensionMm | None = None
    weight_grams: PositiveWeightGrams | None = None
    is_active: bool = True

    @field_validator("sku")
    @classmethod
    def _v_sku(cls, v: str) -> str:
        if not _SKU_RE.match(v):
            raise ValueError("SKU format is invalid.")
        return v

    @field_validator("variant_name", mode="before")
    @classmethod
    def _v_name(cls, v: Any) -> str:
        return _validate_clean_text(v, field_name="Variant name", min_len=1, max_len=180)

    @field_validator("color_name", mode="before")
    @classmethod
    def _v_color(cls, v: Any) -> str | None:
        if v is None:
            return None
        return _validate_clean_text(v, field_name="Color name", min_len=1, max_len=80)

    @field_validator("color_hex")
    @classmethod
    def _v_hex(cls, v: str | None) -> str | None:
        if v is not None and not _HEX_COLOR_RE.match(v):
            raise ValueError("color_hex must be #RRGGBB.")
        return v


class PublicFurnitureVariantResponse(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    id: UUID
    product_id: UUID
    sku: str
    variant_name: str
    is_default: bool
    manufacturer_variant_identifier: str | None = None
    color_name: str | None = None
    color_hex: str | None = None
    width_mm: PositiveDimensionMm | None = None
    depth_mm: PositiveDimensionMm | None = None
    height_mm: PositiveDimensionMm | None = None
    weight_grams: PositiveWeightGrams | None = None


# ---------------------------------------------------------------------------
# 6. Product Image Metadata (Rights & Provenance Gated)
# ---------------------------------------------------------------------------
class FurnitureProductImageRecord(BaseModel):
    model_config = ConfigDict(frozen=True)

    id: UUID
    product_id: UUID
    variant_id: UUID | None = None
    storage_path: RelativeAssetPath
    alt_text: str
    image_role: ImageRole
    sort_order: int = Field(ge=0)
    width: PositivePixelDim | None = None
    height: PositivePixelDim | None = None
    content_type: ImageContentType | None = None
    rights_status: ImageRightsStatus
    source_reference: str | None = Field(default=None, max_length=512)
    is_public_eligible: bool
    created_at: datetime
    updated_at: datetime

    @field_validator("alt_text", mode="before")
    @classmethod
    def _v_alt(cls, v: Any) -> str:
        return _validate_clean_text(v, field_name="Alt text", min_len=2, max_len=280)

    @model_validator(mode="after")
    def _v_rights_gate(self) -> FurnitureProductImageRecord:
        if self.is_public_eligible and self.rights_status not in PUBLIC_ELIGIBLE_RIGHTS_STATUSES:
            raise ValueError(
                "Only licensed, manufacturer_authorized, or owned images may be marked public-eligible."
            )
        return self


class PublicFurnitureImageResponse(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    id: UUID
    product_id: UUID
    variant_id: UUID | None = None
    storage_path: RelativeAssetPath
    alt_text: str
    image_role: ImageRole
    sort_order: int = Field(ge=0)
    width: PositivePixelDim | None = None
    height: PositivePixelDim | None = None
    content_type: ImageContentType | None = None


# ---------------------------------------------------------------------------
# 7. Controlled Attributes & Typed Value Validation
# ---------------------------------------------------------------------------
class FurnitureAttributeDefinitionRecord(BaseModel):
    model_config = ConfigDict(frozen=True)

    id: UUID
    code: str
    name: str
    description: str | None = None
    data_type: AttributeDataType
    unit: str | None = None
    scope: AttributeScope = "both"
    allowed_options: list[str] | None = None
    validation_rules: dict[str, Any] = Field(default_factory=dict)
    is_filterable: bool = False
    is_active: bool = True
    sort_order: int = Field(default=0, ge=0)
    created_at: datetime
    updated_at: datetime

    @field_validator("code")
    @classmethod
    def _v_code(cls, v: str) -> str:
        if not _ATTR_CODE_RE.match(v):
            raise ValueError("Attribute code must be lowercase snake_case (2..64 chars).")
        return v

    @model_validator(mode="after")
    def _v_options(self) -> FurnitureAttributeDefinitionRecord:
        if self.data_type in ("enum", "multi_enum"):
            if not self.allowed_options:
                raise ValueError("enum and multi_enum attributes require non-empty allowed_options.")
        elif self.allowed_options is not None:
            raise ValueError("allowed_options is only valid for enum and multi_enum attributes.")
        return self


class FurnitureAttributeValuePayload(BaseModel):
    """Typed single-column value container matching PostgreSQL attribute value tables."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    attribute_id: UUID
    value_text: str | None = Field(default=None, max_length=1000)
    value_integer: int | None = Field(default=None, strict=True)
    value_decimal: AttributeDecimal = None
    value_boolean: bool | None = Field(default=None, strict=True)
    value_enum: str | None = None
    value_multi_enum: list[str] | None = None

    @model_validator(mode="after")
    def _v_exactly_one(self) -> FurnitureAttributeValuePayload:
        non_null = sum(
            v is not None
            for v in (
                self.value_text,
                self.value_integer,
                self.value_decimal,
                self.value_boolean,
                self.value_enum,
                self.value_multi_enum,
            )
        )
        if non_null != 1:
            raise ValueError("Exactly one typed attribute value column must be set.")
        return self


def validate_typed_attribute_value(
    definition: FurnitureAttributeDefinitionRecord,
    payload: FurnitureAttributeValuePayload,
    *,
    target_scope: Literal["product", "variant"],
) -> None:
    """Validates an attribute value against its definition (mirrors DB trigger)."""
    if not definition.is_active:
        raise ValueError(f"Attribute '{definition.code}' is inactive.")
    if definition.scope != "both" and definition.scope != target_scope:
        raise ValueError(
            f"Attribute '{definition.code}' cannot be assigned at {target_scope} scope."
        )
    rules = definition.validation_rules
    dtype = definition.data_type
    if dtype == "text":
        if payload.value_text is None or not payload.value_text.strip() or "\x00" in payload.value_text:
            raise ValueError(f"Attribute '{definition.code}' requires non-blank value_text.")
        max_length = rules.get("max_length")
        if max_length is not None and len(payload.value_text) > int(max_length):
            raise ValueError(f"Attribute '{definition.code}' exceeds max_length {max_length}.")
    elif dtype == "integer":
        if payload.value_integer is None:
            raise ValueError(f"Attribute '{definition.code}' requires value_integer.")
        if "min" in rules and payload.value_integer < Decimal(str(rules["min"])):
            raise ValueError(f"Attribute '{definition.code}' is below minimum.")
        if "max" in rules and payload.value_integer > Decimal(str(rules["max"])):
            raise ValueError(f"Attribute '{definition.code}' exceeds maximum.")
    elif dtype == "decimal":
        if payload.value_decimal is None:
            raise ValueError(f"Attribute '{definition.code}' requires value_decimal.")
        if "min" in rules and payload.value_decimal < Decimal(str(rules["min"])):
            raise ValueError(f"Attribute '{definition.code}' is below minimum.")
        if "max" in rules and payload.value_decimal > Decimal(str(rules["max"])):
            raise ValueError(f"Attribute '{definition.code}' exceeds maximum.")
    elif dtype == "boolean":
        if payload.value_boolean is None:
            raise ValueError(f"Attribute '{definition.code}' requires value_boolean.")
    elif dtype == "enum":
        allowed = definition.allowed_options or []
        if payload.value_enum is None or payload.value_enum not in allowed:
            raise ValueError(f"Attribute '{definition.code}' value is not in allowed_options.")
    elif dtype == "multi_enum":
        allowed = set(definition.allowed_options or [])
        if not payload.value_multi_enum:
            raise ValueError(f"Attribute '{definition.code}' requires non-empty value_multi_enum.")
        if len(payload.value_multi_enum) != len(set(payload.value_multi_enum)):
            raise ValueError(f"Attribute '{definition.code}' contains duplicate options.")
        if any(opt not in allowed for opt in payload.value_multi_enum):
            raise ValueError(f"Attribute '{definition.code}' contains disallowed options.")


# ---------------------------------------------------------------------------
# 8. Style & Room Compatibility Associations (Reuses Existing Taxonomies)
# ---------------------------------------------------------------------------
class ProductStyleAssociation(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    product_id: UUID
    style_id: UUID
    source_type: AssociationSourceType = "manual_curated"


class ProductRoomTypeAssociation(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    product_id: UUID
    room_type: RoomType
    source_type: AssociationSourceType = "manual_curated"


# ---------------------------------------------------------------------------
# 9. Retailer Offers & Pricing
# ---------------------------------------------------------------------------
class FurnitureRetailerOfferRecord(BaseModel):
    model_config = ConfigDict(frozen=True)

    id: UUID
    variant_id: UUID
    retailer_id: UUID
    external_product_identifier: str
    product_url: SafeHttpsUrl
    currency: CurrencyCode = DEFAULT_DISPLAY_CURRENCY
    current_price: MoneyAmount = None
    reference_price: MoneyAmount = None
    reference_price_type: ReferencePriceType | None = None
    tax_included: bool | None = None
    delivery_included: bool | None = None
    installation_included: bool | None = None
    availability_status: AvailabilityStatus = "unknown"
    offer_status: OfferStatus = "inactive"
    price_observed_at: datetime | None = None
    availability_observed_at: datetime | None = None
    price_source_reference: str | None = Field(default=None, max_length=512)
    availability_source_reference: str | None = Field(default=None, max_length=512)
    last_verified_at: datetime | None = None
    created_at: datetime
    updated_at: datetime

    @field_validator("external_product_identifier", mode="before")
    @classmethod
    def _v_ext_id(cls, v: Any) -> str:
        return _validate_clean_text(v, field_name="External product identifier", min_len=1, max_len=200)

    @model_validator(mode="after")
    def _v_offer_invariants(self) -> FurnitureRetailerOfferRecord:
        if self.current_price is not None and self.price_observed_at is None:
            raise ValueError("current_price requires price_observed_at.")
        if self.reference_price_type is not None and self.reference_price is None:
            raise ValueError("reference_price_type requires reference_price.")
        return self


class FurnitureRetailerOfferAdminCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    variant_id: UUID
    retailer_id: UUID
    external_product_identifier: str
    product_url: SafeHttpsUrl
    currency: CurrencyCode = DEFAULT_DISPLAY_CURRENCY
    current_price: MoneyAmount = None
    reference_price: MoneyAmount = None
    reference_price_type: ReferencePriceType | None = None
    tax_included: bool | None = None
    delivery_included: bool | None = None
    installation_included: bool | None = None
    availability_status: AvailabilityStatus = "unknown"
    offer_status: OfferStatus = "inactive"
    price_observed_at: datetime | None = None
    availability_observed_at: datetime | None = None
    price_source_reference: str | None = Field(default=None, max_length=512)
    availability_source_reference: str | None = Field(default=None, max_length=512)

    @field_validator("external_product_identifier", mode="before")
    @classmethod
    def _v_ext_id(cls, v: Any) -> str:
        return _validate_clean_text(v, field_name="External product identifier", min_len=1, max_len=200)

    @model_validator(mode="after")
    def _v_offer_invariants(self) -> FurnitureRetailerOfferAdminCreate:
        if self.current_price is not None and self.price_observed_at is None:
            raise ValueError("current_price requires price_observed_at.")
        if self.reference_price_type is not None and self.reference_price is None:
            raise ValueError("reference_price_type requires reference_price.")
        return self


class PublicFurnitureOfferResponse(BaseModel):
    """Public offer representation: omits internal merchant IDs & provenance sources."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    id: UUID
    variant_id: UUID
    retailer_id: UUID
    product_url: SafeHttpsUrl
    currency: CurrencyCode
    current_price: MoneyAmount = None
    reference_price: MoneyAmount = None
    reference_price_type: ReferencePriceType | None = None
    tax_included: bool | None = None
    delivery_included: bool | None = None
    installation_included: bool | None = None
    availability_status: AvailabilityStatus
    price_observed_at: datetime | None = None
    availability_observed_at: datetime | None = None
    is_price_stale: bool
    is_availability_stale: bool
