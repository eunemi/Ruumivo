"""Provider-independent contracts for AI room vision analysis and image generation."""

from __future__ import annotations

import json
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

from app.ai.errors import AIInvalidInputError, AIInvalidResponseError
from app.ai.usage import AIUsageMetadata

AllowedImageMime = Literal["image/jpeg", "image/png", "image/webp"]


class TrustedImageInput(BaseModel):
    """Validated, size-bounded image payload originating strictly from trusted backend services.

    Does not store remote URLs or user secrets; custom __repr__ suppresses raw binary bytes.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    data: bytes = Field(min_length=1, repr=False)
    content_type: AllowedImageMime
    width: int = Field(ge=1)
    height: int = Field(ge=1)
    size_bytes: int = Field(ge=1)
    sha256: str = Field(min_length=64, max_length=64)
    metadata_stripped: bool = True

    def __repr__(self) -> str:
        return (
            f"TrustedImageInput(content_type={self.content_type!r}, width={self.width}, "
            f"height={self.height}, size_bytes={self.size_bytes}, sha256={self.sha256[:12]}...)"
        )


def _validate_safe_instructions(value: str, *, field_name: str = "instructions") -> str:
    cleaned = value.strip()
    if not cleaned:
        raise ValueError(f"{field_name} must not be empty.")
    if "\x00" in cleaned:
        raise ValueError(f"{field_name} must not contain NUL bytes.")
    return cleaned


class VisionAnalysisRequest(BaseModel):
    """Provider-independent request contract for future room vision understanding."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    request_id: str = Field(min_length=4, max_length=128)
    image: TrustedImageInput
    instructions: str = Field(min_length=1, max_length=8000)
    response_json_schema: dict[str, Any] = Field(min_length=1)
    model_id: str = Field(min_length=2, max_length=80)
    timeout_seconds: float = Field(gt=0.0, le=600.0)
    temperature: float | None = Field(default=None, ge=0.0, le=1.0)

    @field_validator("instructions")
    @classmethod
    def _clean_instructions(cls, value: str) -> str:
        return _validate_safe_instructions(value, field_name="instructions")


class VisionAnalysisResponse(BaseModel):
    """Normalized response returned by VisionProvider adapters.

    All returned structured_output remains untrusted model content until domain schema validation.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    provider: str = Field(min_length=1, max_length=80)
    model_id: str = Field(min_length=1, max_length=80)
    provider_request_id: str | None = Field(default=None, max_length=160)
    structured_output: dict[str, Any]
    usage: AIUsageMetadata
    duration_ms: int = Field(ge=0)
    status: Literal["succeeded"] = "succeeded"
    is_simulated: bool = False


class ImageGenerationRequest(BaseModel):
    """Provider-independent request contract for architectural room redesign generation."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    request_id: str = Field(min_length=4, max_length=128)
    reference_image: TrustedImageInput
    instructions: str = Field(min_length=1, max_length=8000)
    model_id: str = Field(min_length=2, max_length=80)
    timeout_seconds: float = Field(gt=0.0, le=600.0)
    output_count: int = Field(default=1, ge=1, le=3)
    output_format: AllowedImageMime = "image/jpeg"
    aspect_ratio: str | None = Field(default=None, max_length=16)
    target_resolution: str | None = Field(default=None, max_length=32)
    negative_prompt: str | None = Field(default=None, max_length=2000)
    mask_image: TrustedImageInput | None = None
    seed: int | None = Field(default=None, ge=0, le=2**31 - 1)
    conditioning_strength: float | None = Field(default=None, gt=0.0, le=1.0)
    depth_map_image: TrustedImageInput | None = None
    edge_map_image: TrustedImageInput | None = None

    @field_validator("instructions")
    @classmethod
    def _clean_instructions(cls, value: str) -> str:
        return _validate_safe_instructions(value, field_name="instructions")

    @field_validator("negative_prompt")
    @classmethod
    def _clean_negative_prompt(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return _validate_safe_instructions(value, field_name="negative_prompt")


class GeneratedImageArtifact(BaseModel):
    """Validated, size-bounded generated image payload with custom repr hiding binary data."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    data: bytes = Field(min_length=1, repr=False)
    content_type: AllowedImageMime
    width: int = Field(ge=1)
    height: int = Field(ge=1)
    size_bytes: int = Field(ge=1)
    sha256: str = Field(min_length=64, max_length=64)
    source_reference: str | None = Field(default=None, max_length=256)

    def __repr__(self) -> str:
        return (
            f"GeneratedImageArtifact(content_type={self.content_type!r}, width={self.width}, "
            f"height={self.height}, size_bytes={self.size_bytes}, sha256={self.sha256[:12]}...)"
        )


class ImageGenerationResponse(BaseModel):
    """Normalized response returned by ImageGenerationProvider adapters."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    provider: str = Field(min_length=1, max_length=80)
    model_id: str = Field(min_length=1, max_length=80)
    provider_request_id: str | None = Field(default=None, max_length=160)
    images: tuple[GeneratedImageArtifact, ...] = Field(min_length=1, max_length=3)
    usage: AIUsageMetadata
    duration_ms: int = Field(ge=0)
    status: Literal["succeeded"] = "succeeded"
    is_simulated: bool = False


def parse_untrusted_structured_json[ModelT: BaseModel](
    raw_payload: str | dict[str, Any],
    *,
    schema_model: type[ModelT],
    provider: str,
    model_id: str,
    provider_request_id: str | None = None,
) -> ModelT:
    """Validates raw model text/JSON strictly against an internal Pydantic response schema.

    Treats all model-generated output as untrusted content and rejects unexpected fields
    or invalid JSON cleanly without exposing raw payload text.
    """
    decoded: Any
    if isinstance(raw_payload, str):
        stripped = raw_payload.strip()
        if not stripped:
            raise AIInvalidResponseError(
                message="Vision provider returned an empty structured response.",
                provider=provider,
                model_id=model_id,
                provider_request_id=provider_request_id,
            )
        try:
            decoded = json.loads(stripped)
        except json.JSONDecodeError as exc:
            raise AIInvalidResponseError(
                message="Vision provider returned malformed JSON content.",
                provider=provider,
                model_id=model_id,
                provider_request_id=provider_request_id,
            ) from exc
    else:
        decoded = raw_payload

    if not isinstance(decoded, dict):
        raise AIInvalidResponseError(
            message="Vision provider structured response must be a JSON object.",
            provider=provider,
            model_id=model_id,
            provider_request_id=provider_request_id,
        )

    try:
        return schema_model.model_validate(decoded)
    except ValidationError as exc:
        raise AIInvalidResponseError(
            message="Vision provider output failed expected structured schema validation.",
            provider=provider,
            model_id=model_id,
            provider_request_id=provider_request_id,
        ) from exc


def validate_request_has_no_remote_urls(instructions: str) -> None:
    """Rejects accidental injection of raw URLs inside trusted internal prompt wrappers where disallowed."""
    lowered = instructions.lower()
    if "supabase.co/storage/v1/object/sign" in lowered or "token=" in lowered:
        raise AIInvalidInputError(
            message="AI prompt instructions must not embed temporary signed storage URLs or tokens."
        )
