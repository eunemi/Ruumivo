"""Versioned Pydantic schemas for the internal AI image generation pipeline."""

from __future__ import annotations

from decimal import Decimal
import re
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.ai.contracts import AllowedImageMime
from app.ai.generation.provenance import GenerationProvenance
from app.ai.prompt_engine.schemas import GenerationPromptPackage
from app.ai.room_understanding.service import RoomAnalysisResult
from app.ai.usage import AIUsageMetadata
from app.schemas.projects import ProjectResponse
from app.schemas.rooms import RoomResponse

GENERATION_PIPELINE_SCHEMA_VERSION: Literal["1.0.0"] = "1.0.0"

TechnicalValidationStatus = Literal[
    "passed",
    "passed_with_warnings",
    "failed",
    "not_evaluated",
    "requires_review",
]
AspectRatioCompatibility = Literal["compatible", "minor_shift", "incompatible", "not_evaluated"]
ProviderSafetyStatus = Literal["passed", "rejected", "not_evaluated"]
StructuralReviewStatus = Literal["not_evaluated", "accepted", "review_required", "rejected"]
VisualReviewStatus = Literal["not_evaluated", "requires_review"]
GeometryValidationStatus = Literal["not_evaluated", "accepted", "review_required", "rejected"]


class AttachedGeometrySummary(BaseModel):
    """Typed structural consistency summary attached by PART 12.6 without discarding outputs."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    schema_version: str = Field(min_length=1, max_length=32)
    evaluation_policy_version: str = Field(min_length=1, max_length=32)
    evaluation_method: str = Field(min_length=3, max_length=64)
    acceptance_status: GeometryValidationStatus
    evidence_coverage: float = Field(ge=0.0, le=1.0)
    structural_deviation_count: int = Field(ge=0)
    critical_or_major_count: int = Field(ge=0)
    evaluated_categories: tuple[str, ...] = ()
    unevaluated_categories: tuple[str, ...] = ()
    optional_weighted_score: float | None = Field(default=None, ge=0.0, le=1.0)
    refinement_recommended: bool = False
    warnings: tuple[str, ...] = ()
    limitations: tuple[str, ...] = ()

_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")

GENERATION_DISCLAIMER = (
    "Generated interior images are AI design concepts for inspiration only. "
    "Structural room geometry fidelity has not yet been semantically verified "
    "in this pipeline stage, and image elements do not represent exact pricing or shoppable SKUs."
)


def _clean_identifier(value: str, *, field_name: str) -> str:
    if "\x00" in value or "\r" in value or "\n" in value:
        raise ValueError(f"{field_name} contains forbidden control characters.")
    cleaned = value.strip()
    if not cleaned:
        raise ValueError(f"{field_name} must not be empty.")
    return cleaned


class PreparedReferenceMetadata(BaseModel):
    """Non-secret metadata describing the prepared source photograph sent to the model."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    width: int = Field(ge=1)
    height: int = Field(ge=1)
    content_type: AllowedImageMime
    size_bytes: int = Field(ge=1)
    sha256: str = Field(min_length=64, max_length=64)
    aspect_ratio: float = Field(gt=0.0)
    aspect_ratio_label: str = Field(min_length=3, max_length=16)
    was_resized: bool = False
    crop_applied: Literal[False] = False
    padding_applied: Literal[False] = False
    limitations_noted: tuple[str, ...] = ()


