"""Typed Pydantic v2 contracts for Furniture Product & Variant Management (PART 13.5).

Follows authoritative PART 13.1 schema limits:
  - Product name: 2..180, slug: 2..120, short_description: <= 320,
    description: <= 5000, manufacturer_model_number: 1..120.
  - Variant SKU: 2..100, variant_name: 1..180, color_hex: #RRGGBB,
    dimensions: 1..50000 mm (NULL = unknown, never 0), weight: 1..5000000 g.
"""

from __future__ import annotations

from datetime import datetime
import re
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.schemas.catalogue import PublicationStatus
from app.schemas.rooms import RoomType

PUBLICATION_POLICY_VERSION = "pub-policy-v1.0.0"

PRODUCT_NAME_MIN_LEN = 2
PRODUCT_NAME_MAX_LEN = 180
PRODUCT_SLUG_MIN_LEN = 2
PRODUCT_SLUG_MAX_LEN = 120
PRODUCT_SHORT_DESC_MAX_LEN = 320
PRODUCT_DESC_MAX_LEN = 5000
PRODUCT_MODEL_MAX_LEN = 120

VARIANT_NAME_MAX_LEN = 180
VARIANT_SKU_MAX_LEN = 100
MAX_DIMENSION_MM = 50_000
MAX_WEIGHT_GRAMS = 5_000_000

ProductSortField = Literal["updated_at", "created_at", "name", "published_at"]
SortOrder = Literal["asc", "desc"]

_SLUG_RE = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")
_NON_ALNUM_RE = re.compile(r"[^a-z0-9]+")
_SKU_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:/-]{1,99}$")
_HEX_RE = re.compile(r"^#[0-9A-Fa-f]{6}$")
_CNTRL_RE = re.compile(r"[\x00-\x1f\x7f]")


def normalize_product_slug(raw: str) -> str:
    """Deterministically converts an ASCII product name into lowercase kebab-case."""
    if not isinstance(raw, str):
        raise ValueError("Slug source must be a string.")
    slug = re.sub(r"-{2,}", "-", _NON_ALNUM_RE.sub("-", raw.strip().lower()).strip("-"))
    if len(slug) < PRODUCT_SLUG_MIN_LEN or len(slug) > PRODUCT_SLUG_MAX_LEN or not _SLUG_RE.match(slug):
        raise ValueError(
            "Provide an ASCII lowercase kebab-case slug (2..120 chars, e.g. 'nordic-comfort-sofa')."
        )
    return slug


def normalize_sku(raw: str) -> str:
    """Normalizes SKU by trimming and uppercasing ASCII letters while preserving separators."""
    if not isinstance(raw, str):
        raise ValueError("SKU must be a string.")
    cleaned = raw.strip().upper()
    if len(cleaned) < 2 or len(cleaned) > VARIANT_SKU_MAX_LEN or not _SKU_RE.match(cleaned):
        raise ValueError("SKU must be 2..100 characters matching [A-Za-z0-9._:/-].")
    return cleaned


def _clean_required_text(value: Any, *, field_name: str, min_len: int, max_len: int) -> str:
    if not isinstance(value, str):
        raise ValueError(f"{field_name} must be a string.")
    if _CNTRL_RE.search(value):
        raise ValueError(f"{field_name} contains invalid control characters.")
    cleaned = value.strip()
    if len(cleaned) < min_len or len(cleaned) > max_len:
        raise ValueError(f"{field_name} must be between {min_len} and {max_len} characters.")
    return cleaned


def _clean_optional_text(value: Any, *, field_name: str, max_len: int) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise ValueError(f"{field_name} must be a string.")
    if "\x00" in value:
        raise ValueError(f"{field_name} contains invalid NUL characters.")
    if len(value) > max_len:
        raise ValueError(f"{field_name} must not exceed {max_len} characters.")
    cleaned = value.strip()
    return cleaned if cleaned else None


