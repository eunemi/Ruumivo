"""Deterministic DesignPlan construction strictly avoiding paid LLM calls."""

from __future__ import annotations

import re

from app.ai.prompt_engine.budget_rules import BudgetGuidancePolicy, build_budget_guidance
from app.ai.prompt_engine.color_rules import resolve_color_strategy
from app.ai.prompt_engine.conflicts import detect_and_resolve_conflicts
from app.ai.prompt_engine.preservation import (
    PRESERVATION_LIMITATION_NOTE,
    assemble_mandatory_preservation_rules,
    extract_image_specific_preservation_notes,
)
from app.ai.prompt_engine.room_rules import get_room_design_guidelines
from app.ai.prompt_engine.schemas import (
    DesignPlan,
    DesignPreferences,
    StyleProfileDefinition,
)
from app.ai.room_understanding.service import RoomAnalysisResult


_INCOMPATIBLE_KEYWORDS_BY_ROOM: dict[str, tuple[str, ...]] = {
    "kitchen": (
        "sofa",
        "recliner",
        "coffee table",
        "accent chair",
        "lounge chair",
        "upholstery",
        "cushion",
        "area rug",
        "dhurrie",
        "bed",
        "throw",
        "charpai",
    ),
    "bathroom": ("sofa", "recliner", "coffee table", "dining", "cushion", "bed", "desk", "bookshelf"),
    "home_office": ("bed", "dining", "sectional", "recliner"),
    "balcony": ("bed", "wardrobe", "recliner", "sectional"),
}

_ROOM_STYLE_FALLBACK_FURNITURE: dict[str, tuple[str, ...]] = {
    "kitchen": (
        "Harmonized cabinetry door profiles and compact breakfast stools where counter space permits.",
        "Clean uncluttered counter styling matching overall aesthetic.",
    ),
    "bathroom": (
        "Clean vanity cabinetry and practical concealed under-sink storage styling.",
    ),
    "home_office": (
        "Streamlined work desk, supportive task seating, and organized shelving.",
    ),
    "balcony": (
        "Compact weather-tolerant lounge chair pair and slender side table.",
    ),
}


def _is_item_compatible_with_room(text: str, room_type: str) -> bool:
    banned = _INCOMPATIBLE_KEYWORDS_BY_ROOM.get(room_type, ())
    lowered = text.lower()
    return not any(word in lowered for word in banned)


def _sanitize_untrusted_notes_summary(raw_notes: str | None) -> str | None:
    """Normalizes sanitized user notes cleanly for delimited prompt inclusion."""
    if not raw_notes:
        return None
    cleaned = re.sub(r"[\x00-\x1f\x7f]+", " ", raw_notes).strip()
    cleaned = " ".join(cleaned.split())
    return cleaned[:400] if cleaned else None


