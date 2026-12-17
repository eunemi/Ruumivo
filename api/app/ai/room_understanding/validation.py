"""Validation, anti-injection hygiene, deterministic pixel colors, and mandatory rules."""

from __future__ import annotations

from collections.abc import Iterable
import io
import math
import re
from typing import Any

from PIL import Image

from app.ai.contracts import TrustedImageInput, parse_untrusted_structured_json
from app.ai.errors import AIInvalidResponseError
from app.ai.room_understanding.schemas import (
    DominantColorObservation,
    ImageSuitabilityAssessment,
    MandatoryPreservationRule,
    RoomTypeComparison,
    SuitabilityOutcome,
    VisionRoomAnalysisOutput,
)
from app.schemas.rooms import RoomType

MANDATORY_APPLICATION_PRESERVATION_RULES: tuple[MandatoryPreservationRule, ...] = (
    MandatoryPreservationRule(
        rule_id="preserve_windows",
        category="window_locations",
        instruction="Preserve visible window locations, counts, proportions, and natural daylight orientation.",
    ),
    MandatoryPreservationRule(
        rule_id="preserve_doors",
        category="door_locations",
        instruction="Preserve visible door locations, archways, corridors, and entry frames.",
    ),
    MandatoryPreservationRule(
        rule_id="preserve_camera_perspective",
        category="camera_perspective",
        instruction="Preserve the original camera angle, horizon level, and perspective vanishing lines.",
    ),
    MandatoryPreservationRule(
        rule_id="preserve_wall_boundaries",
        category="wall_boundaries",
        instruction="Preserve recognizable perimeter wall positions, corners, and structural planes.",
    ),
    MandatoryPreservationRule(
        rule_id="preserve_ceiling_structure",
        category="ceiling_structure",
        instruction="Preserve visible ceiling geometry, soffits, beams, and permanent ceiling structure.",
    ),
    MandatoryPreservationRule(
        rule_id="preserve_floor_boundaries",
        category="floor_boundaries",
        instruction="Preserve visible floor plane boundaries without expanding or shrinking the footprint.",
    ),
    MandatoryPreservationRule(
        rule_id="preserve_fixed_features",
        category="fixed_architectural_features",
        instruction="Preserve visible fixed architectural elements such as columns, built-in alcoves, and staircases.",
    ),
    MandatoryPreservationRule(
        rule_id="no_unsupported_openings",
        category="no_unsupported_openings",
        instruction="Do not add unverified exterior windows, balconies, doors, or structural removals.",
    ),
    MandatoryPreservationRule(
        rule_id="preserve_room_proportions",
        category="room_proportions",
        instruction="Do not alter recognizable room proportions or spatial scale.",
    ),
)

ROOM_ANALYSIS_DISCLAIMER = (
    "Room observations and dominant color samples are visual interpretations from a single photograph "
    "and are affected by lighting, shadows, white balance, occlusion, and JPEG compression. They do not "
    "represent a professional architectural survey, structural/electrical inspection, exact measurements, "
    "commercial paint codes, or verified material authenticity."
)

_INJECTION_OR_CODE_RE = re.compile(
    r"(?:<script|</script|javascript:|<tool_call|ignore\s+previous\s+instructions|"
    r"override\s+mandatory|reveal\s+system\s+prompt|https?://|rm\s+-rf|\beval\(|\bexec\()",
    flags=re.IGNORECASE,
)
_SENSITIVE_PII_RE = re.compile(
    r"(?:[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}|"
    r"\b\d{4}[\s-]\d{4}[\s-]\d{4}\b|\b\d{3}-\d{2}-\d{4}\b|"
    r"\+\d{1,3}[\s-]?\d{6,12}|"
    r"\b(?:homeowner\s+name|resident\s+name|passport\s+(?:no|number)|aadhaar\s+number)\b)",
    flags=re.IGNORECASE,
)
_UNSUPPORTED_MEASUREMENT_RE = re.compile(
    r"(?:\b\d+(?:\.\d+)?\s*(?:x\s*\d+(?:\.\d+)?\s*)?"
    r"(?:sq\.?\s*ft|sqft|square\s+feet|square\s+foot|square\s+meters|sq\.?\s*m|sqm|"
    r"meters|metres|feet|foot|ft|cm|mm|inches|inch)\b|"
    r"\b(?:load[\s-]*bearing|structural\s+demolition|knock\s+down\s+(?:this|the)\s+wall|"
    r"tear\s+down\s+(?:this|the)\s+wall|electrical\s+capacity|rewire|\d+\s*(?:amps|volts|watts))\b)",
    flags=re.IGNORECASE,
)
_COMMERCIAL_PRICE_RE = re.compile(
    r"(?:\b(?:mrp|buy\s+now|add\s+to\s+cart|product\s+price)\b|"
    r"(?:₹|rs\.?|inr)\s*\d{3,}|\$\s*\d{2,})",
    flags=re.IGNORECASE,
)

