"""Typed Pydantic v2 contracts for Attributes, Offers, Discounts & Freshness (PART 13.7).

Reuses authoritative PART 13.1 naming (`code`, `allowed_options`, `reference_price_type`,
`price_observed_at`, `availability_observed_at`, `offer_status`, `availability_status`).
All monetary math uses `Decimal` (`ROUND_HALF_UP`); binary `float` and `bool` are rejected.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
import re
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.schemas.catalogue import (
    MAX_MONETARY_AMOUNT,
    AttributeDataType,
    AttributeScope,
    AvailabilityStatus,
    FurnitureAttributeValuePayload,
    OfferStatus,
    ReferencePriceType,
    SafeHttpsUrl,
)

SUPPORTED_CURRENCIES: tuple[str, ...] = ("INR", "USD", "EUR", "GBP")
SupportedCurrency = Literal["INR", "USD", "EUR", "GBP"]

PRICE_FRESHNESS_HOURS = 24
AVAILABILITY_FRESHNESS_HOURS = 12
VERIFIED_REFERENCE_PRICE_TYPES: frozenset[str] = frozenset(
    {"mrp_verified", "list_price_verified"}
)
FreshnessState = Literal["fresh", "stale", "unknown"]

_ATTR_CODE_RE = re.compile(r"^[a-z][a-z0-9_]{1,63}$")
_CNTRL_RE = re.compile(r"[\x00-\x1f\x7f]")
_ALLOWED_RULE_KEYS = frozenset({"min", "max", "max_length"})


def _parse_money(value: Any) -> Decimal | None:
    if value is None:
        return None
    if isinstance(value, (bool, float)):
        raise ValueError("Monetary values must use Decimal, int, or decimal string (never float or bool).")
    try:
        d = value if isinstance(value, Decimal) else Decimal(str(value).strip())
    except (InvalidOperation, ValueError) as exc:
        raise ValueError("Monetary value must be a valid finite decimal.") from exc
    if not d.is_finite() or d < Decimal("0") or d > MAX_MONETARY_AMOUNT:
        raise ValueError("Monetary value must be non-negative and within bounds.")
    exp = d.as_tuple().exponent
    if isinstance(exp, int) and exp < -2:
        raise ValueError("Monetary value supports at most 2 decimal places.")
    return d.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def compute_verified_discount(
    *,
    current_price: Decimal | None,
    reference_price: Decimal | None,
    reference_price_type: str | None,
) -> tuple[Decimal | None, Decimal | None]:
    """Returns `(discount_amount, discount_percentage)` solely for verified eligible savings."""
    if current_price is None or reference_price is None:
        return None, None
    if reference_price_type not in VERIFIED_REFERENCE_PRICE_TYPES:
        return None, None
    if reference_price <= Decimal("0") or current_price >= reference_price:
        return None, None
    amount = (reference_price - current_price).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    pct = ((amount / reference_price) * Decimal("100")).quantize(
        Decimal("0.01"), rounding=ROUND_HALF_UP
    )
    return amount, pct


def classify_freshness(
    observed_at: datetime | None,
    *,
    max_age_hours: int,
    now: datetime | None = None,
) -> FreshnessState:
    if observed_at is None:
        return "unknown"
    ref = now or datetime.now(UTC)
    if ref.tzinfo is None:
        ref = ref.replace(tzinfo=UTC)
    obs = observed_at if observed_at.tzinfo is not None else observed_at.replace(tzinfo=UTC)
    return "fresh" if (ref - obs) <= timedelta(hours=max_age_hours) else "stale"


# ---------------------------------------------------------------------------
# Attribute Definition & Binding Contracts (`extra="forbid"`)
# ---------------------------------------------------------------------------
class AttributeDefinitionCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    code: str
    name: str
    description: str | None = Field(default=None, max_length=500)
    data_type: AttributeDataType
    unit: str | None = Field(default=None, max_length=32)
    scope: AttributeScope = "both"
    allowed_options: list[str] | None = None
    validation_rules: dict[str, Any] = Field(default_factory=dict)
    is_filterable: bool = False
    sort_order: int = Field(default=0, ge=0)

    @field_validator("code", mode="before")
    @classmethod
    def _v_code(cls, v: Any) -> str:
        if not isinstance(v, str) or not _ATTR_CODE_RE.match(v.strip()):
            raise ValueError("Attribute code must be lowercase snake_case (2..64 chars).")
        return v.strip()

    @field_validator("name", mode="before")
    @classmethod
    def _v_name(cls, v: Any) -> str:
        if not isinstance(v, str) or _CNTRL_RE.search(v):
            raise ValueError("Attribute name must be a valid string.")
        cleaned = v.strip()
        if not (2 <= len(cleaned) <= 100):
            raise ValueError("Attribute name must be 2..100 characters.")
        return cleaned

    @field_validator("validation_rules")
    @classmethod
    def _v_rules(cls, v: dict[str, Any]) -> dict[str, Any]:
        unknown = set(v.keys()) - _ALLOWED_RULE_KEYS
        if unknown:
            raise ValueError(f"Unsupported validation_rules keys: {sorted(unknown)}")
        return v

    @model_validator(mode="after")
    def _v_options(self) -> AttributeDefinitionCreateRequest:
        if self.data_type in ("enum", "multi_enum"):
            if not self.allowed_options:
                raise ValueError("enum and multi_enum attributes require allowed_options.")
            cleaned = [o.strip() for o in self.allowed_options if o and o.strip()]
            if not cleaned or len(cleaned) != len(set(cleaned)):
                raise ValueError("allowed_options must be non-empty and unique.")
            object.__setattr__(self, "allowed_options", cleaned)
        elif self.allowed_options is not None:
            raise ValueError("allowed_options is only valid for enum and multi_enum attributes.")
        return self


class AttributeDefinitionUpdateRequest(BaseModel):
    """Updates attribute metadata without mutating immutable `code` or `data_type`."""

    model_config = ConfigDict(extra="forbid")

    name: str | None = None
    description: str | None = Field(default=None, max_length=500)
    unit: str | None = Field(default=None, max_length=32)
    allowed_options: list[str] | None = None
    validation_rules: dict[str, Any] | None = None
    is_filterable: bool | None = None
    is_active: bool | None = None
    sort_order: int | None = Field(default=None, ge=0)

    @field_validator("name", mode="before")
    @classmethod
    def _v_name(cls, v: Any) -> str | None:
        if v is None:
            raise ValueError("Attribute name cannot be null.")
        if not isinstance(v, str) or _CNTRL_RE.search(v) or not (2 <= len(v.strip()) <= 100):
            raise ValueError("Attribute name must be 2..100 characters.")
        return v.strip()

    @field_validator("validation_rules")
    @classmethod
    def _v_rules(cls, v: dict[str, Any] | None) -> dict[str, Any] | None:
        if v is None:
            return None
        unknown = set(v.keys()) - _ALLOWED_RULE_KEYS
        if unknown:
            raise ValueError(f"Unsupported validation_rules keys: {sorted(unknown)}")
        return v


class AttributeDefinitionResponse(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    id: UUID
    code: str
    name: str
    description: str | None = None
    data_type: AttributeDataType
    unit: str | None = None
    scope: AttributeScope
    allowed_options: list[str] | None = None
    validation_rules: dict[str, Any] = Field(default_factory=dict)
    is_filterable: bool
    is_active: bool
    sort_order: int
    created_at: datetime
    updated_at: datetime


class AttributeDefinitionListResponse(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    items: list[AttributeDefinitionResponse]
    total: int = Field(ge=0)
    page: int = Field(ge=1)
    limit: int = Field(ge=1, le=100)
    total_pages: int = Field(ge=0)


class CategoryAttributeBindingInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    attribute_id: UUID
    is_required: bool = False
    sort_order: int = Field(default=0, ge=0)


class CategoryAttributesReplaceRequest(BaseModel):
    """PUT replaces the complete direct binding set for a category (ancestors still inherit)."""

    model_config = ConfigDict(extra="forbid")

    items: list[CategoryAttributeBindingInput] = Field(default_factory=list, max_length=100)

    @field_validator("items")
    @classmethod
    def _v_unique(cls, v: list[CategoryAttributeBindingInput]) -> list[CategoryAttributeBindingInput]:
        ids = [i.attribute_id for i in v]
        if len(ids) != len(set(ids)):
            raise ValueError("Duplicate attribute_id entries are not permitted.")
        return v


class EffectiveCategoryAttributeResponse(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    attribute_id: UUID
    source_category_id: UUID
    is_inherited: bool
    is_required: bool
    sort_order: int
    definition: AttributeDefinitionResponse


class AttributeValuesReplaceRequest(BaseModel):
    """PUT replaces the complete attribute value set for a product or variant atomically."""

    model_config = ConfigDict(extra="forbid")

    values: list[FurnitureAttributeValuePayload] = Field(default_factory=list, max_length=100)

    @field_validator("values")
    @classmethod
    def _v_unique(cls, v: list[FurnitureAttributeValuePayload]) -> list[FurnitureAttributeValuePayload]:
        ids = [i.attribute_id for i in v]
        if len(ids) != len(set(ids)):
            raise ValueError("Duplicate attribute_id values are not permitted.")
        return v


class AttributeValueResponse(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    attribute_id: UUID
    value_text: str | None = None
    value_integer: int | None = None
    value_decimal: Decimal | None = None
    value_boolean: bool | None = None
    value_enum: str | None = None
    value_multi_enum: list[str] | None = None
    updated_at: datetime | None = None


# ---------------------------------------------------------------------------
# Retailer Offer, Observation & Price Summary Contracts
# ---------------------------------------------------------------------------
class RetailerOfferCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    retailer_id: UUID
    external_product_identifier: str = Field(min_length=1, max_length=200)
    product_url: SafeHttpsUrl
    currency: SupportedCurrency = "INR"
    current_price: Decimal | None = None
    reference_price: Decimal | None = None
    reference_price_type: ReferencePriceType | None = None
    availability_status: AvailabilityStatus = "unknown"
    price_observed_at: datetime | None = None
    availability_observed_at: datetime | None = None
    price_source_reference: str | None = Field(default=None, max_length=512)
    availability_source_reference: str | None = Field(default=None, max_length=512)

    @field_validator("current_price", "reference_price", mode="before")
    @classmethod
    def _v_money(cls, v: Any) -> Decimal | None:
        return _parse_money(v)

    @model_validator(mode="after")
    def _v_invariants(self) -> RetailerOfferCreateRequest:
        if self.current_price is not None and self.price_observed_at is None:
            raise ValueError("current_price requires price_observed_at.")
        if self.reference_price_type is not None and self.reference_price is None:
            raise ValueError("reference_price_type requires reference_price.")
        return self


class RetailerOfferUpdateRequest(BaseModel):
    """Partial offer update; `offer_status` changes strictly use explicit lifecycle endpoints."""

    model_config = ConfigDict(extra="forbid")

    expected_updated_at: datetime | None = None
    product_url: SafeHttpsUrl | None = None
    currency: SupportedCurrency | None = None
    current_price: Decimal | None = None
    reference_price: Decimal | None = None
    reference_price_type: ReferencePriceType | None = None
    availability_status: AvailabilityStatus | None = None
    price_observed_at: datetime | None = None
    availability_observed_at: datetime | None = None
    price_source_reference: str | None = Field(default=None, max_length=512)
    availability_source_reference: str | None = Field(default=None, max_length=512)

    @field_validator("current_price", "reference_price", mode="before")
    @classmethod
    def _v_money(cls, v: Any) -> Decimal | None:
        return _parse_money(v)


class OfferLifecycleRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expected_updated_at: datetime | None = None
    reason: str | None = Field(default=None, max_length=400)


class OfferObservationResponse(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    id: UUID
    offer_id: UUID
    currency: SupportedCurrency
    observed_price: Decimal | None = None
    observed_reference_price: Decimal | None = None
    observed_availability: AvailabilityStatus
    observation_source: str | None = None
    observed_at: datetime
    recorded_at: datetime
    recorded_by: UUID | None = None


class RetailerOfferResponse(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    id: UUID
    variant_id: UUID
    product_id: UUID | None = None
    product_name: str | None = None
    variant_name: str | None = None
    retailer_id: UUID
    retailer_name: str | None = None
    external_product_identifier: str
    product_url: str
    currency: SupportedCurrency
    current_price: Decimal | None = None
    reference_price: Decimal | None = None
    reference_price_type: ReferencePriceType | None = None
    discount_amount: Decimal | None = None
    discount_percentage: Decimal | None = None
    availability_status: AvailabilityStatus
    offer_status: OfferStatus
    price_observed_at: datetime | None = None
    availability_observed_at: datetime | None = None
    price_freshness: FreshnessState
    availability_freshness: FreshnessState
    price_source_reference: str | None = None
    availability_source_reference: str | None = None
    created_at: datetime
    updated_at: datetime


class RetailerOfferListResponse(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    items: list[RetailerOfferResponse]
    total: int = Field(ge=0)
    page: int = Field(ge=1)
    limit: int = Field(ge=1, le=100)
    total_pages: int = Field(ge=0)


class CurrencyPriceSummary(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    currency: SupportedCurrency
    minimum_eligible_price: Decimal | None = None
    maximum_eligible_price: Decimal | None = None
    eligible_offer_count: int = Field(ge=0)
    eligible_retailer_count: int = Field(ge=0)
    availability_summary: dict[str, int]
    price_freshness: FreshnessState
    last_observed_at: datetime | None = None
    is_purchasable: bool
    price_kind: Literal["observed_retailer_price"] = "observed_retailer_price"


class ProductPriceSummaryService:
    """Pure read-only multi-currency summary; never merges different currencies."""

    @staticmethod
    def summarize(
        offers: list[RetailerOfferResponse],
        *,
        now: datetime | None = None,
    ) -> list[CurrencyPriceSummary]:
        grouped: dict[SupportedCurrency, list[RetailerOfferResponse]] = {}
        for o in offers:
            if o.offer_status != "active":
                continue
            grouped.setdefault(o.currency, []).append(o)

        summaries: list[CurrencyPriceSummary] = []
        for currency, group in sorted(grouped.items()):
            prices = [o.current_price for o in group if o.current_price is not None]
            obs_times = [o.price_observed_at for o in group if o.price_observed_at is not None]
            latest_obs = max(obs_times) if obs_times else None
            avail_counts: dict[str, int] = {}
            for o in group:
                avail_counts[o.availability_status] = avail_counts.get(o.availability_status, 0) + 1
            summaries.append(
                CurrencyPriceSummary(
                    currency=currency,
                    minimum_eligible_price=min(prices) if prices else None,
                    maximum_eligible_price=max(prices) if prices else None,
                    eligible_offer_count=len(group),
                    eligible_retailer_count=len({o.retailer_id for o in group}),
                    availability_summary=avail_counts,
                    price_freshness=classify_freshness(
                        latest_obs, max_age_hours=PRICE_FRESHNESS_HOURS, now=now
                    ),
                    last_observed_at=latest_obs,
                    is_purchasable=any(
                        o.availability_status in ("in_stock", "preorder")
                        and o.availability_freshness == "fresh"
                        for o in group
                    ),
                )
            )
        return summaries
