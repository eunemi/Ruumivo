"""Aspect-preserving, non-cropping reference photograph preparation for AI image generation."""

from __future__ import annotations

import hashlib
import io
import warnings

from PIL import Image

from app.ai.capabilities import ModelCapabilitySpec
from app.ai.contracts import AllowedImageMime, TrustedImageInput
from app.ai.errors import AIInvalidInputError
from app.ai.generation.schemas import PreparedReferenceMetadata
from app.ai.media import validate_trusted_input_image
from app.core.config import Settings
from app.core.errors import ImageStateConflictError

_COMMON_ASPECT_RATIOS: tuple[tuple[str, float], ...] = (
    ("1:1", 1.0),
    ("4:3", 4.0 / 3.0),
    ("3:4", 3.0 / 4.0),
    ("3:2", 3.0 / 2.0),
    ("2:3", 2.0 / 3.0),
    ("16:9", 16.0 / 9.0),
    ("9:16", 9.0 / 16.0),
)

_MIME_TO_PILLOW_FORMAT: dict[AllowedImageMime, tuple[str, dict[str, int]]] = {
    "image/jpeg": ("JPEG", {"quality": 92}),
    "image/png": ("PNG", {"compress_level": 6}),
    "image/webp": ("WEBP", {"quality": 92}),
}


def compute_aspect_ratio_label(width: int, height: int) -> tuple[float, str]:
    """Computes exact ratio and closest standard label without cropping or distortion."""
    ratio = width / float(height)
    nearest_label, nearest_val = min(
        _COMMON_ASPECT_RATIOS,
        key=lambda item: abs(item[1] - ratio) / ratio,
    )
    if abs(nearest_val - ratio) / ratio <= 0.08:
        return ratio, nearest_label
    return ratio, f"{width}:{height}"


def _resize_preserving_aspect_no_crop(
    image: TrustedImageInput,
    *,
    max_edge: int,
) -> bytes:
    """Downscales image proportionally with LANCZOS resampling and strips all metadata."""
    target_format, save_kwargs = _MIME_TO_PILLOW_FORMAT[image.content_type]
    with warnings.catch_warnings():
        warnings.simplefilter("error", Image.DecompressionBombWarning)
        with Image.open(io.BytesIO(image.data), formats=("JPEG", "PNG", "WEBP")) as src:
            longest = max(src.size)
            if longest <= max_edge:
                return image.data
            scale = max_edge / float(longest)
            new_width = max(1, round(src.width * scale))
            new_height = max(1, round(src.height * scale))
            resized = src.resize((new_width, new_height), Image.Resampling.LANCZOS)
            try:
                out_img = (
                    resized.convert("RGB")
                    if target_format == "JPEG" and resized.mode != "RGB"
                    else resized
                )
                buf = io.BytesIO()
                out_img.save(buf, format=target_format, **save_kwargs)
                return buf.getvalue()
            finally:
                resized.close()


def prepare_reference_image(
    raw_bytes: bytes,
    *,
    settings: Settings,
    capability: ModelCapabilitySpec,
    expected_source_sha256: str,
    requested_aspect_ratio: str | None = None,
    max_reference_edge: int | None = None,
) -> tuple[TrustedImageInput, PreparedReferenceMetadata]:
    """Validates source bytes, verifies SHA-256 identity, and prepares a non-cropped reference image."""
    source_image = validate_trusted_input_image(
        raw_bytes,
        settings=settings,
        capability_max_bytes=capability.max_input_image_bytes,
        require_stripped_metadata=True,
    )

    if source_image.sha256 != expected_source_sha256.lower():
        raise ImageStateConflictError(
            message="Room photograph SHA-256 changed since analysis/prompt generation; stale source rejected."
        )

    if source_image.content_type not in capability.supported_input_formats:
        raise AIInvalidInputError(
            message=(
                f"Reference image format '{source_image.content_type}' is not supported by "
                f"'{capability.provider}/{capability.model_id}'."
            ),
            provider=capability.provider,
            model_id=capability.model_id,
        )

    limitations: list[str] = []
    prepared = source_image
    was_resized = False

    if max_reference_edge is not None and max(source_image.width, source_image.height) > max_reference_edge:
        resized_bytes = _resize_preserving_aspect_no_crop(
            source_image,
            max_edge=max_reference_edge,
        )
        prepared = validate_trusted_input_image(
            resized_bytes,
            settings=settings,
            capability_max_bytes=capability.max_input_image_bytes,
            require_stripped_metadata=True,
        )
        # Re-verify digest matches computed resized bytes and preserve aspect without crop/padding.
        expected_resized_digest = hashlib.sha256(resized_bytes).hexdigest()
        if prepared.sha256 != expected_resized_digest:
            raise AIInvalidInputError(
                message="Prepared reference image integrity check failed after resize."
            )
        was_resized = True
        limitations.append(
            f"Reference image proportionally downscaled to max edge {max_reference_edge}px without cropping."
        )

    ratio, ratio_label = compute_aspect_ratio_label(prepared.width, prepared.height)
    if requested_aspect_ratio is not None and requested_aspect_ratio != ratio_label:
        limitations.append(
            f"Requested aspect ratio '{requested_aspect_ratio}' differs from source aspect ratio '{ratio_label}'."
        )

    metadata = PreparedReferenceMetadata(
        width=prepared.width,
        height=prepared.height,
        content_type=prepared.content_type,
        size_bytes=prepared.size_bytes,
        sha256=prepared.sha256,
        aspect_ratio=round(ratio, 4),
        aspect_ratio_label=ratio_label,
        was_resized=was_resized,
        crop_applied=False,
        padding_applied=False,
        limitations_noted=tuple(limitations),
    )
    return prepared, metadata
