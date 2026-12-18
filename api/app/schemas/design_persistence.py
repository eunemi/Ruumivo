"""Typed Pydantic models and validation helpers for AI design database & storage persistence."""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
import hashlib
import json
import re
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.core.errors import PersistencePayloadUnsafeError

AllowedDesignMime = Literal["image/jpeg", "image/png", "image/webp"]
SuitabilityStatus = Literal["suitable", "limited", "unsuitable", "unknown"]
RoomAnalysisStatus = Literal["succeeded", "failed", "invalid_response"]
GenerationRequestStatus = Literal[
    "created",
    "generating",
    "completed",
    "partial",
    "failed",
    "cancelled",
]
VariationMode = Literal["single", "same_style", "different_styles"]
VariationExecutionStatus = Literal["queued", "running", "succeeded", "failed", "cancelled"]
TechnicalStatus = Literal[
    "pending",
    "passed",
    "passed_with_warnings",
    "failed",
    "requires_review",
    "not_evaluated",
]
GeometryStatus = Literal["not_evaluated", "accepted", "review_required", "rejected"]
PublicationStatus = Literal[
    "pending_storage",
    "private_review",
    "available",
    "rejected",
    "deletion_pending",
    "deleted",
]
GeometryEvaluationMethodName = Literal[
    "deterministic_structured_comparison",
    "multimodal_paired_comparison",
    "technical_only",
    "manual_review",
    "synthetic_fixture",
    "not_evaluated",
]
AIOperationCategory = Literal["room_analysis", "image_generation", "geometry_evaluation"]
AIOperationOutcome = Literal["succeeded", "failed", "uncertain", "cancelled"]

_MIME_TO_EXTENSION: dict[AllowedDesignMime, str] = {
    "image/jpeg": "jpg",
    "image/png": "png",
    "image/webp": "webp",
}

_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
_SIGNED_URL_STRING_RE = re.compile(
    r"(^data:image/|;base64,|^https?://.*\?(?:token|signature|x-amz-signature)=)",
    re.IGNORECASE,
)
_FORBIDDEN_JSON_KEYS = frozenset(
    {
        "signed_url",
        "signedurl",
        "access_token",
        "refresh_token",
        "id_token",
        "api_key",
        "apikey",
        "authorization",
        "service_role",
        "service_role_key",
        "supabase_secret_key",
        "private_key",
        "client_secret",
        "password",
        "secret_key",
        "raw_provider_response",
        "provider_raw_response",
        "raw_response",
        "image_bytes",
        "binary_data",
        "base64_image",
        "artifact_data",
    }
)


def extension_for_design_mime(content_type: AllowedDesignMime) -> str:
    """Returns normalized file extension matching Postgres & Storage bucket constraints."""
    return _MIME_TO_EXTENSION[content_type]


def build_generated_design_storage_path(
    *,
    user_id: UUID,
    project_id: UUID,
    room_id: UUID,
    generation_request_id: UUID,
    generated_design_id: UUID,
    content_type: AllowedDesignMime,
) -> str:
    """Builds canonical private `generated-designs` object key bound to ownership hierarchy."""
    ext = extension_for_design_mime(content_type)
    return f"{user_id}/{project_id}/{room_id}/{generation_request_id}/{generated_design_id}.{ext}"


def contains_forbidden_persistence_content(payload: Any) -> bool:
    """Recursively checks dicts/lists for credentials, signed URLs, or inline base64 blobs."""
    if isinstance(payload, dict):
        for key, value in payload.items():
            if str(key).strip().lower() in _FORBIDDEN_JSON_KEYS:
                return True
            if contains_forbidden_persistence_content(value):
                return True
        return False
    if isinstance(payload, (list, tuple)):
        return any(contains_forbidden_persistence_content(item) for item in payload)
    if isinstance(payload, str):
        return bool(_SIGNED_URL_STRING_RE.search(payload.strip()))
    return False


