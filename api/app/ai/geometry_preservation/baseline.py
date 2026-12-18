"""Constructs an immutable StructuralBaseline from validated original room analysis."""

from __future__ import annotations

from app.ai.errors import AIInvalidInputError
from app.ai.generation.image_preparation import compute_aspect_ratio_label
from app.ai.geometry_preservation.schemas import (
    EvaluationCategory,
    NormalizedArchitecturalFeature,
    StructuralBaseline,
    TECHNICAL_LIMITATIONS,
)
from app.ai.prompt_engine.schemas import GenerationPromptPackage
from app.ai.room_understanding.schemas import ROOM_ANALYSIS_SCHEMA_VERSION
from app.ai.room_understanding.service import RoomAnalysisResult
from app.core.errors import ImageStateConflictError

_FIXED_UTILITY_KEYWORDS: tuple[str, ...] = (
    "sink",
    "plumbing",
    "hob",
    "stove",
    "chimney",
    "hood",
    "toilet",
    "wc",
    "vanity",
    "shower",
    "tub",
    "bathtub",
    "countertop",
    "cabinetry",
    "wardrobe",
    "built-in",
)


def _map_architectural_category(feature_type: str) -> EvaluationCategory:
    if feature_type in ("column", "beam", "staircase", "fixed_cabinetry", "built_in_shelf"):
        return "fixed_architecture"
    if feature_type == "ceiling":
        return "ceiling_and_floor"
    if feature_type == "floor_boundary":
        return "ceiling_and_floor"
    if feature_type == "architectural_opening":
        return "openings"
    return "wall_boundaries"


def _is_fixed_utility_item(fixity: str, category: str, description: str, room_type: str) -> bool:
    if fixity == "fixed":
        return True
    if room_type in ("kitchen", "bathroom") and category in ("cabinet", "wardrobe"):
        return True
    lowered = description.lower()
    return any(keyword in lowered for keyword in _FIXED_UTILITY_KEYWORDS)


