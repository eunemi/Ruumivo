"""Strict Decimal-only Pydantic schemas for AI Cost Controls, Quotas, Credits & FinOps."""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.schemas.generations import VariationMode

CostVerificationStatus = Literal[
    "estimated",
    "provider_reported",
    "calculated",
    "confirmed_billed",
    "unknown",
]
PricingUnit = Literal["per_request", "per_image", "per_million_tokens", "hybrid"]
CreditEntryType = Literal[
    "grant",
    "reserve",
    "consume",
    "release",
    "expire",
    "authorized_adjustment",
]
ReservationStatus = Literal[
    "reserved",
    "partially_settled",
    "settled",
    "released",
    "reconciliation_required",
]
AlertSeverity = Literal["info", "warning", "critical"]


class ProviderPricingRecord(BaseModel):
    """Versioned tariff record; active status strictly requires a verified_at timestamp."""

    model_config = ConfigDict(frozen=True)

    id: UUID
    provider: str
    model: str
    operation_type: Literal[
        "room_analysis",
        "image_generation",
        "image_editing",
        "geometry_evaluation",
    ]
    pricing_version: str
    billing_currency: str = Field(pattern=r"^[A-Z]{3}$")
    pricing_unit: PricingUnit
    pricing_rules: dict[str, Any]
    effective_from: datetime
    effective_until: datetime | None = None
    source_reference: str | None = None
    verified_at: datetime | None = None
    is_active: bool = False


class QuotaPolicySnapshot(BaseModel):
    """Versioned user quota limits (development defaults; NOT commercial plan promises)."""

    model_config = ConfigDict(frozen=True)

    policy_key: str
    policy_version: str
    max_requests_per_day: int = Field(ge=0)
    max_designs_per_day: int = Field(ge=0)
    max_requests_per_month: int = Field(ge=0)
    max_designs_per_month: int = Field(ge=0)
    max_variations_per_request: int = Field(ge=1, le=4)
    max_concurrent_groups: int = Field(ge=0)
    max_pending_groups: int = Field(ge=0)
    max_billable_ops_per_request: int = Field(ge=1)
    credits_per_design: int = Field(ge=0)
    max_user_spend_usd: Decimal | None = Field(default=None, ge=Decimal("0"))


class CreditAccountSummary(BaseModel):
    """Internal non-monetary credit entitlement summary (not stored currency or cash)."""

    model_config = ConfigDict(frozen=True)

    credits_enabled: bool = False
    available_credits: int = Field(default=0, ge=0)
    reserved_credits: int = Field(default=0, ge=0)
    lifetime_granted: int = Field(default=0, ge=0)
    note: str = "Internal non-transferable generation entitlement units; not monetary currency."


class CreditLedgerEvent(BaseModel):
    """Append-only idempotent credit ledger event."""

    model_config = ConfigDict(frozen=True)

    event_key: str
    user_id: UUID
    entry_type: CreditEntryType
    amount: int = Field(gt=0)
    balance_after_available: int = Field(ge=0)
    balance_after_reserved: int = Field(ge=0)
    generation_request_id: UUID | None = None
    operation_id: UUID | None = None
    reason: str
    actor_id: UUID | None = None
    created_at: datetime


class SpendingReservationRecord(BaseModel):
    """Durable monetary spending reservation bound to policy and pricing version."""

    model_config = ConfigDict(frozen=True)

    id: UUID
    user_id: UUID
    generation_request_id: UUID
    operation_id: UUID | None = None
    parent_reservation_id: UUID | None = None
    pricing_version_id: UUID | None = None
    policy_version_id: UUID | None = None
    currency: str = Field(pattern=r"^[A-Z]{3}$")
    reserved_amount: Decimal = Field(ge=Decimal("0"))
    reconciled_amount: Decimal | None = Field(default=None, ge=Decimal("0"))
    overage_amount: Decimal = Field(default=Decimal("0"), ge=Decimal("0"))
    reservation_status: ReservationStatus
    expires_at: datetime
    settled_at: datetime | None = None
    created_at: datetime


class GenerationEstimateRequest(BaseModel):
    """Strict request for server-side generation eligibility and credit/cost estimation."""

    model_config = ConfigDict(extra="forbid")

    variation_mode: VariationMode = "single"
    variation_count: int = Field(default=1, ge=1, le=4)
    has_compatible_analysis: bool = False


