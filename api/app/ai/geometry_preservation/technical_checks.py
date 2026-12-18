"""Technical compatibility and perspective assessment without raw-pixel MSE/SSIM claims."""

from __future__ import annotations

from app.ai.geometry_preservation.schemas import (
    CameraPerspectiveAssessment,
    GeneratedImageObservations,
    PerspectiveConsistencyLevel,
    StructuralBaseline,
    TechnicalGeometryCompatibility,
)

MINOR_ASPECT_DELTA = 0.10
STRETCH_OR_CROP_ASPECT_DELTA = 0.25


def _has_orientation_mismatch(orig_w: int, orig_h: int, gen_w: int, gen_h: int) -> bool:
    if orig_w == orig_h or gen_w == gen_h:
        return False
    return (orig_w > orig_h) != (gen_w > gen_h)


def evaluate_technical_and_perspective_compatibility(
    *,
    baseline: StructuralBaseline,
    generated_width: int | None,
    generated_height: int | None,
    is_valid_image: bool,
    generated_observations: GeneratedImageObservations | None,
) -> tuple[TechnicalGeometryCompatibility, CameraPerspectiveAssessment]:
    """Evaluates image dimensions, aspect delta, orientation, and perspective evidence."""
    if not is_valid_image or generated_width is None or generated_height is None:
        tech = TechnicalGeometryCompatibility(
            is_valid_image=is_valid_image,
            original_width=baseline.original_width,
            original_height=baseline.original_height,
            generated_width=generated_width,
            generated_height=generated_height,
            aspect_ratio_delta=None,
            aspect_ratio_compatible=False,
            orientation_consistent=False,
            suspected_stretching=False,
            suspected_cropping=False,
            warnings=("Generated image dimensions unavailable or invalid for compatibility evaluation.",),
        )
        persp = CameraPerspectiveAssessment(
            status="not_evaluated",
            aspect_ratio_compatible=False,
            aspect_ratio_delta=None,
            orientation_consistent=False,
            suspected_crop_or_stretch=False,
            major_shift_detected=False,
            notes="Perspective could not be evaluated because valid generated dimensions were missing.",
            limitations=("Generated output dimensions missing or invalid.",),
        )
        return tech, persp

    orig_ratio = baseline.original_width / float(baseline.original_height)
    gen_ratio = generated_width / float(generated_height)
    aspect_delta = round(abs(gen_ratio - orig_ratio) / orig_ratio, 4)
    orientation_ok = not _has_orientation_mismatch(
        baseline.original_width, baseline.original_height, generated_width, generated_height
    )
    suspected_stretch = aspect_delta > STRETCH_OR_CROP_ASPECT_DELTA or not orientation_ok
    suspected_crop = MINOR_ASPECT_DELTA < aspect_delta <= STRETCH_OR_CROP_ASPECT_DELTA
    aspect_ok = aspect_delta <= STRETCH_OR_CROP_ASPECT_DELTA and orientation_ok

    warnings: list[str] = []
    if not orientation_ok:
        warnings.append("Landscape/portrait orientation flipped relative to source room photograph.")
    if suspected_stretch:
        warnings.append(
            f"Severe aspect ratio divergence ({aspect_delta:.0%}) suggests unintended stretching or heavy crop."
        )
    elif suspected_crop:
        warnings.append(
            f"Moderate aspect ratio difference ({aspect_delta:.0%}) suggests partial frame cropping or framing shift."
        )
    elif (generated_width, generated_height) != (baseline.original_width, baseline.original_height):
        warnings.append(
            f"Output resolution ({generated_width}x{generated_height}) differs from source "
            f"({baseline.original_width}x{baseline.original_height}) while preserving aspect ratio."
        )

    tech = TechnicalGeometryCompatibility(
        is_valid_image=True,
        original_width=baseline.original_width,
        original_height=baseline.original_height,
        generated_width=generated_width,
        generated_height=generated_height,
        aspect_ratio_delta=aspect_delta,
        aspect_ratio_compatible=aspect_ok,
        orientation_consistent=orientation_ok,
        suspected_stretching=suspected_stretch,
        suspected_cropping=suspected_crop,
        warnings=tuple(warnings),
    )

    limitations: list[str] = [
        "Matching aspect ratios alone do not prove matching camera position or focal length.",
        "Raw pixel similarity (SSIM/MSE) is excluded because redesign changes furniture, lighting, and wall color.",
    ]

    # Combine technical signals with structured perspective notes when available.
    obs_notes = (
        generated_observations.perspective_notes.lower()
        if generated_observations and generated_observations.perspective_notes
        else ""
    )
    material_obs_shift = any(
        token in obs_notes
        for token in (
            "different camera",
            "changed camera",
            "shifted viewpoint",
            "rotated viewpoint",
            "different angle",
            "wide-angle distortion",
            "material perspective change",
            "opposite corner",
        )
    )
    minor_obs_shift = any(
        token in obs_notes
        for token in ("slight camera", "minor composition shift", "slightly zoomed", "minor framing")
    )

    if generated_observations is None or (
        generated_observations.room_analysis is None and not obs_notes
    ):
        status: PerspectiveConsistencyLevel = (
            "material_change"
            if (suspected_stretch or not orientation_ok)
            else ("minor_composition_shift" if suspected_crop else "not_evaluated")
        )
        persp_note = (
            "Semantic perspective observations unavailable; evaluated technical frame proportions only."
            if status == "not_evaluated"
            else "Technical framing divergence indicates potential crop, orientation flip, or perspective shift."
        )
    elif suspected_stretch or not orientation_ok or material_obs_shift:
        status = "material_change"
        persp_note = (
            generated_observations.perspective_notes
            or "Technical aspect/orientation mismatch indicates a material camera or composition change."
        )
    elif suspected_crop or minor_obs_shift:
        status = "minor_composition_shift"
        persp_note = (
            generated_observations.perspective_notes
            or "Minor framing/aspect shift observed without severe structural distortion."
        )
    elif (
        generated_observations.room_analysis is not None
        and generated_observations.room_analysis.image_quality.suitability == "unsuitable"
    ):
        status = "uncertain"
        persp_note = "Generated image suitability limits confident perspective verification."
    else:
        status = "consistent"
        persp_note = (
            generated_observations.perspective_notes
            or "Apparent viewpoint and architectural frame orientation appear consistent visually."
        )

    persp = CameraPerspectiveAssessment(
        status=status,
        aspect_ratio_compatible=aspect_ok,
        aspect_ratio_delta=aspect_delta,
        orientation_consistent=orientation_ok,
        suspected_crop_or_stretch=(suspected_stretch or suspected_crop),
        major_shift_detected=(status == "material_change"),
        notes=persp_note,
        limitations=tuple(limitations),
    )
    return tech, persp
