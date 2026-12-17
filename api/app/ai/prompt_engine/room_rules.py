"""Deterministic visual design guidelines aligned strictly to supported room types."""

from __future__ import annotations

from app.schemas.rooms import ROOM_TYPES, RoomType

_ROOM_GUIDELINES_MAP: dict[RoomType, tuple[str, ...]] = {
    "living_room": (
        "Arrange primary sofa and accent seating into comfortable conversational proportions.",
        "Maintain visual balance and clear everyday circulation walkways around center tables.",
        "Coordinate curtains, cushions, rugs, and warm ambient/floor lamps across the seating zone.",
    ),
    "bedroom": (
        "Prioritize a restful, uncluttered visual atmosphere with calm lighting and cohesive bedding.",
        "Keep practical bed placement anchored to the main wall without blocking windows or wardrobe doors.",
        "Integrate understated bedside/wardrobe storage styling and soft balanced lighting.",
    ),
    "kitchen": (
        "Preserve existing fixed cabinetry footprint, sink wall, stove/hob zone, and utility positions.",
        "Limit transformations strictly to cosmetic cabinetry finishes, countertop appearance, backsplash, and lighting.",
        "Avoid unsupported plumbing relocation, gas line shifts, or electrical rewiring.",
    ),
    "dining_room": (
        "Style dining table and chair silhouettes cohesively with balanced table-centered focal harmony.",
        "Maintain clear walkway clearance around seating without inventing room expansion.",
        "Coordinate overhead or ambient warm lighting aligned gracefully above the dining setting.",
    ),
    "home_office": (
        "Create a focused, functional workspace desk and seating aesthetic minimizing clutter.",
        "Suggest practical visible storage organization and glare-free task-lighting appearance.",
        "Maintain natural window alignment to support balanced daylight without screen glare.",
    ),
    "bathroom": (
        "Preserve visible fixed plumbing fixture positions (vanity basin, WC, shower/bath partition).",
        "Refresh wall/floor tile textures, mirror styling, hardware finishes, and vanity warmth cosmetically.",
        "Avoid unsupported structural re-piping or waterproofing alterations.",
    ),
    "balcony": (
        "Use weather-appropriate compact outdoor-style seating, planters, and textured outdoor textiles.",
        "Preserve perimeter balcony railings, parapet heights, overhangs, and structural boundaries.",
        "Avoid structural enclosures or unsafe exterior wall modifications.",
    ),
    "other": (
        "Style movable furniture, surfaces, textiles, and lighting coherently around the observed space layout.",
        "Preserve all visible doors, windows, alcoves, and perimeter circulation clearances.",
    ),
}

# Verify completeness against canonical ROOM_TYPES at import time cleanly.
assert set(_ROOM_GUIDELINES_MAP.keys()) == set(ROOM_TYPES)


def get_room_design_guidelines(room_type: RoomType) -> tuple[str, ...]:
    """Returns non-structural visual design rules matching Ruumivo's supported room taxonomy."""
    return _ROOM_GUIDELINES_MAP[room_type]