class GenerationEstimateResponse(BaseModel):
    """User-safe generation eligibility, credit requirement & pricing status."""

    model_config = ConfigDict(frozen=True)

    eligible: bool
    variation_mode: VariationMode
    requested_count: int = Field(ge=1, le=4)
    reuses_compatible_analysis: bool
    estimated_credits_required: int = Field(ge=0)
    credits_enabled: bool
    pricing_version: str | None = None
    estimate_currency: str = "USD"
    expected_cost_estimate: Decimal | None = Field(default=None, ge=Decimal("0"))
    conservative_max_reservation: Decimal | None = Field(default=None, ge=Decimal("0"))
    estimate_disclaimer: str
    restriction_reasons: list[str] = Field(default_factory=list)
    next_daily_reset_utc: datetime
    next_monthly_reset_utc: datetime


class UserQuotaSummaryResponse(BaseModel):
    """Authorized user-only quota status omitting global budgets & confidential tariffs."""

    model_config = ConfigDict(frozen=True)

    policy_key: str
    policy_version: str
    daily_requests_used: int = Field(ge=0)
    daily_requests_limit: int = Field(ge=0)
    daily_designs_used: int = Field(ge=0)
    daily_designs_limit: int = Field(ge=0)
    daily_designs_remaining: int = Field(ge=0)
    monthly_designs_used: int = Field(ge=0)
    monthly_designs_limit: int = Field(ge=0)
    monthly_designs_remaining: int = Field(ge=0)
    pending_groups: int = Field(ge=0)
    max_pending_groups: int = Field(ge=0)
    concurrent_groups: int = Field(ge=0)
    max_concurrent_groups: int = Field(ge=0)
    max_variations_per_request: int = Field(ge=1, le=4)
    credits_enabled: bool = False
    available_credits: int = Field(default=0, ge=0)
    reserved_credits: int = Field(default=0, ge=0)
    generation_eligible: bool
    restriction_reasons: list[str] = Field(default_factory=list)
    next_daily_reset_utc: datetime
    next_monthly_reset_utc: datetime


class UserUsageSummaryResponse(BaseModel):
    """Authenticated user's own usage summary (omits global spend, prompts, and images)."""

    model_config = ConfigDict(frozen=True)

    period_daily_start_utc: str
    period_monthly_start_utc: str
    total_operations_today: int = Field(ge=0)
    total_operations_month: int = Field(ge=0)
    succeeded_operations_month: int = Field(ge=0)
    failed_operations_month: int = Field(ge=0)
    cancelled_operations_month: int = Field(ge=0)
    unresolved_operations: int = Field(ge=0)
    note: str = "Monetary provider billing totals are managed internally and not displayed to end users."


class SpendingAlertRecord(BaseModel):
    """Deduplicated internal spending alert record."""

    model_config = ConfigDict(frozen=True)

    alert_key: str
    alert_type: str
    severity: AlertSeverity
    threshold_pct: int | None = None
    window_scope: str | None = None
    summary: str
    created_at: datetime


class AdminCostMonitoringSnapshot(BaseModel):
    """Isolated contract for future authorized /admin/ai-usage monitoring (zero fake metrics)."""

    model_config = ConfigDict(frozen=True)

    currency: str = "USD"
    daily_accounted_spend: Decimal = Decimal("0")
    monthly_accounted_spend: Decimal = Decimal("0")
    outstanding_reservations: Decimal = Decimal("0")
    unresolved_provider_expenditure: Decimal = Decimal("0")
    available_authorized_budget: Decimal | None = None
    total_generation_requests: int = 0
    requested_designs: int = 0
    available_generated_designs: int = 0
    failed_operations: int = 0
    cancelled_operations: int = 0
    quota_rejection_count: int = 0
    spending_rejection_count: int = 0
    reconciliation_backlog: int = 0
    average_cost_per_available_design: Decimal | None = None
    confirmed_billed_count: int = 0
    estimated_cost_count: int = 0
    emergency_ai_disabled: bool = True
    by_provider_model: list[dict[str, Any]] = Field(default_factory=list)
    by_operation_type: list[dict[str, Any]] = Field(default_factory=list)
    alerts: list[SpendingAlertRecord] = Field(default_factory=list)

    @field_validator("currency")
    @classmethod
    def _upper_currency(cls, value: str) -> str:
        return value.strip().upper()
