"""Strict read-only public Pydantic v2 contracts for the Furniture Catalogue (PART 13.9).

Strictly excludes administrative, audit, internal sourcing, verification evidence,
private Storage paths, unapproved media, retailer credentials, draft/archived
records, and internal AI financial fields.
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
    FreshnessState,
    ReferencePriceType,
    SupportedCurrency,
)
from app.schemas.rooms import RoomType

PublicCatalogueSort = Literal[
    "relevance",
    "newest",
    "price_asc",
    "price_desc",
    "name_asc",
    "name_desc",
]
PublicBudgetRangeKey = Literal[
    "under-5000",
    "5000-15000",
    "15000-30000",
    "30000-50000",
    "50000-plus",
]

ROOM_TYPE_LABELS: dict[RoomType, str] = {
    "living_room": "Living Room",
    "bedroom": "Bedroom",
    "dining_room": "Dining Room",
    "home_office": "Home Office",
    "kitchen": "Kitchen",
    "balcony": "Balcony",
    "bathroom": "Bathroom",
    "other": "Other Spaces",
}


class BudgetRangeDefinition(BaseModel):
    """Non-overlapping half-open `[min_price, max_price_exclusive)` INR filter preset."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    key: PublicBudgetRangeKey
    label: str
    currency: Literal["INR"] = "INR"
    min_price: Decimal = Field(ge=0)
    max_price_exclusive: Decimal | None = Field(default=None, gt=0)


INR_BUDGET_RANGES: tuple[BudgetRangeDefinition, ...] = (
    BudgetRangeDefinition(
        key="under-5000",
        label="Under ₹5,000",
        min_price=Decimal("0"),
        max_price_exclusive=Decimal("5000"),
    ),
    BudgetRangeDefinition(
        key="5000-15000",
        label="₹5,000 – under ₹15,000",
        min_price=Decimal("5000"),
        max_price_exclusive=Decimal("15000"),
    ),
    BudgetRangeDefinition(
        key="15000-30000",
        label="₹15,000 – under ₹30,000",
        min_price=Decimal("15000"),
        max_price_exclusive=Decimal("30000"),
    ),
    BudgetRangeDefinition(
        key="30000-50000",
        label="₹30,000 – under ₹50,000",
        min_price=Decimal("30000"),
        max_price_exclusive=Decimal("50000"),
    ),
    BudgetRangeDefinition(
        key="50000-plus",
        label="₹50,000 and above",
        min_price=Decimal("50000"),
        max_price_exclusive=None,
    ),
)

INR_BUDGET_RANGE_MAP: dict[PublicBudgetRangeKey, BudgetRangeDefinition] = {
    entry.key: entry for entry in INR_BUDGET_RANGES
}


class PublicMediaAsset(BaseModel):
    """Public-safe signed media representation without internal storage paths or rights fields."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    id: UUID | None = None
    alt_text: str
    width: int | None = Field(default=None, gt=0)
    height: int | None = Field(default=None, gt=0)
    thumbnail_url: str | None = None
    card_url: str | None = None
    detail_url: str | None = None
    full_url: str
    expires_in: int = Field(gt=0)


class PublicCategoryRef(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    id: UUID
    slug: str
    name: str


class PublicCategorySummary(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    id: UUID
    slug: str
    name: str
    description: str | None = None
    parent_id: UUID | None = None
    depth: int = Field(ge=1, le=3)
    sort_order: int = Field(ge=0)
    eligible_product_count: int = Field(ge=0)
    image: PublicMediaAsset | None = None
    children: list[PublicCategorySummary] = Field(default_factory=list)


class PublicCategoryListResponse(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    items: list[PublicCategorySummary]


class PublicCategoryDetailResponse(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    category: PublicCategorySummary
    breadcrumbs: list[PublicCategoryRef] = Field(default_factory=list)
    children: list[PublicCategorySummary] = Field(default_factory=list)


class PublicBrandRef(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    id: UUID
    slug: str
    name: str
    country_code: str | None = None


class PublicBrandSummary(BaseModel):
    """Public brand record without verification provenance or unverified partnership claims."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    id: UUID
    slug: str
    name: str
    description: str | None = None
    country_code: str | None = None
    logo_url: str | None = None
    logo_alt_text: str | None = None
    logo_width: int | None = Field(default=None, gt=0)
    logo_height: int | None = Field(default=None, gt=0)
    logo_expires_in: int | None = Field(default=None, gt=0)
    eligible_product_count: int = Field(ge=0)