def build_structural_baseline(
    *,
    source_image_identity: str,
    original_room_analysis: RoomAnalysisResult,
    prompt_package: GenerationPromptPackage | None = None,
) -> StructuralBaseline:
    """Derives an immutable architectural baseline without modifying original analysis."""
    if original_room_analysis.schema_version != ROOM_ANALYSIS_SCHEMA_VERSION:
        raise AIInvalidInputError(
            message=f"Unsupported room analysis version '{original_room_analysis.schema_version}'."
        )

    prov = original_room_analysis.provenance
    normalized_identity = source_image_identity.strip().lower()
    if prov.source_image_sha256.lower() != normalized_identity:
        raise ImageStateConflictError(
            message="Original room analysis SHA-256 does not match source_image_identity."
        )

    if prompt_package is not None and prompt_package.source_image_identity.lower() != normalized_identity:
        raise ImageStateConflictError(
            message="Prompt package source_image_identity does not match original baseline photograph."
        )

    analysis = original_room_analysis.analysis
    if analysis.image_quality.suitability == "unsuitable":
        raise AIInvalidInputError(
            message="Cannot construct geometry baseline from an unsuitable source room photograph."
        )

    room_type = original_room_analysis.room_type_comparison.user_selected_room_type
    features: list[NormalizedArchitecturalFeature] = []
    uncertainties: list[str] = list(analysis.uncertainties)
    limitations: list[str] = list(TECHNICAL_LIMITATIONS)
    limitations.extend(analysis.analysis_limitations)

    if analysis.image_quality.suitability == "limited":
        limitations.append(
            f"Original photograph suitability is limited ({', '.join(analysis.image_quality.issues) or 'visual limitations'})."
        )

    # 1. Architectural openings (doors, windows, archways, balcony openings)
    for idx, opening in enumerate(analysis.openings, start=1):
        occluded = opening.visibility in ("partially_occluded", "heavily_occluded")
        if opening.count_is_uncertain or occluded:
            uncertainties.append(
                f"Opening {opening.opening_type} at {opening.location} is partially occluded or uncertain."
            )
        features.append(
            NormalizedArchitecturalFeature(
                feature_id=f"open_{idx:02d}",
                category="openings",
                subtype=opening.opening_type,
                location=opening.location,
                visibility=opening.visibility,
                occluded=occluded,
                preservation_priority="mandatory",
                characteristics=opening.frame_characteristics or f"{opening.opening_type} opening",
                uncertainty_note=opening.uncertainty_note,
            )
        )

    # 2. Structural wall, beam, column, alcove, staircase, and built-in observations
    for idx, arch in enumerate(analysis.architectural_features, start=1):
        occluded = arch.visibility in ("partially_occluded", "heavily_occluded")
        if occluded or arch.uncertainty_note:
            uncertainties.append(
                f"Architectural feature '{arch.feature_type}' at {arch.location} has limited visibility."
            )
        features.append(
            NormalizedArchitecturalFeature(
                feature_id=f"arch_{idx:02d}",
                category=_map_architectural_category(arch.feature_type),
                subtype=arch.feature_type,
                location=arch.location,
                visibility=arch.visibility,
                occluded=occluded,
                preservation_priority="mandatory",
                characteristics=arch.description,
                uncertainty_note=arch.uncertainty_note,
            )
        )

    # 3. Ceiling and flooring structural anchors
    features.append(
        NormalizedArchitecturalFeature(
            feature_id="ceil_01",
            category="ceiling_and_floor",
            subtype=f"ceiling:{analysis.ceiling.ceiling_type}",
            location="upper_region",
            visibility="clearly_visible" if analysis.ceiling.ceiling_type != "unknown" else "unknown",
            occluded=False,
            preservation_priority="mandatory",
            characteristics=analysis.ceiling.visible_condition_note
            or f"Ceiling structure: {analysis.ceiling.ceiling_type}",
            uncertainty_note=analysis.ceiling.uncertainty_note,
        )
    )
    features.append(
        NormalizedArchitecturalFeature(
            feature_id="floor_01",
            category="ceiling_and_floor",
            subtype=f"floor:{analysis.flooring.material_appearance}",
            location="lower_region",
            visibility="clearly_visible" if analysis.flooring.material_appearance != "unknown" else "unknown",
            occluded=False,
            preservation_priority="high",
            characteristics=analysis.flooring.visible_condition_note
            or f"Flooring boundary ({analysis.flooring.material_appearance})",
            uncertainty_note=analysis.flooring.uncertainty_note,
        )
    )

    # 4. Fixed architectural / permanent utility fixtures separated cleanly from movable furniture
    fixed_idx = 0
    for item in analysis.existing_furniture:
        if _is_fixed_utility_item(item.fixity, item.category, item.description, room_type):
            fixed_idx += 1
            occluded = item.visibility in ("partially_occluded", "heavily_occluded")
            features.append(
                NormalizedArchitecturalFeature(
                    feature_id=f"fixed_{fixed_idx:02d}",
                    category="fixed_architecture",
                    subtype=f"fixed_item:{item.category}",
                    location=item.location,
                    visibility=item.visibility,
                    occluded=occluded,
                    preservation_priority="mandatory",
                    characteristics=item.description,
                    uncertainty_note=item.uncertainty_note,
                )
            )

    ratio, ratio_label = compute_aspect_ratio_label(
        prov.source_image_width, prov.source_image_height
    )
    user_preserved = (
        tuple(prompt_package.design_plan.user_preservation_preferences)
        if prompt_package is not None
        else ()
    )

    return StructuralBaseline(
        source_image_identity=normalized_identity,
        source_image_path=prov.source_image_path,
        room_type=room_type,
        original_width=prov.source_image_width,
        original_height=prov.source_image_height,
        original_aspect_ratio=round(ratio, 4),
        original_aspect_ratio_label=ratio_label,
        features=tuple(features),
        mandatory_constraints=original_room_analysis.mandatory_preservation_rules,
        spatial_relationships=tuple(analysis.spatial_observations),
        user_preservation_preferences=user_preserved,
        visibility_limitations=tuple(dict.fromkeys(limitations)),
        uncertain_observations=tuple(dict.fromkeys(uncertainties)),
        room_suitability=analysis.image_quality.suitability,
    )
