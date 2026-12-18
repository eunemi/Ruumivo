"""Technical image quality checks for generated design outputs (never fakes geometric verification)."""

from __future__ import annotations

from collections.abc import Sequence
import io
import warnings

from PIL import Image, ImageStat

from app.ai.contracts import GeneratedImageArtifact
from app.ai.errors import AIInvalidResponseError
from app.ai.generation.schemas import (
    AspectRatioCompatibility,
    GeneratedOutputItem,
    GenerationQualityMetrics,
    ProviderSafetyStatus,
)

MIN_CHANNEL_VARIANCE_STDDEV = 1.5
MAX_ASPECT_RATIO_DELTA = 0.35
WARN_ASPECT_RATIO_DELTA = 0.10


def assess_generated_output_quality(
    artifact: GeneratedImageArtifact,
    *,
    reference_width: int,
    reference_height: int,
    provider: str,
    model_id: str,
    provider_request_id: str | None = None,
    provider_safety_status: ProviderSafetyStatus = "not_evaluated",
) -> GenerationQualityMetrics:
    """Evaluates generated output technical quality, rejecting blank/uniform/distorted artifacts.

    Always sets geometry_validation_status='not_evaluated' because PART 12.6 structural
    geometry equivalence assessment is outside this pipeline stage.
    """
    with warnings.catch_warnings():
        warnings.simplefilter("error", Image.DecompressionBombWarning)
        with Image.open(io.BytesIO(artifact.data), formats=("JPEG", "PNG", "WEBP")) as img:
            rgb = img.convert("RGB")
            try:
                stats = ImageStat.Stat(rgb)
                stddevs = [float(val) for val in stats.stddev]
            finally:
                rgb.close()

    min_stddev = min(stddevs) if stddevs else 0.0
    max_stddev = max(stddevs) if stddevs else 0.0
    mean_stddev = sum(stddevs) / len(stddevs) if stddevs else 0.0

    if max_stddev < MIN_CHANNEL_VARIANCE_STDDEV:
        raise AIInvalidResponseError(
            message="Generated image appears blank or visually uniform and cannot be accepted.",
            provider=provider,
            model_id=model_id,
            provider_request_id=provider_request_id,
        )

    ref_ratio = reference_width / float(reference_height)
    out_ratio = artifact.width / float(artifact.height)
    aspect_delta = abs(out_ratio - ref_ratio) / ref_ratio

    if aspect_delta > MAX_ASPECT_RATIO_DELTA:
        raise AIInvalidResponseError(
            message=(
                "Generated image aspect ratio diverges unacceptably from the original room photograph."
            ),
            provider=provider,
            model_id=model_id,
            provider_request_id=provider_request_id,
        )

    warnings_list: list[str] = []
    aspect_compatibility: AspectRatioCompatibility = "compatible"
    if aspect_delta > WARN_ASPECT_RATIO_DELTA:
        aspect_compatibility = "minor_shift"
        warnings_list.append(
            f"Generated output aspect ratio shifted by {aspect_delta:.0%} relative to reference room."
        )
    if artifact.width < int(reference_width * 0.5) or artifact.height < int(reference_height * 0.5):
        warnings_list.append(
            "Generated output resolution is less than half of the source reference dimensions."
        )

    status = "passed_with_warnings" if warnings_list else "passed"
    visual_status = "requires_review" if warnings_list else "not_evaluated"
    return GenerationQualityMetrics(
        technical_status=status,
        geometry_validation_status="not_evaluated",
        structural_review_status="not_evaluated",
        visual_review_status=visual_status,
        provider_safety_status=provider_safety_status,
        aspect_ratio_compatibility=aspect_compatibility,
        output_width=artifact.width,
        output_height=artifact.height,
        aspect_ratio_delta=round(aspect_delta, 4),
        min_channel_stddev=round(min_stddev, 4),
        mean_channel_stddev=round(mean_stddev, 4),
        warnings=tuple(warnings_list),
    )


def mark_duplicate_outputs(
    items: Sequence[GeneratedOutputItem],
) -> tuple[tuple[GeneratedOutputItem, ...], tuple[str, ...]]:
    """Detects identical generated artifacts across multi-image batches without hiding duplicates."""
    seen_hashes: set[str] = set()
    updated: list[GeneratedOutputItem] = []
    warnings_list: list[str] = []

    for item in items:
        is_duplicate = item.sha256 in seen_hashes
        seen_hashes.add(item.sha256)
        if is_duplicate:
            warnings_list.append(
                f"Output variant {item.output_index} duplicates an earlier image payload."
            )
            item = item.model_copy(update={"is_duplicate_of_previous": True})
        updated.append(item)

    return tuple(updated), tuple(warnings_list)