class GenerationSpendingAuthorization(BaseModel):
    """Explicit operator or harness spending gate required before billable generation."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    authorized: bool = False
    authorized_by: str | None = Field(default=None, min_length=2, max_length=120)
    authorization_reference: str | None = Field(default=None, min_length=3, max_length=120)
    max_outputs_authorized: int = Field(default=1, ge=1, le=3)
    max_estimated_cost_usd: Decimal | None = Field(default=None, ge=Decimal("0"))

    @field_validator("authorized_by", "authorization_reference")
    @classmethod
    def _clean_auth_fields(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return _clean_identifier(value, field_name="authorization_metadata")


class GenerationPipelineRequest(BaseModel):
    """Authorized internal generation request binding project, room, analysis, prompt, and budget."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    request_id: str = Field(min_length=4, max_length=128)
    idempotency_key: str | None = Field(default=None, min_length=4, max_length=128)
    user_id: UUID
    project: ProjectResponse
    room: RoomResponse
    has_verified_ai_consent: bool = False
    consent_policy_version: str | None = Field(default=None, max_length=64)
    expected_source_sha256: str | None = Field(default=None, min_length=64, max_length=64)
    room_analysis: RoomAnalysisResult
    prompt_package: GenerationPromptPackage
    spending_authorization: GenerationSpendingAuthorization = Field(
        default_factory=GenerationSpendingAuthorization
    )
    seed: int | None = Field(default=None, ge=0, le=2**31 - 1)
    timeout_seconds: float | None = Field(default=None, gt=0.0, le=600.0)
    expected_estimated_cost_usd: Decimal | None = Field(default=None, ge=Decimal("0"))
    max_reference_edge: int | None = Field(default=None, ge=256, le=4096)

    @field_validator("request_id")
    @classmethod
    def _validate_request_id(cls, value: str) -> str:
        return _clean_identifier(value, field_name="request_id")

    @field_validator("idempotency_key")
    @classmethod
    def _validate_idempotency_key(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return _clean_identifier(value, field_name="idempotency_key")

    @field_validator("expected_source_sha256")
    @classmethod
    def _validate_expected_sha(cls, value: str | None) -> str | None:
        if value is None:
            return None
        normalized = value.strip().lower()
        if not _SHA256_RE.fullmatch(normalized):
            raise ValueError("expected_source_sha256 must be a 64-character hex SHA-256 digest.")
        return normalized


class GenerationQualityMetrics(BaseModel):
    """Technical image quality measurements without fabricated geometric equivalence claims."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    technical_status: TechnicalValidationStatus
    geometry_validation_status: GeometryValidationStatus = "not_evaluated"
    structural_review_status: StructuralReviewStatus = "not_evaluated"
    visual_review_status: VisualReviewStatus = "not_evaluated"
    provider_safety_status: ProviderSafetyStatus = "not_evaluated"
    aspect_ratio_compatibility: AspectRatioCompatibility = "not_evaluated"
    output_width: int = Field(ge=1)
    output_height: int = Field(ge=1)
    aspect_ratio_delta: float = Field(ge=0.0)
    min_channel_stddev: float = Field(ge=0.0)
    mean_channel_stddev: float = Field(ge=0.0)
    warnings: tuple[str, ...] = ()


class GeneratedOutputItem(BaseModel):
    """Validated generated image artifact plus technical quality metadata (repr hides bytes)."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    output_index: int = Field(ge=0, le=2)
    content_type: AllowedImageMime
    width: int = Field(ge=1)
    height: int = Field(ge=1)
    size_bytes: int = Field(ge=1)
    sha256: str = Field(min_length=64, max_length=64)
    metadata_stripped: Literal[True] = True
    artifact_data: bytes = Field(min_length=1, repr=False)
    temp_artifact_ref: str | None = Field(default=None, max_length=256)
    quality: GenerationQualityMetrics
    is_duplicate_of_previous: bool = False
    source_reference: str | None = Field(default=None, max_length=256)

    def __repr__(self) -> str:
        return (
            f"GeneratedOutputItem(output_index={self.output_index}, "
            f"content_type={self.content_type!r}, width={self.width}, height={self.height}, "
            f"size_bytes={self.size_bytes}, sha256={self.sha256[:12]}...)"
        )


class GenerationResult(BaseModel):
    """Complete immutable output returned by internal ImageGenerationService."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    schema_version: Literal["1.0.0"] = GENERATION_PIPELINE_SCHEMA_VERSION
    status: Literal["succeeded"] = "succeeded"
    technical_validation_status: TechnicalValidationStatus
    geometry_validation_status: GeometryValidationStatus = "not_evaluated"
    structural_review_status: StructuralReviewStatus = "not_evaluated"
    visual_review_status: VisualReviewStatus = "not_evaluated"
    provider_safety_status: ProviderSafetyStatus = "not_evaluated"
    geometry_validation: AttachedGeometrySummary | None = None
    outputs: tuple[GeneratedOutputItem, ...] = Field(min_length=1, max_length=3)
    warnings: tuple[str, ...] = ()
    usage: AIUsageMetadata
    provenance: GenerationProvenance
    disclaimer: str = GENERATION_DISCLAIMER

    @model_validator(mode="after")
    def _sync_geometry_status(self) -> GenerationResult:
        if any(item.quality.geometry_validation_status != "not_evaluated" for item in self.outputs):
            raise ValueError(
                "Output geometry_validation_status must remain 'not_evaluated' prior to PART 12.6."
            )
        return self
