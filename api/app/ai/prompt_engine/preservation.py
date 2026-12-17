"""Architectural preservation assembly cleanly separating mandatory app rules from observations."""

from __future__ import annotations

from app.ai.room_understanding.schemas import MandatoryPreservationRule
from app.ai.room_understanding.service import RoomAnalysisResult
from app.ai.room_understanding.validation import (
    MANDATORY_APPLICATION_PRESERVATION_RULES,
)
from app.schemas.rooms import RoomType

PRESERVATION_LIMITATION_NOTE = (
    "Architectural preservation instructions guide multimodal editing strongly toward geometry "
    "retention, but text and prompt directives alone do not mathematically guarantee pixel-exact structure."
)


def assemble_mandatory_preservation_rules(
    *,
    room_type: RoomType,
) -> tuple[MandatoryPreservationRule, ...]:
    """Returns non-overridable application preservation invariants plus room-critical anchors."""
    rules = list(MANDATORY_APPLICATION_PRESERVATION_RULES)
    if room_type in ("kitchen", "bathroom"):
        rules.append(
            MandatoryPreservationRule(
                rule_id="preserve_fixed_plumbing_utility",
                category="fixed_architectural_features",
                instruction=(
                    "Preserve visible plumbing fixtures, sink/drain wet zones, gas/exhaust points, "
                    "and permanent fixed utility wall positions without relocation."
                ),
            )
        )
    elif room_type == "balcony":
        rules.append(
            MandatoryPreservationRule(
                rule_id="preserve_balcony_railings",
                category="wall_boundaries",
                instruction=(
                    "Preserve balcony perimeter parapet walls, safety railings, grille lines, "
                    "and structural exterior boundary height."
                ),
            )
        )
    return tuple(rules)


def extract_image_specific_preservation_notes(
    room_analysis: RoomAnalysisResult,
) -> tuple[str, ...]:
    """Collects non-overridable observed openings & structural anchors cleanly from vision output."""
    notes: list[str] = []
    seen: set[str] = set()

    for opening in room_analysis.analysis.openings:
        desc = (
            f"Observed {opening.opening_type.replace('_', ' ')} at {opening.location.replace('_', ' ')}"
            + (" (count partially occluded/uncertain)" if opening.count_is_uncertain else "")
            + "."
        )
        if desc not in seen:
            seen.add(desc)
            notes.append(desc)

    for constraint in room_analysis.analysis.preservation_constraints:
        line = constraint.instruction.strip()
        if constraint.is_uncertain:
            line = f"{line} (uncertain visual observation)"
        if line not in seen:
            seen.add(line)
            notes.append(line)

    return tuple(notes[:12])
