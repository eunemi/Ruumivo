"""Validation and normalization of AI image generation provider outputs."""

from __future__ import annotations

import base64
import binascii
import io
import warnings

import httpx
from PIL import Image

from app.ai.capabilities import ModelCapabilitySpec
from app.ai.contracts import AllowedImageMime, GeneratedImageArtifact, ImageGenerationResponse
from app.ai.errors import AIInvalidResponseError
from app.ai.generation.quality_checks import (
    assess_generated_output_quality,
    mark_duplicate_outputs,
)
from app.ai.generation.schemas import (
    GeneratedOutputItem,
    TechnicalValidationStatus,
)
from app.ai.media import fetch_verified_remote_image, validate_generated_image_output
from app.core.config import Settings

MAX_BASE64_EXPANSION_RATIO = 4 / 3


def _verify_metadata_absent(
    raw_bytes: bytes,
    *,
    provider: str,
    model_id: str,
    provider_request_id: str | None = None,
) -> None:
    """Confirms normalized generated image bytes retain zero EXIF/XMP/GPS metadata."""
    with warnings.catch_warnings():
        warnings.simplefilter("error", Image.DecompressionBombWarning)
        with Image.open(io.BytesIO(raw_bytes), formats=("JPEG", "PNG", "WEBP")) as img:
            exif = img.getexif()
            has_exif = bool(exif and len(exif) > 0)
            has_sensitive_info = bool(
                has_exif or "exif" in img.info or "gps" in img.info or "xmp" in img.info
            )
            if has_sensitive_info:
                raise AIInvalidResponseError(
                    message="Normalized generated output still contained residual metadata.",
                    provider=provider,
                    model_id=model_id,
                    provider_request_id=provider_request_id,
                )


