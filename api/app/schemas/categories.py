"""Typed Pydantic v2 contracts for Furniture Category & Subcategory Management (PART 13.4).

Follows existing PART 13.1 database constraints (`name` 2..100, `slug` 2..80,
`description` <= 1000, `sort_order >= 0`, max hierarchy depth = 3).
"""

from __future__ import annotations

from datetime import datetime
import re
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

MAX_CATEGORY_DEPTH = 3
CATEGORY_NAME_MIN_LENGTH = 2
CATEGORY_NAME_MAX_LENGTH = 100
CATEGORY_SLUG_MIN_LENGTH = 2
CATEGORY_SLUG_MAX_LENGTH = 80
CATEGORY_DESCRIPTION_MAX_LENGTH = 1000

CategorySortField = Literal["sort_order", "name", "created_at", "updated_at"]
SortOrder = Literal["asc", "desc"]

_SLUG_RE = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")
_NON_ALNUM_RE = re.compile(r"[^a-z0-9]+")
_CNTRL_RE = re.compile(r"[\x00-\x1f\x7f]")


def normalize_category_slug(raw: str) -> str:
    """Deterministically converts an ASCII category name or candidate slug to kebab-case.

    Non-Latin inputs that yield fewer than 2 ASCII alphanumeric characters fail explicitly
    so administrators supply an intentional URL-safe slug instead of empty/garbled output.
    """
    if not isinstance(raw, str):
        raise ValueError("Slug source must be a string.")
    slug = _NON_ALNUM_RE.sub("-", raw.strip().lower()).strip("-")
    slug = re.sub(r"-{2,}", "-", slug)
    if len(slug) < CATEGORY_SLUG_MIN_LENGTH or len(slug) > CATEGORY_SLUG_MAX_LENGTH or not _SLUG_RE.match(slug):
        raise ValueError(
            "Provide a URL-safe ASCII lowercase kebab-case slug (2..80 chars, e.g. 'sofas-and-seating')."
        )
    return slug


def _clean_category_name(value: Any) -> str:
    if not isinstance(value, str):
        raise ValueError("Category name must be a string.")
    if _CNTRL_RE.search(value):
        raise ValueError("Category name contains invalid control characters.")
    cleaned = value.strip()
    if len(cleaned) < CATEGORY_NAME_MIN_LENGTH or len(cleaned) > CATEGORY_NAME_MAX_LENGTH:
        raise ValueError(
            f"Category name must be between {CATEGORY_NAME_MIN_LENGTH} and {CATEGORY_NAME_MAX_LENGTH} characters."
        )
    return cleaned


def _clean_optional_description(value: Any) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise ValueError("Description must be a string.")
    if "\x00" in value:
        raise ValueError("Description contains invalid NUL characters.")
    if len(value) > CATEGORY_DESCRIPTION_MAX_LENGTH:
        raise ValueError(
            f"Description must not exceed {CATEGORY_DESCRIPTION_MAX_LENGTH} characters."
        )
    cleaned = value.strip()
    return cleaned if cleaned else None


def _clean_slug_strict(value: Any) -> str:
    if not isinstance(value, str):
        raise ValueError("Slug must be a string.")
    cleaned = value.strip()
    if (
        len(cleaned) < CATEGORY_SLUG_MIN_LENGTH
        or len(cleaned) > CATEGORY_SLUG_MAX_LENGTH
        or not _SLUG_RE.match(cleaned)
    ):
        raise ValueError(
            f"Slug must be lowercase kebab-case ({CATEGORY_SLUG_MIN_LENGTH}..{CATEGORY_SLUG_MAX_LENGTH} chars)."
        )
    return cleaned


