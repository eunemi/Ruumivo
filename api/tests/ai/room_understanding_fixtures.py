"""Synthetic offline room understanding fixtures (clearly labeled — never live AI observations)."""

from __future__ import annotations

import copy
from typing import Any


def build_base_synthetic_analysis(
    *,
    detected_room_type: str = "living_room",
    room_description: str = "Synthetic offline test living room photograph with seating and daylight window.",
    suitability: str = "suitable",
    issues: list[str] | None = None,
    is_multi_purpose: bool | None = False,
    secondary_room_type: str | None = None,
    ceiling_type: str = "flat_ceiling",
    ceiling_extras: list[str] | None = None,
    floor_material: str = "tile",
    furniture: list[dict[str, Any]] | None = None,
    decorative: list[dict[str, Any]] | None = None,
    openings: list[dict[str, Any]] | None = None,
    lighting_condition: str = "natural_daylight",
    brightness_category: str = "moderate",
) -> dict[str, Any]:
    """Builds a valid baseline synthetic VisionRoomAnalysisOutput dictionary for automated tests."""
    return {
        "schema_version": "1.0.0",
        "room_type": {
            "detected_room_type": detected_room_type,
            "supporting_observations": [
                "Synthetic fixture layout and surface cues match test category."
            ],
            "is_multi_purpose": is_multi_purpose,
            "secondary_room_type": secondary_room_type,
            "uncertainty_note": "Synthetic fixture payload; not live AI observation.",
        },
        "room_description": room_description,
        "image_quality": {
            "suitability": suitability,
            "issues": issues if issues is not None else [],
            "assessment_summary": "Synthetic test image assessment.",
            "guidance_for_user": (
                "Upload a brighter daytime photo with full corner visibility."
                if suitability in ("limited", "unsuitable")
                else None
            ),
        },
        "architectural_features": [
            {
                "feature_type": "wall",
                "description": "Primary visible background wall plane.",
                "location": "background",
                "visibility": "clearly_visible",
                "preservation_recommendation": "Maintain wall corner geometry.",
                "uncertainty_note": None,
                "approximate_region": None,
            }
        ],
        "openings": (
            openings
            if openings is not None
            else [
                {
                    "opening_type": "window",
                    "location": "left_of_frame",
                    "frame_characteristics": "Standard framed window opening.",
                    "visibility": "clearly_visible",
                    "wall_relationship": "Set into left exterior wall.",
                    "preservation_constraint": "Preserve opening placement.",
                    "count_is_uncertain": False,
                    "uncertainty_note": None,
                    "approximate_region": None,
                }
            ]
        ),
        "ceiling": {
            "ceiling_type": ceiling_type,
            "additional_features": ceiling_extras if ceiling_extras is not None else [],
            "apparent_color": "Off-White",
            "visible_condition_note": "Plain ceiling surface in upper frame.",
            "uncertainty_note": None,
        },
        "flooring": {
            "material_appearance": floor_material,
            "apparent_color": "Warm Ivory",
            "pattern_description": "Grid tile-like appearance.",
            "visible_condition_note": "Visible along foreground perimeter.",
            "uncertainty_note": "Exact composition cannot be verified visually.",
        },
        "existing_furniture": (
            furniture
            if furniture is not None
            else [
                {
                    "category": "sofa",
                    "description": "Upholstered three-seater sofa in center frame.",
                    "location": "center_frame",
                    "apparent_color": "Warm Gray",
                    "apparent_material": "fabric",
                    "visibility": "clearly_visible",
                    "fixity": "movable",
                    "uncertainty_note": None,
                    "approximate_region": None,
                }
            ]
        ),
        "decorative_elements": (
            decorative
            if decorative is not None
            else [
                {
                    "category": "curtains",
                    "description": "Light woven drapery along window.",
                    "location": "left_of_frame",
                    "apparent_color": "Soft Beige",
                    "apparent_material": "fabric",
                    "visibility": "partially_occluded",
                    "fixity": "movable",
                    "uncertainty_note": None,
                    "approximate_region": None,
                }
            ]
        ),
        "lighting": {
            "lighting_condition": lighting_condition,
            "overall_description": "Synthetic illumination fixture description.",
            "visible_light_sources": ["Daylight opening"],
            "brightness_category": brightness_category,
            "color_temperature_appearance": "neutral",
            "apparent_shadow_direction": "Right foreground",
            "lighting_opportunities": ["Add layered warm task lighting."],
            "uncertainties": [],
        },
        "dominant_colors": [
            {
                "color_name": "Warm Ivory",
                "approximate_hex": "#F8F6F0",
                "associated_surface_or_object": "Primary walls",
                "source": "vision_model_estimate",
                "uncertainty_note": "Subject to white balance.",
            }
        ],
        "visible_materials": [
            {
                "material_category": "painted_surface",
                "associated_surface_or_object": "Interior walls",
                "description": "Painted matte-like surface.",
                "uncertainty_note": None,
            }
        ],
        "spatial_observations": [
            {
                "subject": "Main seating",
                "relation": "near_window",
                "reference_feature": "Left window",
                "description": "Positioned near natural light opening.",
                "is_uncertain": False,
            }
        ],
        "preservation_constraints": [
            {
                "category": "window_locations",
                "instruction": "Keep visible left window intact.",
                "related_feature": "Left window",
                "is_uncertain": False,
            }
        ],
        "design_opportunities": [
            {
                "category": "complementary_textiles",
                "suggestion": "Introduce handloom cushions and woven area rug.",
                "rationale": "Elevates warmth without structural changes.",
            }
        ],
        "uncertainties": ["Area behind camera frame is unobservable."],
        "analysis_limitations": [
            "Synthetic fixture output only — not an actual model inspection."
        ],
    }