_INTERIOR_COLOR_PALETTE: tuple[tuple[str, tuple[int, int, int]], ...] = (
    ("Warm Ivory", (248, 246, 240)),
    ("Soft Beige", (239, 233, 223)),
    ("Warm Cream", (235, 224, 204)),
    ("Off-White", (245, 245, 242)),
    ("Sand Taupe", (196, 180, 158)),
    ("Warm Gray", (148, 146, 140)),
    ("Cool Gray", (150, 158, 166)),
    ("Deep Charcoal", (45, 48, 43)),
    ("Deep Olive", (70, 84, 66)),
    ("Sage Green", (134, 150, 128)),
    ("Muted Terracotta", (197, 139, 112)),
    ("Warm Teak Brown", (138, 92, 58)),
    ("Dark Walnut", (74, 50, 36)),
    ("Soft Blue", (142, 168, 192)),
    ("MutedNavy", (48, 66, 92)),
)


def _iter_strings(obj: Any) -> Iterable[str]:
    if isinstance(obj, str):
        yield obj
    elif isinstance(obj, dict):
        for val in obj.values():
            yield from _iter_strings(val)
    elif isinstance(obj, (list, tuple)):
        for item in obj:
            yield from _iter_strings(item)


def _closest_color_name(rgb: tuple[int, int, int]) -> str:
    r, g, b = rgb
    best_name = "Neutral Tone"
    best_dist = float("inf")
    for name, (pr, pg, pb) in _INTERIOR_COLOR_PALETTE:
        dist = math.sqrt((r - pr) ** 2 + (g - pg) ** 2 + (b - pb) ** 2)
        if dist < best_dist:
            best_dist = dist
            best_name = name
    return best_name.replace("MutedNavy", "Muted Navy")


def extract_deterministic_pixel_colors(
    image: TrustedImageInput,
    *,
    max_colors: int = 4,
) -> tuple[DominantColorObservation, ...]:
    """Computes approximate pixel-derived dominant frame colors using Pillow median-cut quantization."""
    with Image.open(io.BytesIO(image.data)) as img:
        rgb_img = img.convert("RGB")
        try:
            rgb_img.thumbnail((64, 64))
            quantized = rgb_img.quantize(colors=6, method=Image.Quantize.MEDIANCUT)
            try:
                palette_raw = quantized.getpalette() or []
                counts = quantized.getcolors(maxcolors=16) or []
            finally:
                quantized.close()
        finally:
            rgb_img.close()

    sorted_counts = sorted(counts, key=lambda pair: pair[0], reverse=True)
    results: list[DominantColorObservation] = []
    chosen_rgbs: list[tuple[int, int, int]] = []

    for _, color_index in sorted_counts:
        base = int(color_index) * 3
        if base + 2 >= len(palette_raw):
            continue
        rgb = (int(palette_raw[base]), int(palette_raw[base + 1]), int(palette_raw[base + 2]))
        # Skip near-identical shades so output represents visually distinct regions.
        if any(
            math.sqrt((rgb[0] - r2) ** 2 + (rgb[1] - g2) ** 2 + (rgb[2] - b2) ** 2) < 28.0
            for (r2, g2, b2) in chosen_rgbs
        ):
            continue
        chosen_rgbs.append(rgb)
        results.append(
            DominantColorObservation(
                color_name=_closest_color_name(rgb),
                approximate_hex=f"#{rgb[0]:02X}{rgb[1]:02X}{rgb[2]:02X}",
                associated_surface_or_object="sampled_frame_pixels",
                source="deterministic_pixel_sample",
                uncertainty_note="Pixel sample varies with lighting, shadows, and camera white balance.",
            )
        )
        if len(results) >= max_colors:
            break

    return tuple(results)


