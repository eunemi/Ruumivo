"""Normalized AI usage metadata contracts distinguishing actuals, estimates, and unknowns."""

from __future__ import annotations

from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

AIOperationType = Literal["vision_analysis", "image_generation"]
UsageCaptureStatus = Literal["reported", "partial", "unknown"]


class AIUsageMetadata(BaseModel):
    """Typed AI usage record separating provider-reported metrics from verified estimates.

    Unreported token/image counts remain None rather than being fabricated as zeroes.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    provider: str = Field(min_length=1, max_length=80)
    model_id: str = Field(min_length=1, max_length=80)
    operation_type: AIOperationType
    usage_status: UsageCaptureStatus
    provider_request_id: str | None = Field(default=None, max_length=160)
    input_tokens: int | None = Field(default=None, ge=0)
    output_tokens: int | None = Field(default=None, ge=0)
    image_count: int | None = Field(default=None, ge=0)
    provider_billing_unit: str | None = Field(default=None, max_length=64)
    provider_billing_amount: Decimal | None = Field(default=None, ge=Decimal("0"))
    request_duration_ms: int = Field(ge=0)
    estimated_cost_usd: Decimal | None = Field(default=None, ge=Decimal("0"))
    is_cost_estimate: Literal[True] = True
    billing_currency: str = Field(default="USD", min_length=3, max_length=10)
    pricing_reference_version: str | None = Field(default=None, max_length=64)
    is_simulated: bool = False

    def to_durable_record(self) -> dict[str, object]:
        """Serializes non-sensitive usage telemetry for durable background job persistence."""
        return {
            "provider": self.provider,
            "model_id": self.model_id,
            "operation_type": self.operation_type,
            "usage_status": self.usage_status,
            "provider_request_id": self.provider_request_id,
            "input_tokens": self.input_tokens,
            "output_tokens": self.output_tokens,
            "image_count": self.image_count,
            "provider_billing_unit": self.provider_billing_unit,
            "provider_billing_amount": (
                str(self.provider_billing_amount)
                if self.provider_billing_amount is not None
                else None
            ),
            "request_duration_ms": self.request_duration_ms,
            "estimated_cost_usd": (
                str(self.estimated_cost_usd)
                if self.estimated_cost_usd is not None
                else None
            ),
            "is_cost_estimate": self.is_cost_estimate,
            "billing_currency": self.billing_currency,
            "pricing_reference_version": self.pricing_reference_version,
            "is_simulated": self.is_simulated,
        }


def build_usage_metadata(
    *,
    provider: str,
    model_id: str,
    operation_type: AIOperationType,
    request_duration_ms: int,
    provider_request_id: str | None = None,
    input_tokens: int | None = None,
    output_tokens: int | None = None,
    image_count: int | None = None,
    provider_billing_unit: str | None = None,
    provider_billing_amount: Decimal | None = None,
    estimated_cost_usd: Decimal | None = None,
    pricing_reference_version: str | None = None,
    is_simulated: bool = False,
) -> AIUsageMetadata:
    """Constructs AIUsageMetadata while classifying missing provider counters honestly."""
    if operation_type == "vision_analysis":
        has_full_tokens = input_tokens is not None and output_tokens is not None
        has_any_metric = (
            input_tokens is not None
            or output_tokens is not None
            or provider_billing_amount is not None
        )
        usage_status: UsageCaptureStatus = (
            "reported" if has_full_tokens else ("partial" if has_any_metric else "unknown")
        )
    else:
        has_image_metrics = image_count is not None or (
            input_tokens is not None and output_tokens is not None
        )
        has_any_metric = (
            has_image_metrics
            or input_tokens is not None
            or output_tokens is not None
            or provider_billing_amount is not None
        )
        usage_status = (
            "reported"
            if (image_count is not None and (provider_billing_amount is not None or output_tokens is not None or is_simulated))
            else ("partial" if has_any_metric else "unknown")
        )

    if estimated_cost_usd is not None and pricing_reference_version is None:
        raise ValueError(
            "pricing_reference_version must be supplied whenever estimated_cost_usd is populated."
        )

    return AIUsageMetadata(
        provider=provider,
        model_id=model_id,
        operation_type=operation_type,
        usage_status=usage_status,
        provider_request_id=provider_request_id,
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        image_count=image_count,
        provider_billing_unit=provider_billing_unit,
        provider_billing_amount=provider_billing_amount,
        request_duration_ms=max(0, int(request_duration_ms)),
        estimated_cost_usd=estimated_cost_usd,
        pricing_reference_version=pricing_reference_version,
        is_simulated=is_simulated,
    )