def get_eleven_synthetic_room_scenarios() -> dict[str, dict[str, Any]]:
    """Returns synthetic fixtures for all 11 required Section 24 room & visibility scenarios."""
    base_indian = build_base_synthetic_analysis(
        detected_room_type="living_room",
        room_description=(
            "Compact urban Indian apartment living area featuring ceiling fan, sliding balcony "
            "door on right, vitrified-like tile floor, and wall-mounted AC unit."
        ),
        ceiling_type="flat_ceiling",
        ceiling_extras=["ceiling_fan_present", "recessed_lighting"],
        openings=[
            {
                "opening_type": "balcony_opening",
                "location": "right_of_frame",
                "frame_characteristics": "Sliding glass balcony partition with grille.",
                "visibility": "clearly_visible",
                "wall_relationship": "Full exterior balcony opening right side.",
                "preservation_constraint": "Keep balcony opening and grille position unchanged.",
                "count_is_uncertain": False,
                "uncertainty_note": None,
                "approximate_region": None,
            }
        ],
    )

    unfurnished = build_base_synthetic_analysis(
        detected_room_type="bedroom",
        room_description="Empty painted room with tiled flooring, visible doorway, and daylight window.",
        furniture=[],
        decorative=[],
    )

    poorly_lit = build_base_synthetic_analysis(
        detected_room_type="living_room",
        room_description="Dimly illuminated room photograph with heavy shadow regions along rear wall.",
        suitability="limited",
        issues=["insufficient_lighting"],
        lighting_condition="low_light",
        brightness_category="dim",
    )

    partially_occluded = build_base_synthetic_analysis(
        detected_room_type="bedroom",
        room_description="Partially blocked bedroom angle where packed boxes obscure left wall openings.",
        suitability="limited",
        issues=["heavy_occlusion"],
        openings=[
            {
                "opening_type": "unknown",
                "location": "left_of_frame",
                "frame_characteristics": None,
                "visibility": "heavily_occluded",
                "wall_relationship": None,
                "preservation_constraint": "Avoid adding or altering concealed left-wall openings.",
                "count_is_uncertain": True,
                "uncertainty_note": "Box stack blocks lower frame near left corner.",
                "approximate_region": None,
            }
        ],
    )

    multi_purpose = build_base_synthetic_analysis(
        detected_room_type="living_room",
        room_description="Open-plan hall combining sofa lounge foreground with compact dining table rear.",
        is_multi_purpose=True,
        secondary_room_type="dining_room",
        furniture=[
            {
                "category": "sofa",
                "description": "Foreground lounge seating.",
                "location": "foreground",
                "apparent_color": "Sand Taupe",
                "apparent_material": "fabric",
                "visibility": "clearly_visible",
                "fixity": "movable",
                "uncertainty_note": None,
                "approximate_region": None,
            },
            {
                "category": "dining_table",
                "description": "Four-seat wooden table in rear zone.",
                "location": "background",
                "apparent_color": "Warm Teak Brown",
                "apparent_material": "wood_like",
                "visibility": "partially_occluded",
                "fixity": "movable",
                "uncertainty_note": None,
                "approximate_region": None,
            },
        ],
    )

    non_room = build_base_synthetic_analysis(
        detected_room_type="unknown",
        room_description="Outdoor garden foliage scene unsuitable for interior room redesign.",
        suitability="unsuitable",
        issues=["non_room_photograph", "insufficient_architectural_context"],
        openings=[],
        furniture=[],
        decorative=[],
        ceiling_type="unknown",
        floor_material="unknown",
    )

    return {
        "living_room": build_base_synthetic_analysis(detected_room_type="living_room"),
        "bedroom": build_base_synthetic_analysis(
            detected_room_type="bedroom",
            furniture=[
                {
                    "category": "bed",
                    "description": "Queen platform bed centered against rear wall.",
                    "location": "center_frame",
                    "apparent_color": "Warm Ivory",
                    "apparent_material": "wood_like",
                    "visibility": "clearly_visible",
                    "fixity": "movable",
                    "uncertainty_note": None,
                    "approximate_region": None,
                }
            ],
        ),
        "kitchen": build_base_synthetic_analysis(
            detected_room_type="kitchen",
            furniture=[
                {
                    "category": "cabinet",
                    "description": "Fixed L-shaped lower cabinetry.",
                    "location": "lower_region",
                    "apparent_color": "Warm Gray",
                    "apparent_material": "wood_like",
                    "visibility": "clearly_visible",
                    "fixity": "fixed",
                    "uncertainty_note": None,
                    "approximate_region": None,
                }
            ],
        ),
        "dining_room": build_base_synthetic_analysis(detected_room_type="dining_room"),
        "home_office": build_base_synthetic_analysis(
            detected_room_type="home_office",
            furniture=[
                {
                    "category": "desk",
                    "description": "Work desk near daylight window.",
                    "location": "center_frame",
                    "apparent_color": "Warm Teak Brown",
                    "apparent_material": "wood_like",
                    "visibility": "clearly_visible",
                    "fixity": "movable",
                    "uncertainty_note": None,
                    "approximate_region": None,
                }
            ],
        ),
        "small_indian_apartment": base_indian,
        "unfurnished_room": unfurnished,
        "poorly_illuminated_room": poorly_lit,
        "partially_occluded_room": partially_occluded,
        "ambiguous_multi_purpose_room": multi_purpose,
        "non_room_image": non_room,
    }


def make_missing_optionals_fixture() -> dict[str, Any]:
    """Synthetic fixture with minimal nullable optionals explicitly omitted/None."""
    payload = build_base_synthetic_analysis(
        furniture=[],
        decorative=[],
        openings=[],
    )
    payload["room_type"]["is_multi_purpose"] = None
    payload["room_type"]["secondary_room_type"] = None
    payload["room_type"]["uncertainty_note"] = None
    payload["ceiling"] = {"ceiling_type": "unknown"}
    payload["flooring"] = {"material_appearance": "unknown"}
    payload["architectural_features"] = []
    payload["dominant_colors"] = []
    payload["visible_materials"] = []
    payload["spatial_observations"] = []
    payload["preservation_constraints"] = []
    payload["design_opportunities"] = []
    payload["uncertainties"] = []
    payload["analysis_limitations"] = []
    return copy.deepcopy(payload)
