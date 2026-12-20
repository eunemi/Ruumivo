"""Typed Pydantic v2 contracts for Brand & Retailer Management (PART 13.8)."""

from __future__ import annotations

from datetime import datetime
import re
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.schemas.catalogue import SafeHttpsUrl
from app.services.retailer_urls import normalize_retailer_hostname

_SLUG_RE = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")
_COUNTRY_RE = re.compile(r"^[A-Z]{2}$")
_CNTRL_RE = re.compile(r"[\x00-\x1f\x7f]")

LOGO_MAX_BYTES = 5 * 1024 * 1024  # 5 MB
LOGO_MAX_DIMENSION = 1024

BrandVerificationStatus = Literal["unverified", "verified", "disputed"]
RetailerVerificationStatus = Literal["unverified", "pending_review", "verified", "rejected"]
DomainVerificationStatus = Literal["pending_review", "verified", "rejected", "revoked"]


def normalize_slug(raw: str) -> str:
    slug = re.sub(r"-{2,}", "-", re.sub(r"[^a-z0-9]+", "-", raw.strip().lower()).strip("-"))
    if len(slug) < 2 or len(slug) > 80 or not _SLUG_RE.match(slug):
        raise ValueError("Provide an ASCII lowercase kebab-case slug (2..80 chars).")
    return slug


def _clean_name(v: Any) -> str:
    if not isinstance(v, str) or _CNTRL_RE.search(v) or not (2 <= len(v.strip()) <= 120):
        raise ValueError("Name must be 2..120 characters.")
    return v.strip()


def _clean_country(v: Any) -> str | None:
    if v is None:
        return None
    if not isinstance(v, str):
        raise ValueError("Country code must be an ISO 3166-1 alpha-2 string.")
    c = v.strip().upper()
    if not c:
        return None
    if not _COUNTRY_RE.match(c):
        raise ValueError("Country code must be a 2-letter uppercase ISO 3166-1 alpha-2 code.")
    return c


class BrandCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str
    slug: str | None = None
    description: str | None = Field(default=None, max_length=2000)
    website_url: SafeHttpsUrl | None = None
    country_code: str | None = None
    source_reference: str | None = Field(default=None, max_length=512)

    @field_validator("name", mode="before")
    @classmethod
    def _v_name(cls, v: Any) -> str:
        return _clean_name(v)

    @field_validator("slug", mode="before")
    @classmethod
    def _v_slug(cls, v: Any) -> str | None:
        return None if v is None else normalize_slug(str(v))

    @field_validator("country_code", mode="before")
    @classmethod
    def _v_cc(cls, v: Any) -> str | None:
        return _clean_country(v)

    def model_post_init(self, __context: Any) -> None:
        if self.slug is None:
            object.__setattr__(self, "slug", normalize_slug(self.name))


class BrandUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expected_updated_at: datetime | None = None
    name: str | None = None
    slug: str | None = None
    description: str | None = Field(default=None, max_length=2000)
    website_url: SafeHttpsUrl | None = None
    country_code: str | None = None
    source_reference: str | None = Field(default=None, max_length=512)

    @field_validator("name", mode="before")
    @classmethod
    def _v_name(cls, v: Any) -> str | None:
        return None if v is None else _clean_name(v)

    @field_validator("slug", mode="before")
    @classmethod
    def _v_slug(cls, v: Any) -> str | None:
        return None if v is None else normalize_slug(str(v))

    @field_validator("country_code", mode="before")
    @classmethod
    def _v_cc(cls, v: Any) -> str | None:
        return _clean_country(v)


class BrandResponse(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    id: UUID
    name: str
    slug: str
    description: str | None = None
    logo_path: str | None = None
    logo_url: str | None = None
    website_url: str | None = None
    country_code: str | None = None
    verification_status: BrandVerificationStatus = "unverified"
    source_reference: str | None = None
    is_active: bool
    product_count: int = Field(default=0, ge=0)
    created_at: datetime
    updated_at: datetime


class BrandListResponse(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    items: list[BrandResponse]
    total: int = Field(ge=0)
    page: int = Field(ge=1)
    limit: int = Field(ge=1, le=100)
    total_pages: int = Field(ge=0)


class RetailerCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str
    slug: str | None = None
    description: str | None = Field(default=None, max_length=2000)
    website_url: SafeHttpsUrl | None = None
    country_code: str | None = None
    source_reference: str | None = Field(default=None, max_length=512)

    @field_validator("name", mode="before")
    @classmethod
    def _v_name(cls, v: Any) -> str:
        return _clean_name(v)

    @field_validator("slug", mode="before")
    @classmethod
    def _v_slug(cls, v: Any) -> str | None:
        return None if v is None else normalize_slug(str(v))

    @field_validator("country_code", mode="before")
    @classmethod
    def _v_cc(cls, v: Any) -> str | None:
        return _clean_country(v)

    def model_post_init(self, __context: Any) -> None:
        if self.slug is None:
            object.__setattr__(self, "slug", normalize_slug(self.name))


class RetailerUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expected_updated_at: datetime | None = None
    name: str | None = None
    slug: str | None = None
    description: str | None = Field(default=None, max_length=2000)
    website_url: SafeHttpsUrl | None = None
    country_code: str | None = None
    source_reference: str | None = Field(default=None, max_length=512)

    @field_validator("name", mode="before")
    @classmethod
    def _v_name(cls, v: Any) -> str | None:
        return None if v is None else _clean_name(v)

    @field_validator("slug", mode="before")
    @classmethod
    def _v_slug(cls, v: Any) -> str | None:
        return None if v is None else normalize_slug(str(v))

    @field_validator("country_code", mode="before")
    @classmethod
    def _v_cc(cls, v: Any) -> str | None:
        return _clean_country(v)


class RetailerDomainCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    hostname: str
    allow_subdomains: bool = False
    verification_reference: str | None = Field(default=None, max_length=512)

    @field_validator("hostname", mode="before")
    @classmethod
    def _v_host(cls, v: Any) -> str:
        return normalize_retailer_hostname(str(v))


class RetailerDomainUpdateRequest(BaseModel):
    """Domain approval stays disabled fail-closed; revocation is allowed."""

    model_config = ConfigDict(extra="forbid")

    action: Literal["revoke", "approve"]


class RetailerDomainResponse(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    id: UUID
    retailer_id: UUID
    hostname: str
    allow_subdomains: bool
    verification_status: DomainVerificationStatus
    verification_reference: str | None = None
    verified_at: datetime | None = None
    is_active: bool
    created_at: datetime
    updated_at: datetime


class RetailerResponse(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    id: UUID
    name: str
    slug: str
    description: str | None = None
    logo_path: str | None = None
    logo_url: str | None = None
    website_url: str | None = None
    country_code: str | None = None
    verification_status: RetailerVerificationStatus = "unverified"
    source_reference: str | None = None
    is_active: bool
    approved_domain_count: int = Field(default=0, ge=0)
    offer_count: int = Field(default=0, ge=0)
    eligible_offer_count: int = Field(default=0, ge=0)
    created_at: datetime
    updated_at: datetime


class RetailerListResponse(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    items: list[RetailerResponse]
    total: int = Field(ge=0)
    page: int = Field(ge=1)
    limit: int = Field(ge=1, le=100)
    total_pages: int = Field(ge=0)


class LifecycleBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expected_updated_at: datetime | None = None
