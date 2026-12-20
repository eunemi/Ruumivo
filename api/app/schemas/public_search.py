"""Strict read-only Pydantic v2 contracts for Product Details, Search & Facets (PART 13.10).

Strictly excludes internal administrative fields, private storage paths, sourcing
references, unapproved media, AI financial metadata, and fabricated ratings/reviews.
"""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.attributes_offers import (
    AvailabilityStatus,
    CurrencyPriceSummary,
    SupportedCurrency,
)
from app.schemas.catalogue import AttributeDataType, AttributeScope
from app.schemas.public_catalogue import (
    PublicAttributeSummary,
    PublicBrandRef,
    PublicCatalogueSort,
    PublicCategoryRef,
    PublicMediaAsset,
    PublicProductCard,
    PublicRetailerOfferSummary,
    PublicStyleRef,
)
from app.schemas.rooms import RoomType

SuggestionKind = Literal["product", "category", "brand", "style"]


class PublicProductVariantDetail(BaseModel):
    """Eligible active variant with variant-specific media, attributes & per-currency prices."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    id: UUID
    sku: str | None = None
    variant_name: str
    is_default: bool
    color_name: str | None = None
    color_hex: str | None = None
    width_mm: int | None = Field(default=None, gt=0)
    depth_mm: int | None = Field(default=None, gt=0)
    height_mm: int | None = Field(default=None, gt=0)
    weight_grams: int | None = Field(default=None, gt=0)
    images: list[PublicMediaAsset] = Field(default_factory=list)
    image_fallback_notice: str | None = None
    attributes: list[PublicAttributeSummary] = Field(default_factory=list)
    price_summaries: list[CurrencyPriceSummary] = Field(default_factory=list)
    is_purchasable: bool = False


class PublicProductVariantsResponse(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    product_id: UUID
    slug: str
    default_variant_id: UUID | None = None
    items: list[PublicProductVariantDetail] = Field(default_factory=list)


class PublicOfferComparisonItem(BaseModel):
    """Single eligible offer evaluated strictly within `(variant_id, currency)` scope."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    offer: PublicRetailerOfferSummary
    is_lowest_observed_for_variant_currency: bool = False
    comparison_scope_note: str | None = None