def validate_and_normalize_analysis(
    raw_payload: str | dict[str, Any],
    *,
    provider: str,
    model_id: str,
    provider_request_id: str | None = None,
) -> VisionRoomAnalysisOutput:
    """Validates raw vision output cleanly and enforces anti-injection and coherence rules."""
    parsed = parse_untrusted_structured_json(
        raw_payload,
        schema_model=VisionRoomAnalysisOutput,
        provider=provider,
        model_id=model_id,
        provider_request_id=provider_request_id,
    )

    # Enforce strict content hygiene and prohibit ungrounded inferences across all fields.
    dumped = parsed.model_dump()
    for text_val in _iter_strings(dumped):
        if _INJECTION_OR_CODE_RE.search(text_val):
            raise AIInvalidResponseError(
                message="Vision response rejected due to unsafe instruction, script, or URL text.",
                provider=provider,
                model_id=model_id,
                provider_request_id=provider_request_id,
            )
        if _SENSITIVE_PII_RE.search(text_val):
            raise AIInvalidResponseError(
                message="Vision response rejected because it contained sensitive personal identifiers.",
                provider=provider,
                model_id=model_id,
                provider_request_id=provider_request_id,
            )
        if _UNSUPPORTED_MEASUREMENT_RE.search(text_val):
            raise AIInvalidResponseError(
                message="Vision response contained unsupported physical dimensions or structural/electrical claims.",
                provider=provider,
                model_id=model_id,
                provider_request_id=provider_request_id,
            )
        if _COMMERCIAL_PRICE_RE.search(text_val):
            raise AIInvalidResponseError(
                message="Vision response contained unsupported commercial pricing or store references.",
                provider=provider,
                model_id=model_id,
                provider_request_id=provider_request_id,
            )

    # Reject irreconcilable internal contradictions while safely tightening optimistic suitability.
    issues = set(parsed.image_quality.issues)
    desc_lower = parsed.room_description.lower()

    if parsed.image_quality.suitability == "suitable" and (
        "non_room_photograph" in issues or "multiple_unrelated_scenes" in issues
    ):
        raise AIInvalidResponseError(
            message="Vision response claimed suitability despite non-room or multi-scene issues.",
            provider=provider,
            model_id=model_id,
            provider_request_id=provider_request_id,
        )

    if (
        "non_room_photograph" in issues
        and parsed.room_type.detected_room_type != "unknown"
        and parsed.image_quality.suitability != "unsuitable"
    ):
        raise AIInvalidResponseError(
            message="Vision response assigned a valid room classification to a non-room photograph.",
            provider=provider,
            model_id=model_id,
            provider_request_id=provider_request_id,
        )

    opening_types = {op.opening_type for op in parsed.openings}
    if "no windows" in desc_lower and "window" in opening_types:
        raise AIInvalidResponseError(
            message="Vision response contained contradictory window absence and window observations.",
            provider=provider,
            model_id=model_id,
            provider_request_id=provider_request_id,
        )
    if "no doors" in desc_lower and bool(opening_types & {"door", "sliding_glass_door"}):
        raise AIInvalidResponseError(
            message="Vision response contained contradictory door absence and door observations.",
            provider=provider,
            model_id=model_id,
            provider_request_id=provider_request_id,
        )

    # Tighten semantic suitability deterministically when material image limitations are flagged.
    adjusted_suitability: SuitabilityOutcome = parsed.image_quality.suitability
    limitations = list(parsed.analysis_limitations)
    if adjusted_suitability == "suitable" and bool(
        issues
        & {
            "severe_blur",
            "insufficient_lighting",
            "heavy_occlusion",
            "insufficient_architectural_context",
            "extreme_perspective_distortion",
        }
    ):
        if "severe_blur" in issues and "insufficient_lighting" in issues:
            adjusted_suitability = "unsuitable"
        else:
            adjusted_suitability = "limited"
        limitation_note = (
            "Suitability tightened conservatively due to reported visibility/lighting limitations."
        )
        if limitation_note not in limitations and len(limitations) < 12:
            limitations.append(limitation_note)

        updated_quality = ImageSuitabilityAssessment(
            suitability=adjusted_suitability,
            issues=parsed.image_quality.issues,
            assessment_summary=parsed.image_quality.assessment_summary,
            guidance_for_user=parsed.image_quality.guidance_for_user,
        )
        return parsed.model_copy(
            update={
                "image_quality": updated_quality,
                "analysis_limitations": limitations,
            }
        )

    return parsed


def build_room_type_comparison(
    *,
    user_selected_room_type: RoomType,
    output: VisionRoomAnalysisOutput,
) -> RoomTypeComparison:
    """Preserves caller-selected room_type cleanly while flagging any detected mismatch."""
    detected = output.room_type.detected_room_type
    if detected == user_selected_room_type:
        return RoomTypeComparison(
            user_selected_room_type=user_selected_room_type,
            detected_room_type=detected,
            matches_user_selection=True,
            mismatch_note=None,
        )
    if detected == "unknown":
        return RoomTypeComparison(
            user_selected_room_type=user_selected_room_type,
            detected_room_type=detected,
            matches_user_selection=False,
            mismatch_note=(
                "Visual context was insufficient to confirm room type independently; "
                "preserving user-selected room_type."
            ),
        )
    return RoomTypeComparison(
        user_selected_room_type=user_selected_room_type,
        detected_room_type=detected,
        matches_user_selection=False,
        mismatch_note=(
            f"Detected room_type '{detected}' differs from user-selected "
            f"'{user_selected_room_type}'; user selection preserved unchanged."
        ),
    )