def assert_safe_persistence_json(payload: dict[str, Any], *, field_name: str, max_bytes: int = 131072) -> dict[str, Any]:
    """Validates bounded JSON dict free of secret keys, signed URLs, or raw binary data."""
    if not isinstance(payload, dict):
        raise PersistencePayloadUnsafeError(message=f"{field_name} must be a JSON object.")
    if contains_forbidden_persistence_content(payload):
        raise PersistencePayloadUnsafeError(
            message=f"{field_name} contains disallowed secret keys, signed URLs, or inline binary image data."
        )
    encoded_len = len(json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8"))
    if encoded_len > max_bytes:
        raise PersistencePayloadUnsafeError(
            message=f"{field_name} exceeds maximum permitted persistence size ({max_bytes} bytes)."
        )
    return payload


def compute_generation_request_fingerprint(
    *,
    room_id: UUID,
    room_image_version_id: UUID,
    room_analysis_id: UUID | None,
    interior_style_id: UUID | None,
    provider: str,
    model: str,
    prompt_fingerprint: str,
    requested_output_count: int,
    preference_snapshot: dict[str, Any],
) -> str:
    """Computes deterministic SHA-256 fingerprint for idempotency conflict detection."""
    canonical = {
        "room_id": str(room_id),
        "room_image_version_id": str(room_image_version_id),
        "room_analysis_id": str(room_analysis_id) if room_analysis_id else None,
        "interior_style_id": str(interior_style_id) if interior_style_id else None,
        "provider": provider.strip(),
        "model": model.strip(),
        "prompt_fingerprint": prompt_fingerprint.lower(),
        "requested_output_count": requested_output_count,
        "preference_snapshot": preference_snapshot,
    }
    raw = json.dumps(canonical, separators=(",", ":"), sort_keys=True).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


class RoomImageVersionRecord(BaseModel):
    """Typed database record for `public.room_image_versions`."""

    model_config = ConfigDict(frozen=True)

    id: UUID
    room_id: UUID
    project_id: UUID
    user_id: UUID
    version_number: int = Field(ge=1)
    storage_path: str
    content_type: AllowedDesignMime
    width: int | None = Field(default=None, ge=1)
    height: int | None = Field(default=None, ge=1)
    size_bytes: int | None = Field(default=None, ge=1)
    content_sha256: str | None = None
    is_legacy_backfill: bool = False
    is_current: bool
    superseded_at: datetime | None = None
    deleted_at: datetime | None = None
    created_at: datetime
    updated_at: datetime


class RoomAnalysisRecord(BaseModel):
    """Typed database record for `public.room_analyses`."""

    model_config = ConfigDict(frozen=True)

    id: UUID
    room_image_version_id: UUID
    room_id: UUID
    user_id: UUID
    provider: str
    model: str
    schema_version: str
    instruction_version: str
    provider_request_id: str | None = None
    analysis_data: dict[str, Any]
    image_suitability: SuitabilityStatus
    analysis_status: RoomAnalysisStatus
    failure_code: str | None = None
    processing_duration_ms: int = Field(ge=0)
    is_simulated: bool = False
    created_at: datetime


class DesignGenerationRequestRecord(BaseModel):
    """Typed database record for `public.design_generation_requests`."""

    model_config = ConfigDict(frozen=True)

    id: UUID
    user_id: UUID
    project_id: UUID
    room_id: UUID
    room_image_version_id: UUID
    room_analysis_id: UUID | None = None
    background_job_id: UUID | None = None
    interior_style_id: UUID | None = None
    provider: str
    model: str
    preference_snapshot: dict[str, Any]
    design_plan_snapshot: dict[str, Any]
    prompt_template_version: str
    style_definition_version: str
    prompt_package_schema_version: str
    generation_policy_version: str
    prompt_fingerprint: str
    requested_output_count: int = Field(ge=1, le=4)
    variation_mode: VariationMode = "single"
    idempotency_key: str | None = None
    request_fingerprint: str
    request_status: GenerationRequestStatus
    provider_request_id: str | None = None
    is_simulated: bool = False
    created_at: datetime
    updated_at: datetime


class GeneratedDesignRecord(BaseModel):
    """Typed database record for `public.generated_designs` (zero binaries or signed URLs)."""

    model_config = ConfigDict(frozen=True)

    id: UUID
    generation_request_id: UUID
    user_id: UUID
    project_id: UUID
    room_id: UUID
    room_image_version_id: UUID
    output_index: int = Field(ge=0, le=3)
    storage_path: str
    content_type: AllowedDesignMime
    width: int = Field(ge=1)
    height: int = Field(ge=1)
    size_bytes: int = Field(ge=1)
    content_sha256: str
    provider_output_id: str | None = None
    technical_validation_status: TechnicalStatus
    geometry_validation_status: GeometryStatus
    authoritative_geometry_evaluation_id: UUID | None = None
    publication_status: PublicationStatus
    is_saved: bool = False
    is_simulated: bool = False
    storage_verified_at: datetime | None = None
    deleted_at: datetime | None = None
    created_at: datetime
    updated_at: datetime


class GeometryEvaluationRecord(BaseModel):
    """Typed database record for `public.geometry_evaluations`."""

    model_config = ConfigDict(frozen=True)

    id: UUID
    generated_design_id: UUID
    user_id: UUID
    schema_version: str
    evaluation_policy_version: str
    evaluation_method: GeometryEvaluationMethodName
    acceptance_status: GeometryStatus
    provider: str | None = None
    model: str | None = None
    provider_request_id: str | None = None
    evaluation_data: dict[str, Any]
    processing_duration_ms: int = Field(ge=0)
    is_simulated: bool = False
    created_at: datetime


class DesignGenerationVariationRecord(BaseModel):
    """Typed database record for `public.design_generation_variations`."""

    model_config = ConfigDict(frozen=True)

    id: UUID
    generation_request_id: UUID
    user_id: UUID
    project_id: UUID
    room_id: UUID
    room_image_version_id: UUID
    variation_index: int = Field(ge=0, le=3)
    variation_directive_key: str | None = None
    interior_style_id: UUID | None = None
    preference_snapshot: dict[str, Any]
    design_plan_snapshot: dict[str, Any] = Field(default_factory=dict)
    prompt_template_version: str
    prompt_fingerprint: str | None = None
    provider_operation_id: UUID | None = None
    execution_status: VariationExecutionStatus = "queued"
    current_stage: str = "awaiting_worker"
    progress: int | None = Field(default=None, ge=0, le=100)
    geometry_validation_status: GeometryStatus = "not_evaluated"
    design_availability: str = "pending"
    design_id: UUID | None = None
    outcome_uncertain: bool = False
    error_code: str | None = None
    user_safe_error_message: str | None = None
    started_at: datetime | None = None
    completed_at: datetime | None = None
    created_at: datetime
    updated_at: datetime


class AIUsageRecord(BaseModel):
    """Typed database record for `public.ai_usage_records`."""

    model_config = ConfigDict(frozen=True)

    id: UUID
    user_id: UUID
    generation_request_id: UUID | None = None
    room_analysis_id: UUID | None = None
    geometry_evaluation_id: UUID | None = None
    operation_id: UUID
    attempt_number: int = Field(ge=1)
    operation_type: AIOperationCategory
    provider: str
    model: str
    provider_request_id: str | None = None
    operation_status: AIOperationOutcome
    usage_data: dict[str, Any]
    estimated_cost: Decimal | None = Field(default=None, ge=Decimal("0"))
    actual_cost: Decimal | None = Field(default=None, ge=Decimal("0"))
    billing_currency: str = Field(min_length=3, max_length=10)
    pricing_reference_version: str | None = None
    processing_duration_ms: int = Field(ge=0)
    is_simulated: bool = False
    created_at: datetime


class PersistGeneratedDesignInput(BaseModel):
    """Validated generated artifact input prior to atomic DB reservation & private upload."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    output_index: int = Field(ge=0, le=3)
    content_type: AllowedDesignMime
    width: int = Field(ge=1)
    height: int = Field(ge=1)
    size_bytes: int = Field(ge=1)
    content_sha256: str = Field(min_length=64, max_length=64)
    artifact_bytes: bytes = Field(min_length=1, repr=False)
    provider_output_id: str | None = Field(default=None, max_length=160)
    technical_validation_status: TechnicalStatus = "passed"
    target_publication_status: Literal["available", "private_review", "rejected"] = "private_review"
    is_simulated: bool = False

    @field_validator("content_sha256")
    @classmethod
    def _validate_sha(cls, value: str) -> str:
        cleaned = value.strip().lower()
        if not _SHA256_RE.fullmatch(cleaned):
            raise ValueError("content_sha256 must be a 64-char hex digest.")
        return cleaned

    @model_validator(mode="after")
    def _validate_bytes_match(self) -> PersistGeneratedDesignInput:
        if len(self.artifact_bytes) != self.size_bytes:
            raise ValueError("size_bytes must equal exact byte length of artifact_bytes.")
        actual_sha = hashlib.sha256(self.artifact_bytes).hexdigest()
        if actual_sha != self.content_sha256:
            raise ValueError("content_sha256 must match SHA-256 of artifact_bytes.")
        if self.target_publication_status == "available" and self.technical_validation_status not in (
            "passed",
            "passed_with_warnings",
        ):
            raise ValueError(
                "Outputs without passed/passed_with_warnings technical status cannot be published as available."
            )
        return self


class DesignPreviewSignedUrlResult(BaseModel):
    """Short-TTL authorized preview URL minted on demand without DB persistence or logging."""

    model_config = ConfigDict(frozen=True)

    design_id: UUID
    publication_status: PublicationStatus
    content_type: AllowedDesignMime
    expires_in_seconds: int = Field(ge=30, le=3600)
    signed_url: str = Field(min_length=8, repr=False)

    def __repr__(self) -> str:
        return (
            f"DesignPreviewSignedUrlResult(design_id={self.design_id}, "
            f"publication_status={self.publication_status!r}, "
            f"expires_in_seconds={self.expires_in_seconds})"
        )


class ReconciliationCandidateSummary(BaseModel):
    """Single DB/Storage discrepancy detected by reconciliation without auto-destruction."""

    model_config = ConfigDict(frozen=True)

    design_id: UUID
    user_id: UUID
    room_id: UUID
    storage_path: str
    publication_status: PublicationStatus
    storage_object_present: bool
    recommended_action: Literal[
        "inspect_or_mark_rejected",
        "retry_storage_delete_then_complete",
        "complete_deletion_record",
    ]


class ReconciliationReport(BaseModel):
    """Bounded dry-run or safe repair report for pending_storage & deletion_pending records."""

    model_config = ConfigDict(frozen=True)

    dry_run: bool
    older_than_seconds: int
    pending_storage_inspected: int = Field(ge=0)
    deletion_pending_inspected: int = Field(ge=0)
    candidates: tuple[ReconciliationCandidateSummary, ...] = ()
    repaired_design_ids: tuple[UUID, ...] = ()