def _clean_slug_strict(value: Any) -> str:
    if not isinstance(value, str):
        raise ValueError("Slug must be a string.")
    cleaned = value.strip()
    if len(cleaned) < PRODUCT_SLUG_MIN_LEN or len(cleaned) > PRODUCT_SLUG_MAX_LEN or not _SLUG_RE.match(cleaned):
        raise ValueError("Slug must be lowercase kebab-case (2..120 ASCII chars).")
    return cleaned


# ---------------------------------------------------------------------------
# Request Contracts (`extra="forbid"`)
# ---------------------------------------------------------------------------
class ProductCreateRequest(BaseModel):
    """Creates a draft canonical product (cannot bypass publication workflow)."""

    model_config = ConfigDict(extra="forbid")

    name: str
    slug: str | None = None
    category_id: UUID
    brand_id: UUID | None = None
    short_description: str | None = None
    description: str | None = None
    manufacturer_model_number: str | None = None

    @field_validator("name", mode="before")
    @classmethod
    def _v_name(cls, v: Any) -> str:
        return _clean_required_text(v, field_name="Product name", min_len=PRODUCT_NAME_MIN_LEN, max_len=PRODUCT_NAME_MAX_LEN)

    @field_validator("slug", mode="before")
    @classmethod
    def _v_slug(cls, v: Any) -> str | None:
        if v is None:
            return None
        return _clean_slug_strict(v)

    @field_validator("short_description", mode="before")
    @classmethod
    def _v_short(cls, v: Any) -> str | None:
        return _clean_optional_text(v, field_name="Short description", max_len=PRODUCT_SHORT_DESC_MAX_LEN)

    @field_validator("description", mode="before")
    @classmethod
    def _v_desc(cls, v: Any) -> str | None:
        return _clean_optional_text(v, field_name="Description", max_len=PRODUCT_DESC_MAX_LEN)

    @field_validator("manufacturer_model_number", mode="before")
    @classmethod
    def _v_model(cls, v: Any) -> str | None:
        if v is None:
            return None
        return _clean_required_text(v, field_name="Manufacturer model number", min_len=1, max_len=PRODUCT_MODEL_MAX_LEN)

    @model_validator(mode="after")
    def _derive_slug(self) -> ProductCreateRequest:
        if self.slug is None:
            object.__setattr__(self, "slug", normalize_product_slug(self.name))
        return self


class ProductUpdateRequest(BaseModel):
    """Partial PATCH distinguishing omitted fields from explicit `null` via `model_fields_set`."""

    model_config = ConfigDict(extra="forbid")

    expected_updated_at: datetime | None = None
    name: str | None = None
    slug: str | None = None
    category_id: UUID | None = None
    brand_id: UUID | None = None
    short_description: str | None = None
    description: str | None = None
    manufacturer_model_number: str | None = None

    @field_validator("name", mode="before")
    @classmethod
    def _v_name(cls, v: Any) -> str | None:
        if v is None:
            raise ValueError("Product name cannot be null.")
        return _clean_required_text(v, field_name="Product name", min_len=PRODUCT_NAME_MIN_LEN, max_len=PRODUCT_NAME_MAX_LEN)

    @field_validator("slug", mode="before")
    @classmethod
    def _v_slug(cls, v: Any) -> str | None:
        if v is None:
            raise ValueError("Product slug cannot be null.")
        return _clean_slug_strict(v)

    @field_validator("category_id", mode="before")
    @classmethod
    def _v_cat(cls, v: Any) -> Any:
        if v is None:
            raise ValueError("category_id cannot be null.")
        return v

    @field_validator("short_description", mode="before")
    @classmethod
    def _v_short(cls, v: Any) -> str | None:
        return _clean_optional_text(v, field_name="Short description", max_len=PRODUCT_SHORT_DESC_MAX_LEN)

    @field_validator("description", mode="before")
    @classmethod
    def _v_desc(cls, v: Any) -> str | None:
        return _clean_optional_text(v, field_name="Description", max_len=PRODUCT_DESC_MAX_LEN)

    @field_validator("manufacturer_model_number", mode="before")
    @classmethod
    def _v_model(cls, v: Any) -> str | None:
        if v is None:
            return None
        return _clean_required_text(v, field_name="Manufacturer model number", min_len=1, max_len=PRODUCT_MODEL_MAX_LEN)


class ProductLifecycleRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expected_updated_at: datetime | None = None
    reason: str | None = Field(default=None, max_length=400)


class ProductClassificationsRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    style_ids: list[UUID] = Field(default_factory=list, max_length=50)
    room_types: list[RoomType] = Field(default_factory=list, max_length=8)

    @field_validator("style_ids")
    @classmethod
    def _dedup_styles(cls, v: list[UUID]) -> list[UUID]:
        return list(dict.fromkeys(v))

    @field_validator("room_types")
    @classmethod
    def _dedup_rooms(cls, v: list[RoomType]) -> list[RoomType]:
        return list(dict.fromkeys(v))


class VariantCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    sku: str
    variant_name: str
    is_default: bool = False
    manufacturer_variant_identifier: str | None = None
    color_name: str | None = None
    color_hex: str | None = None
    width_mm: int | None = Field(default=None, strict=True, ge=1, le=MAX_DIMENSION_MM)
    depth_mm: int | None = Field(default=None, strict=True, ge=1, le=MAX_DIMENSION_MM)
    height_mm: int | None = Field(default=None, strict=True, ge=1, le=MAX_DIMENSION_MM)
    weight_grams: int | None = Field(default=None, strict=True, ge=1, le=MAX_WEIGHT_GRAMS)
    is_active: bool = True

    @field_validator("sku", mode="before")
    @classmethod
    def _v_sku(cls, v: Any) -> str:
        return normalize_sku(v)

    @field_validator("variant_name", mode="before")
    @classmethod
    def _v_name(cls, v: Any) -> str:
        return _clean_required_text(v, field_name="Variant name", min_len=1, max_len=VARIANT_NAME_MAX_LEN)

    @field_validator("manufacturer_variant_identifier", mode="before")
    @classmethod
    def _v_mfg(cls, v: Any) -> str | None:
        if v is None:
            return None
        return _clean_required_text(v, field_name="Manufacturer variant identifier", min_len=1, max_len=120)

    @field_validator("color_name", mode="before")
    @classmethod
    def _v_color_name(cls, v: Any) -> str | None:
        if v is None:
            return None
        return _clean_required_text(v, field_name="Color name", min_len=1, max_len=80)

    @field_validator("color_hex", mode="before")
    @classmethod
    def _v_hex(cls, v: Any) -> str | None:
        if v is None:
            return None
        if not isinstance(v, str) or not _HEX_RE.match(v.strip()):
            raise ValueError("color_hex must be #RRGGBB.")
        return v.strip().upper()


class VariantUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expected_updated_at: datetime | None = None
    sku: str | None = None
    variant_name: str | None = None
    is_default: bool | None = None
    manufacturer_variant_identifier: str | None = None
    color_name: str | None = None
    color_hex: str | None = None
    width_mm: int | None = Field(default=None, strict=True, ge=1, le=MAX_DIMENSION_MM)
    depth_mm: int | None = Field(default=None, strict=True, ge=1, le=MAX_DIMENSION_MM)
    height_mm: int | None = Field(default=None, strict=True, ge=1, le=MAX_DIMENSION_MM)
    weight_grams: int | None = Field(default=None, strict=True, ge=1, le=MAX_WEIGHT_GRAMS)
    is_active: bool | None = None

    @field_validator("sku", mode="before")
    @classmethod
    def _v_sku(cls, v: Any) -> str | None:
        if v is None:
            raise ValueError("SKU cannot be null.")
        return normalize_sku(v)

    @field_validator("variant_name", mode="before")
    @classmethod
    def _v_name(cls, v: Any) -> str | None:
        if v is None:
            raise ValueError("Variant name cannot be null.")
        return _clean_required_text(v, field_name="Variant name", min_len=1, max_len=VARIANT_NAME_MAX_LEN)

    @field_validator("is_default", "is_active", mode="before")
    @classmethod
    def _v_bool_not_null(cls, v: Any) -> Any:
        if v is None:
            raise ValueError("Boolean flag cannot be null.")
        return v

    @field_validator("manufacturer_variant_identifier", mode="before")
    @classmethod
    def _v_mfg(cls, v: Any) -> str | None:
        if v is None:
            return None
        return _clean_required_text(v, field_name="Manufacturer variant identifier", min_len=1, max_len=120)

    @field_validator("color_name", mode="before")
    @classmethod
    def _v_color_name(cls, v: Any) -> str | None:
        if v is None:
            return None
        return _clean_required_text(v, field_name="Color name", min_len=1, max_len=80)

    @field_validator("color_hex", mode="before")
    @classmethod
    def _v_hex(cls, v: Any) -> str | None:
        if v is None:
            return None
        if not isinstance(v, str) or not _HEX_RE.match(v.strip()):
            raise ValueError("color_hex must be #RRGGBB.")
        return v.strip().upper()


# ---------------------------------------------------------------------------
# Response Contracts
# ---------------------------------------------------------------------------
class ReadinessIssue(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    code: str
    message: str


class PublicationReadinessResponse(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    is_ready: bool
    blocking_issues: list[ReadinessIssue] = Field(default_factory=list)
    warnings: list[ReadinessIssue] = Field(default_factory=list)
    validation_policy_version: str = PUBLICATION_POLICY_VERSION


class VariantResponse(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    id: UUID
    product_id: UUID
    sku: str
    variant_name: str
    is_default: bool
    manufacturer_variant_identifier: str | None = None
    color_name: str | None = None
    color_hex: str | None = None
    width_mm: int | None = None
    depth_mm: int | None = None
    height_mm: int | None = None
    weight_grams: int | None = None
    is_active: bool
    created_at: datetime
    updated_at: datetime


class StyleOption(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    id: UUID
    slug: str
    name: str
    category: str


class BrandOption(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    id: UUID
    slug: str
    name: str


class CategoryOption(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    id: UUID
    slug: str
    name: str
    parent_id: UUID | None = None
    is_active: bool


class ProductLookupOptionsResponse(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    categories: list[CategoryOption]
    brands: list[BrandOption]
    styles: list[StyleOption]
    room_types: list[str]


class ProductStatsResponse(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    total_products: int = Field(ge=0)
    draft_products: int = Field(ge=0)
    published_products: int = Field(ge=0)
    archived_products: int = Field(ge=0)


class ProductSummaryResponse(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    id: UUID
    name: str
    slug: str
    category_id: UUID
    category_name: str
    brand_id: UUID | None = None
    brand_name: str | None = None
    manufacturer_model_number: str | None = None
    publication_status: PublicationStatus
    variant_count: int = Field(ge=0)
    active_variant_count: int = Field(ge=0)
    primary_image_path: str | None = None
    primary_image_alt: str | None = None
    style_ids: list[UUID] = Field(default_factory=list)
    room_types: list[str] = Field(default_factory=list)
    published_at: datetime | None = None
    archived_at: datetime | None = None
    created_at: datetime
    updated_at: datetime


class ProductDetailResponse(ProductSummaryResponse):
    short_description: str | None = None
    description: str | None = None
    variants: list[VariantResponse] = Field(default_factory=list)
    media_count: int = Field(ge=0)
    attribute_count: int = Field(ge=0)
    active_offer_count: int = Field(ge=0)
    readiness: PublicationReadinessResponse


class ProductListResponse(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    items: list[ProductSummaryResponse]
    total: int = Field(ge=0)
    page: int = Field(ge=1)
    limit: int = Field(ge=1, le=100)
    total_pages: int = Field(ge=0)
    stats: ProductStatsResponse