def build_deterministic_design_plan(
    *,
    preferences: DesignPreferences,
    style: StyleProfileDefinition,
    room_analysis: RoomAnalysisResult,
    budget_policy: BudgetGuidancePolicy | None = None,
) -> DesignPlan:
    """Builds a structured, provider-independent DesignPlan deterministically from verified inputs."""
    conflicts, resolved_prefs = detect_and_resolve_conflicts(
        preferences=preferences,
        style=style,
        room_analysis=room_analysis,
    )
    color_strategy = resolve_color_strategy(
        user_palette=preferences.color_palette,
        style=style,
        room_analysis=room_analysis,
        room_type=preferences.room_type,
    )
    budget_guidance = build_budget_guidance(
        budget_min=preferences.budget_min,
        budget_max=preferences.budget_max,
        currency=preferences.currency,
        redesign_intensity=preferences.redesign_intensity,
        policy=budget_policy,
    )
    room_guidelines = get_room_design_guidelines(preferences.room_type)
    mandatory_rules = assemble_mandatory_preservation_rules(room_type=preferences.room_type)
    image_preservation_notes = extract_image_specific_preservation_notes(room_analysis)

    # Assemble deterministic strategy lists respecting explicit user preferences over style defaults.
    furniture_strategy: list[str] = []
    if preferences.redesign_intensity == "light_refresh":
        furniture_strategy.append(
            "Retain existing primary furniture silhouettes where suitable; refresh styling with throws, cushions, and accent lighting."
        )
    elif preferences.redesign_intensity == "balanced_makeover":
        furniture_strategy.append(
            "Selectively update worn or dated movable seating/tables while keeping coherent room circulation."
        )
    else:
        furniture_strategy.append(
            "Refresh movable furniture cohesively across the room while maintaining exact doors, windows, and room proportions."
        )
    for pref in preferences.furniture_preferences:
        furniture_strategy.append(f"User preference: {pref}.")
    for item in preferences.items_to_preserve:
        furniture_strategy.append(f"Retain existing item as requested: {item}.")
    for item in preferences.items_to_replace:
        furniture_strategy.append(f"Replace specified movable item smoothly: {item}.")
    for char in style.furniture_characteristics:
        if len(furniture_strategy) >= 10:
            break
        if _is_item_compatible_with_room(char, preferences.room_type):
            furniture_strategy.append(char)
    if len(furniture_strategy) < 2 and preferences.room_type in _ROOM_STYLE_FALLBACK_FURNITURE:
        furniture_strategy.extend(_ROOM_STYLE_FALLBACK_FURNITURE[preferences.room_type])

    material_strategy = [f"User material preference: {m}." for m in preferences.material_preferences]
    for mat in style.common_materials:
        if len(material_strategy) >= 8:
            break
        material_strategy.append(mat)

    lighting_strategy = [f"User lighting preference: {lt}." for lt in preferences.lighting_preferences]
    lighting_condition = room_analysis.analysis.lighting.lighting_condition.replace("_", " ")
    lighting_strategy.append(f"Respect observed illumination condition ({lighting_condition}).")
    for style_lt in style.lighting_characteristics:
        if len(lighting_strategy) >= 6:
            break
        lighting_strategy.append(style_lt)

    decorative_strategy = [
        item
        for item in style.decorative_elements[:6]
        if _is_item_compatible_with_room(item, preferences.room_type)
    ]
    for opp in room_analysis.analysis.design_opportunities[:2]:
        if len(decorative_strategy) >= 8:
            break
        if _is_item_compatible_with_room(opp.suggestion, preferences.room_type):
            decorative_strategy.append(opp.suggestion)
    if not decorative_strategy:
        decorative_strategy.append(
            f"Keep surface accessories minimal, practical, and tailored to '{style.name}' style."
        )

    clean_notes = _sanitize_untrusted_notes_summary(preferences.design_notes)
    if clean_notes is not None:
        resolved_prefs["sanitized_user_notes_included"] = clean_notes
    if preferences.theme:
        resolved_prefs["theme_modifier"] = preferences.theme

    theme_clause = f" with subtle '{preferences.theme}' nuances" if preferences.theme else ""
    design_objective = (
        f"Redesign this {preferences.room_type.replace('_', ' ')} photograph in an authentic "
        f"{style.name} style{theme_clause} using a '{preferences.redesign_intensity.replace('_', ' ')}' approach "
        "while preserving the original architectural envelope and camera perspective."
    )

    assumptions = [
        "Room understanding observations represent visual estimates from a single photograph.",
        *style.spatial_principles[:2],
    ]
    limitations = [
        PRESERVATION_LIMITATION_NOTE,
        budget_guidance.disclaimer,
        *room_analysis.analysis.analysis_limitations[:4],
    ]

    return DesignPlan(
        source_image_identity=room_analysis.provenance.source_image_sha256,
        room_type=preferences.room_type,
        selected_style=style,
        design_objective=design_objective,
        color_strategy=color_strategy,
        furniture_strategy=tuple(furniture_strategy[:10]),
        material_strategy=tuple(material_strategy[:8]),
        lighting_strategy=tuple(lighting_strategy[:6]),
        decorative_strategy=tuple(decorative_strategy[:8]),
        budget_guidance=budget_guidance,
        redesign_intensity=preferences.redesign_intensity,
        room_guidelines=room_guidelines,
        mandatory_preservation_constraints=mandatory_rules,
        image_specific_preservation_notes=image_preservation_notes,
        user_preservation_preferences=tuple(preferences.items_to_preserve),
        resolved_preferences=resolved_prefs,
        unresolved_conflicts=conflicts,
        assumptions=tuple(assumptions[:8]),
        limitations=tuple(limitations[:8]),
    )