def decode_base64_image_output(
    encoded_payload: str,
    *,
    settings: Settings,
    provider: str,
    model_id: str,
    provider_request_id: str | None = None,
) -> GeneratedImageArtifact:
    """Decodes and validates a base64-encoded generated image payload within strict byte limits."""
    cleaned = encoded_payload.strip()
    if not cleaned:
        raise AIInvalidResponseError(
            message="Provider returned an empty base64 image payload.",
            provider=provider,
            model_id=model_id,
            provider_request_id=provider_request_id,
        )

    max_bytes = min(settings.ai_generation_max_output_bytes, settings.ai_max_input_image_bytes)
    max_b64_chars = int(max_bytes * MAX_BASE64_EXPANSION_RATIO) + 16
    if len(cleaned) > max_b64_chars:
        raise AIInvalidResponseError(
            message="Encoded base64 image payload exceeds maximum permitted output size.",
            provider=provider,
            model_id=model_id,
            provider_request_id=provider_request_id,
        )

    try:
        raw_bytes = base64.b64decode(cleaned, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise AIInvalidResponseError(
            message="Provider returned malformed base64 image data.",
            provider=provider,
            model_id=model_id,
            provider_request_id=provider_request_id,
        ) from exc

    return validate_generated_image_output(
        raw_bytes,
        settings=settings,
        provider=provider,
        model_id=model_id,
        provider_request_id=provider_request_id,
        max_output_bytes=max_bytes,
    )


async def normalize_remote_image_output(
    remote_url: str,
    *,
    settings: Settings,
    allowed_hosts: tuple[str, ...],
    provider: str,
    model_id: str,
    http_client: httpx.AsyncClient | None = None,
    provider_request_id: str | None = None,
) -> GeneratedImageArtifact:
    """Safely fetches and validates a remote provider output URL via SSRF-hardened media fetch."""
    max_bytes = min(settings.ai_generation_max_output_bytes, settings.ai_max_input_image_bytes)
    return await fetch_verified_remote_image(
        remote_url,
        settings=settings,
        allowed_hosts=allowed_hosts,
        provider=provider,
        model_id=model_id,
        http_client=http_client,
        provider_request_id=provider_request_id,
        max_output_bytes=max_bytes,
        timeout_seconds=settings.resolved_generation_timeout_seconds,
    )


def validate_generation_outputs(
    response: ImageGenerationResponse,
    *,
    settings: Settings,
    capability: ModelCapabilitySpec,
    expected_output_count: int,
    expected_output_format: AllowedImageMime,
    reference_width: int,
    reference_height: int,
) -> tuple[tuple[GeneratedOutputItem, ...], TechnicalValidationStatus, tuple[str, ...]]:
    """Validates all generated images against byte, pixel, format, metadata, and quality rules."""
    if not response.images:
        raise AIInvalidResponseError(
            message="Image generation provider returned zero output images.",
            provider=response.provider,
            model_id=response.model_id,
            provider_request_id=response.provider_request_id,
        )

    max_allowed = min(
        expected_output_count,
        settings.resolved_generation_max_output_images,
        capability.max_outputs_per_request,
    )
    if len(response.images) > max_allowed:
        raise AIInvalidResponseError(
            message=(
                f"Provider returned {len(response.images)} images, exceeding permitted cap ({max_allowed})."
            ),
            provider=response.provider,
            model_id=response.model_id,
            provider_request_id=response.provider_request_id,
        )

    aggregate_warnings: list[str] = []
    if len(response.images) < expected_output_count:
        aggregate_warnings.append(
            f"Provider returned {len(response.images)} of {expected_output_count} requested variants."
        )

    max_bytes = min(settings.ai_generation_max_output_bytes, settings.ai_max_input_image_bytes)
    items: list[GeneratedOutputItem] = []

    for index, raw_artifact in enumerate(response.images):
        validated = validate_generated_image_output(
            raw_artifact.data,
            settings=settings,
            provider=response.provider,
            model_id=response.model_id,
            provider_request_id=response.provider_request_id,
            source_reference=raw_artifact.source_reference,
            max_output_bytes=max_bytes,
        )
        if validated.width * validated.height > settings.ai_generation_max_output_pixels:
            raise AIInvalidResponseError(
                message="Generated image pixel count exceeds AI_GENERATION_MAX_OUTPUT_PIXELS.",
                provider=response.provider,
                model_id=response.model_id,
                provider_request_id=response.provider_request_id,
            )
        if validated.content_type not in capability.supported_output_formats:
            raise AIInvalidResponseError(
                message=(
                    f"Generated output format '{validated.content_type}' is not supported by "
                    f"'{capability.provider}/{capability.model_id}'."
                ),
                provider=response.provider,
                model_id=response.model_id,
                provider_request_id=response.provider_request_id,
            )
        _verify_metadata_absent(
            validated.data,
            provider=response.provider,
            model_id=response.model_id,
            provider_request_id=response.provider_request_id,
        )

        safety_status = "not_evaluated" if response.is_simulated else "passed"
        quality = assess_generated_output_quality(
            validated,
            reference_width=reference_width,
            reference_height=reference_height,
            provider=response.provider,
            model_id=response.model_id,
            provider_request_id=response.provider_request_id,
            provider_safety_status=safety_status,
        )
        item_warnings = list(quality.warnings)
        if validated.content_type != expected_output_format:
            item_warnings.append(
                f"Generated output format '{validated.content_type}' differs from requested '{expected_output_format}'."
            )
            quality = quality.model_copy(
                update={
                    "technical_status": "passed_with_warnings",
                    "visual_review_status": "requires_review",
                    "warnings": tuple(item_warnings),
                }
            )

        aggregate_warnings.extend(quality.warnings)
        items.append(
            GeneratedOutputItem(
                output_index=index,
                content_type=validated.content_type,
                width=validated.width,
                height=validated.height,
                size_bytes=validated.size_bytes,
                sha256=validated.sha256,
                metadata_stripped=True,
                artifact_data=validated.data,
                temp_artifact_ref=None,
                quality=quality,
                is_duplicate_of_previous=False,
                source_reference=validated.source_reference,
            )
        )

    deduped_items, dup_warnings = mark_duplicate_outputs(items)
    aggregate_warnings.extend(dup_warnings)

    overall_status: TechnicalValidationStatus = (
        "passed_with_warnings" if aggregate_warnings else "passed"
    )
    return deduped_items, overall_status, tuple(aggregate_warnings)
