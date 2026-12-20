"""Typed Pydantic v2 contracts for Product, Variant & Category Media Management (PART 13.6).

Strictly separates:
  - Internal administrative metadata (`AdminProductImageResponse`, `CategoryImageResponse`,
    `MediaLibraryItemResponse`)
  - Restricted public delivery contracts (`PublicProductImageDeliveryItem`,
    `PublicCategoryImageDeliveryResponse`) which NEVER expose `storage_path`,
    `rights_status`, `source_reference`, `license_reference`, `usage_restrictions`,
    `content_sha256`, or `uploaded_by`.
"""

from __future__ import annotations

from datetime import datetime
import re
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.schemas.catalogue import ImageRightsStatus, ImageRole

MediaStatus = Literal["ready", "unavailable", "deleted"]
MediaEntityType = Literal["product", "category"]

CATALOGUE_MEDIA_BUCKET = "catalogue-media"
CATALOGUE_IMAGE_MAX_BYTES = 15 * 1024 * 1024  # 15 MB
CATALOGUE_IMAGE_MIN_DIM = 256
CATALOGUE_IMAGE_MAX_DIM = 8192
CATALOGUE_IMAGE_MAX_PIXELS = 32_000_000
PRODUCT_GALLERY_LIMIT = 12
VARIANT_GALLERY_LIMIT = 6
CATALOGUE_SIGNED_URL_TTL_SECONDS = 300

APPROVAL_RIGHTS_STATUSES: frozenset[str] = frozenset(
    {"licensed", "manufacturer_authorized", "owned"}
)

_CNTRL_RE = re.compile(r"[\x00-\x1f\x7f]")


def _clean_alt_text(value: Any) -> str:
    if not isinstance(value, str):
        raise ValueError("Alternative text must be a string.")
    if _CNTRL_RE.search(value):
        raise ValueError("Alternative text contains invalid control characters.")
    cleaned = value.strip()
    if len(cleaned) < 2 or len(cleaned) > 280:
        raise ValueError("Alternative text must be between 2 and 280 characters.")
    return cleaned


def _clean_opt_text(value: Any, *, max_len: int, field_name: str) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise ValueError(f"{field_name} must be a string.")
    if _CNTRL_RE.search(value):
        raise ValueError(f"{field_name} contains invalid control characters.")
    cleaned = value.strip()
    if len(cleaned) > max_len:
        raise ValueError(f"{field_name} must not exceed {max_len} characters.")
    return cleaned if cleaned else None


# ---------------------------------------------------------------------------
# Request Contracts (`extra="forbid"`)
# ---------------------------------------------------------------------------
class ProductImageUpdateRequest(BaseModel):
    """Partial update for product media metadata & rights revocation (approval stays disabled)."""

    model_config = ConfigDict(extra="forbid")

    expected_updated_at: datetime | None = None
    alt_text: str | None = None
    image_role: ImageRole | None = None
    variant_id: UUID | None = None
    source_reference: str | None = None
    source_attribution: str | None = None
    license_reference: str | None = None
    usage_restrictions: str | None = None
    rights_status: ImageRightsStatus | None = None

    @field_validator("alt_text", mode="before")
    @classmethod
    def _v_alt(cls, v: Any) -> str | None:
        if v is None:
            raise ValueError("Alternative text cannot be null.")
        return _clean_alt_text(v)

    @field_validator("image_role", mode="before")
    @classmethod
    def _v_role(cls, v: Any) -> Any:
        if v is None:
            raise ValueError("Image role cannot be null.")
        return v

    @field_validator("source_reference", mode="before")
    @classmethod
    def _v_src_ref(cls, v: Any) -> str | None:
        return _clean_opt_text(v, max_len=512, field_name="Source reference")

    @field_validator("source_attribution", mode="before")
    @classmethod
    def _v_attr(cls, v: Any) -> str | None:
        return _clean_opt_text(v, max_len=280, field_name="Source attribution")

    @field_validator("license_reference", mode="before")
    @classmethod
    def _v_lic(cls, v: Any) -> str | None:
        return _clean_opt_text(v, max_len=280, field_name="License reference")

    @field_validator("usage_restrictions", mode="before")
    @classmethod
    def _v_restr(cls, v: Any) -> str | None:
        return _clean_opt_text(v, max_len=512, field_name="Usage restrictions")


class ProductImageReorderRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    variant_id: UUID | None = None
    ordered_ids: list[UUID] = Field(min_length=1, max_length=12)

    @field_validator("ordered_ids")
    @classmethod
    def _v_unique(cls, v: list[UUID]) -> list[UUID]:
        if len(v) != len(set(v)):
            raise ValueError("Duplicate image IDs are not allowed in reorder list.")
        return v


# ---------------------------------------------------------------------------
# Administrative Response Contracts
# ---------------------------------------------------------------------------
class AdminProductImageResponse(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    id: UUID
    product_id: UUID
    variant_id: UUID | None = None
    revision_id: UUID | None = None
    storage_path: str
    thumbnail_path: str | None = None
    card_path: str | None = None
    detail_path: str | None = None
    alt_text: str
    image_role: ImageRole
    sort_order: int = Field(ge=0)
    width: int | None = None
    height: int | None = None
    size_bytes: int | None = None
    content_type: str | None = None
    content_sha256: str | None = None
    rights_status: ImageRightsStatus
    source_reference: str | None = None
    source_attribution: str | None = None
    license_reference: str | None = None
    usage_restrictions: str | None = None
    rights_verified_at: datetime | None = None
    is_public_eligible: bool
    media_status: MediaStatus = "ready"
    uploaded_by: UUID | None = None
    preview_url: str | None = None
    thumbnail_url: str | None = None
    expires_in: int | None = None
    created_at: datetime
    updated_at: datetime


class ProductImageUploadItemResult(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    filename: str
    status: Literal["succeeded", "failed"]
    image: AdminProductImageResponse | None = None
    error_code: str | None = None
    error_message: str | None = None


class ProductImageUploadBatchResponse(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    succeeded_count: int = Field(ge=0)
    failed_count: int = Field(ge=0)
    results: list[ProductImageUploadItemResult]


class CategoryImageResponse(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    category_id: UUID
    has_image: bool
    media_id: UUID | None = None
    revision_id: UUID | None = None
    image_path: str | None = None
    thumbnail_path: str | None = None
    alt_text: str | None = None
    width: int | None = None
    height: int | None = None
    size_bytes: int | None = None
    content_type: str | None = None
    content_sha256: str | None = None
    rights_status: ImageRightsStatus = "pending_verification"
    source_reference: str | None = None
    source_attribution: str | None = None
    license_reference: str | None = None
    usage_restrictions: str | None = None
    is_public_eligible: bool = False
    media_status: Literal["ready", "unavailable"] = "unavailable"
    preview_url: str | None = None
    thumbnail_url: str | None = None
    expires_in: int | None = None
    updated_at: datetime | None = None


class MediaLibraryItemResponse(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    id: UUID
    entity_type: MediaEntityType
    entity_id: UUID
    entity_name: str
    product_id: UUID | None = None
    variant_id: UUID | None = None
    image_role: str | None = None
    alt_text: str | None = None
    width: int | None = None
    height: int | None = None
    size_bytes: int | None = None
    rights_status: ImageRightsStatus
    is_public_eligible: bool
    media_status: str
    thumbnail_url: str | None = None
    preview_url: str | None = None
    expires_in: int | None = None
    updated_at: datetime


class MediaLibraryListResponse(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    items: list[MediaLibraryItemResponse]
    total: int = Field(ge=0)
    page: int = Field(ge=1)
    limit: int = Field(ge=1, le=100)
    total_pages: int = Field(ge=0)


# ---------------------------------------------------------------------------
# Restricted Public Delivery Contracts (Zero Internal Paths / Rights / Uploader)
# ---------------------------------------------------------------------------
class PublicProductImageDeliveryItem(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    id: UUID
    product_id: UUID
    variant_id: UUID | None = None
    alt_text: str
    image_role: ImageRole
    sort_order: int = Field(ge=0)
    width: int | None = None
    height: int | None = None
    content_type: Literal["image/webp"] = "image/webp"
    thumbnail_url: str | None = None
    card_url: str | None = None
    detail_url: str | None = None
    full_url: str
    expires_in: int = Field(ge=1)


class PublicProductImagesDeliveryResponse(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    product_id: UUID
    items: list[PublicProductImageDeliveryItem]
    fallback_notice: str | None = None
    cache_policy: str = "private, no-store (short-lived signed URLs)"


class PublicCategoryImageDeliveryResponse(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    category_id: UUID
    alt_text: str
    width: int | None = None
    height: int | None = None
    content_type: Literal["image/webp"] = "image/webp"
    thumbnail_url: str | None = None
    card_url: str | None = None
    full_url: str
    expires_in: int = Field(ge=1)