class PublicProductOffersResponse(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    product_id: UUID
    slug: str
    variant_id: UUID | None = None
    currency: SupportedCurrency | None = None
    items: list[PublicOfferComparisonItem] = Field(default_factory=list)
    external_checkout_disclosure: str = (
        "Purchases are completed directly on eligible external retailer websites. "
        "Observed prices and availability exclude unverified shipping, tax, or assembly charges."
    )


class PublicSpecificationGroup(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    group_key: str
    label: str
    items: list[PublicAttributeSummary] = Field(default_factory=list)


class PublicProductDetailResponse(BaseModel):
    """Complete public-safe Product Detail Page payload (`/furniture/product/[slug]`)."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    id: UUID
    slug: str
    name: str
    short_description: str | None = None
    description: str | None = None
    manufacturer_model_number: str | None = None
    category: PublicCategoryRef
    breadcrumbs: list[PublicCategoryRef] = Field(default_factory=list)
    brand: PublicBrandRef | None = None
    default_variant_id: UUID | None = None
    gallery: list[PublicMediaAsset] = Field(default_factory=list)
    variants: list[PublicProductVariantDetail] = Field(default_factory=list)
    specification_groups: list[PublicSpecificationGroup] = Field(default_factory=list)
    price_summaries: list[CurrencyPriceSummary] = Field(default_factory=list)
    offers: list[PublicOfferComparisonItem] = Field(default_factory=list)
    styles: list[PublicStyleRef] = Field(default_factory=list)
    room_types: list[RoomType] = Field(default_factory=list)
    updated_at: datetime
    external_checkout_disclosure: str = (
        "Purchases are completed directly on eligible external retailer websites. "
        "Observed prices and availability exclude unverified shipping, tax, or assembly charges."
    )


class PublicRelatedProductsResponse(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    product_id: UUID
    slug: str
    label: str = "Related Furniture"
    selection_basis: str = (
        "Deterministic match based on category, interior style, room compatibility, "
        "shared attributes, and compatible observed price band. Not personalized AI."
    )
    items: list[PublicProductCard] = Field(default_factory=list)


class PublicSearchSuggestionItem(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    kind: SuggestionKind
    label: str
    slug: str
    href: str
    subtitle: str | None = None


class PublicSearchSuggestionsResponse(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    query: str
    items: list[PublicSearchSuggestionItem] = Field(default_factory=list)
    note: str = "Suggestions use native exact/prefix matching over eligible public records only."


class PublicFacetOption(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    value: str
    label: str
    count: int = Field(ge=0)
    selected: bool = False


class PublicDynamicAttributeFacet(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    code: str
    name: str
    data_type: AttributeDataType
    scope: AttributeScope
    unit: str | None = None
    source_category_id: UUID | None = None
    is_inherited: bool = False
    options: list[PublicFacetOption] = Field(default_factory=list)
    min_value: Decimal | None = None
    max_value: Decimal | None = None


class PublicSearchFacetsResponse(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    categories: list[PublicFacetOption] = Field(default_factory=list)
    brands: list[PublicFacetOption] = Field(default_factory=list)
    styles: list[PublicFacetOption] = Field(default_factory=list)
    room_types: list[PublicFacetOption] = Field(default_factory=list)
    retailers: list[PublicFacetOption] = Field(default_factory=list)
    availabilities: list[PublicFacetOption] = Field(default_factory=list)
    colors: list[PublicFacetOption] = Field(default_factory=list)
    attributes: list[PublicDynamicAttributeFacet] = Field(default_factory=list)
    price_min: Decimal | None = None
    price_max: Decimal | None = None
    width_mm_min: int | None = None
    width_mm_max: int | None = None
    depth_mm_min: int | None = None
    depth_mm_max: int | None = None
    height_mm_min: int | None = None
    height_mm_max: int | None = None


class PublicSearchAppliedFilters(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    q: str | None = None
    categories: list[str] = Field(default_factory=list)
    brands: list[str] = Field(default_factory=list)
    styles: list[str] = Field(default_factory=list)
    room_types: list[RoomType] = Field(default_factory=list)
    retailers: list[str] = Field(default_factory=list)
    availabilities: list[AvailabilityStatus] = Field(default_factory=list)
    colors: list[str] = Field(default_factory=list)
    currency: SupportedCurrency = "INR"
    min_price: Decimal | None = None
    max_price: Decimal | None = None
    min_width_mm: int | None = None
    max_width_mm: int | None = None
    min_depth_mm: int | None = None
    max_depth_mm: int | None = None
    min_height_mm: int | None = None
    max_height_mm: int | None = None
    attrs: dict[str, list[str]] = Field(default_factory=dict)
    min_attrs: dict[str, Decimal] = Field(default_factory=dict)
    max_attrs: dict[str, Decimal] = Field(default_factory=dict)


class PublicSearchPagination(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    total: int = Field(ge=0)
    page: int = Field(ge=1)
    limit: int = Field(ge=1, le=100)
    total_pages: int = Field(ge=0)


class PublicSearchProductItem(BaseModel):
    """Canonical product search card paired with matching variant info when variant filters apply."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    product: PublicProductCard
    matched_variant_id: UUID | None = None
    matched_variant_name: str | None = None


class PublicSearchResponse(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    items: list[PublicSearchProductItem] = Field(default_factory=list)
    query: str | None = None
    applied_filters: PublicSearchAppliedFilters
    facets: PublicSearchFacetsResponse
    pagination: PublicSearchPagination
    sort_by: PublicCatalogueSort = "newest"
    search_mode: Literal["native_fts_and_prefix", "browse"] = "browse"