class PublicBrandListResponse(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    items: list[PublicBrandSummary]


class PublicStyleRef(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    id: UUID
    slug: str
    name: str


class PublicStyleSummary(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    id: UUID
    slug: str
    name: str
    description: str
    category: str
    sort_order: int = Field(ge=0)
    eligible_product_count: int = Field(ge=0)


class PublicStyleListResponse(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    items: list[PublicStyleSummary]


class PublicRoomTypeSummary(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    room_type: RoomType
    label: str
    eligible_product_count: int = Field(ge=0)


class PublicVariantSummary(BaseModel):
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


class PublicAttributeSummary(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    code: str
    name: str
    unit: str | None = None
    display_value: str


class PublicRetailerSummary(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    id: UUID
    slug: str
    name: str
    country_code: str | None = None
    logo_url: str | None = None
    logo_alt_text: str | None = None


class PublicRetailerOfferSummary(BaseModel):
    """Public offer emitted strictly when active, retailer active, and domain verified."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    id: UUID
    variant_id: UUID
    variant_name: str
    retailer: PublicRetailerSummary
    product_url: str
    currency: SupportedCurrency
    current_price: Decimal | None = None
    reference_price: Decimal | None = None
    reference_price_type: ReferencePriceType | None = None
    discount_amount: Decimal | None = None
    discount_percentage: Decimal | None = None
    availability_status: AvailabilityStatus
    price_observed_at: datetime | None = None
    availability_observed_at: datetime | None = None
    price_freshness: FreshnessState
    availability_freshness: FreshnessState
    tax_included: bool | None = None
    delivery_included: bool | None = None
    installation_included: bool | None = None


class PublicAvailabilitySummary(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    status: AvailabilityStatus
    freshness: FreshnessState
    eligible_offer_count: int = Field(ge=0)
    eligible_retailer_count: int = Field(ge=0)
    last_observed_at: datetime | None = None


class PublicProductCard(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    id: UUID
    slug: str
    name: str
    short_description: str | None = None
    category: PublicCategoryRef
    brand: PublicBrandRef | None = None
    primary_image: PublicMediaAsset | None = None
    price_summary: CurrencyPriceSummary | None = None
    availability_summary: PublicAvailabilitySummary
    eligible_variant_count: int = Field(ge=0)
    default_variant: PublicVariantSummary | None = None
    primary_offer: PublicRetailerOfferSummary | None = None
    styles: list[PublicStyleRef] = Field(default_factory=list)
    room_types: list[RoomType] = Field(default_factory=list)
    updated_at: datetime


class PublicAppliedFilters(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    category: str | None = None
    brand: str | None = None
    style: str | None = None
    room_type: RoomType | None = None
    currency: SupportedCurrency = "INR"
    budget_range: PublicBudgetRangeKey | None = None
    min_price: Decimal | None = None
    max_price: Decimal | None = None
    max_price_exclusive: bool = False


class PublicProductListResponse(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    items: list[PublicProductCard]
    total: int = Field(ge=0)
    page: int = Field(ge=1)
    limit: int = Field(ge=1, le=100)
    total_pages: int = Field(ge=0)
    currency: SupportedCurrency = "INR"
    sort_by: PublicCatalogueSort = "newest"
    applied_filters: PublicAppliedFilters
    available_room_types: list[PublicRoomTypeSummary] = Field(default_factory=list)


class PublicProductSummaryResponse(BaseModel):
    """Lightweight public preview contract for modal inspection (full detail belongs to PART 13.10)."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    id: UUID
    slug: str
    name: str
    short_description: str | None = None
    description: str | None = None
    category: PublicCategoryRef
    brand: PublicBrandRef | None = None
    gallery: list[PublicMediaAsset] = Field(default_factory=list)
    variants: list[PublicVariantSummary] = Field(default_factory=list)
    specifications: list[PublicAttributeSummary] = Field(default_factory=list)
    price_summaries: list[CurrencyPriceSummary] = Field(default_factory=list)
    offers: list[PublicRetailerOfferSummary] = Field(default_factory=list)
    styles: list[PublicStyleRef] = Field(default_factory=list)
    room_types: list[RoomType] = Field(default_factory=list)
    updated_at: datetime
    external_checkout_disclosure: str = (
        "Purchases are completed directly on eligible external retailer websites. "
        "Observed prices and availability exclude unverified shipping, tax, or assembly charges."
    )


class PublicCollectionSummary(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    slug: str
    title: str
    description: str
    selection_criteria: str
    filter_href: str
    items: list[PublicProductCard]


class PublicCatalogueCollectionsResponse(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    currency: SupportedCurrency = "INR"
    items: list[PublicCollectionSummary]
    room_types: list[PublicRoomTypeSummary]
    budget_ranges: list[BudgetRangeDefinition] = Field(
        default_factory=lambda: list(INR_BUDGET_RANGES)
    )