class CategoryCreateRequest(BaseModel):
    """Admin category creation payload (rejects arbitrary IDs, timestamps, or image paths)."""

    model_config = ConfigDict(extra="forbid")

    name: str
    slug: str | None = None
    description: str | None = None
    parent_id: UUID | None = None
    sort_order: int = Field(default=0, strict=True, ge=0, le=1_000_000)
    is_active: bool = True

    @field_validator("name", mode="before")
    @classmethod
    def _v_name(cls, v: Any) -> str:
        return _clean_category_name(v)

    @field_validator("slug", mode="before")
    @classmethod
    def _v_slug(cls, v: Any) -> str | None:
        if v is None:
            return None
        return _clean_slug_strict(v)

    @field_validator("description", mode="before")
    @classmethod
    def _v_desc(cls, v: Any) -> str | None:
        return _clean_optional_description(v)

    @model_validator(mode="after")
    def _derive_slug_if_omitted(self) -> CategoryCreateRequest:
        if self.slug is None:
            object.__setattr__(self, "slug", normalize_category_slug(self.name))
        return self


class CategoryUpdateRequest(BaseModel):
    """PATCH semantics distinguishing omitted fields from explicit `null` via `model_fields_set`."""

    model_config = ConfigDict(extra="forbid")

    expected_updated_at: datetime | None = None
    name: str | None = None
    slug: str | None = None
    description: str | None = None
    parent_id: UUID | None = None
    sort_order: int | None = Field(default=None, strict=True, ge=0, le=1_000_000)
    is_active: bool | None = None

    @field_validator("name", mode="before")
    @classmethod
    def _v_name(cls, v: Any) -> str | None:
        if v is None:
            raise ValueError("Category name cannot be null.")
        return _clean_category_name(v)

    @field_validator("slug", mode="before")
    @classmethod
    def _v_slug(cls, v: Any) -> str | None:
        if v is None:
            raise ValueError("Category slug cannot be null.")
        return _clean_slug_strict(v)

    @field_validator("description", mode="before")
    @classmethod
    def _v_desc(cls, v: Any) -> str | None:
        return _clean_optional_description(v)

    @field_validator("sort_order", mode="before")
    @classmethod
    def _v_sort(cls, v: Any) -> int | None:
        if v is None:
            raise ValueError("sort_order cannot be null.")
        return v

    @field_validator("is_active", mode="before")
    @classmethod
    def _v_active(cls, v: Any) -> bool | None:
        if v is None:
            raise ValueError("is_active cannot be null.")
        return v


class CategoryLifecycleRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expected_updated_at: datetime | None = None
    reason: str | None = Field(default=None, max_length=400)


class CategoryReorderRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    parent_id: UUID | None = None
    ordered_ids: list[UUID] = Field(min_length=1, max_length=200)

    @field_validator("ordered_ids")
    @classmethod
    def _no_duplicates(cls, ids: list[UUID]) -> list[UUID]:
        if len(ids) != len(set(ids)):
            raise ValueError("ordered_ids must not contain duplicate category identifiers.")
        return ids


class CategoryStatsResponse(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    total_root_categories: int = Field(ge=0)
    total_subcategories: int = Field(ge=0)
    active_categories: int = Field(ge=0)
    inactive_categories: int = Field(ge=0)
    categories_with_products: int = Field(ge=0)
    categories_without_products: int = Field(ge=0)


class CategoryResponse(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    id: UUID
    parent_id: UUID | None = None
    parent_name: str | None = None
    name: str
    slug: str
    description: str | None = None
    image_path: str | None = None
    sort_order: int = Field(ge=0)
    is_active: bool
    effectively_active: bool
    depth: int = Field(ge=1, le=MAX_CATEGORY_DEPTH)
    direct_product_count: int = Field(ge=0)
    subtree_product_count: int = Field(ge=0)
    child_count: int = Field(ge=0)
    created_at: datetime
    updated_at: datetime


class CategoryTreeNode(CategoryResponse):
    children: list[CategoryTreeNode] = Field(default_factory=list)


class CategoryListResponse(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    items: list[CategoryResponse]
    total: int = Field(ge=0)
    page: int = Field(ge=1)
    limit: int = Field(ge=1, le=100)
    total_pages: int = Field(ge=0)
    stats: CategoryStatsResponse


class CategoryTreeResponse(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    roots: list[CategoryTreeNode]
    stats: CategoryStatsResponse


class CategoryLifecycleResponse(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    category: CategoryResponse
    affected_descendants: int = Field(ge=0)
    affected_products: int = Field(ge=0)


class CategoryReorderResponse(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    parent_id: UUID | None = None
    reordered_count: int = Field(ge=0)
