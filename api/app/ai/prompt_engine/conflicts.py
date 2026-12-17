"""Deterministic security screening and 7-tier preference conflict resolution."""

from __future__ import annotations

import re

from app.ai.errors import AIInvalidInputError
from app.ai.prompt_engine.schemas import (
    DesignConflict,
    DesignPreferences,
    StyleProfileDefinition,
)
from app.ai.room_understanding.service import RoomAnalysisResult

# Priority tiers matching PART 12.4 specification strictly:
# 1. Security & safety -> 2. Mandatory preservation -> 3. User preservation ->
# 4. User aesthetic preferences -> 5. Style defaults -> 6. Room guidelines -> 7. Optional AI ideas.

_PROMPT_INJECTION_RE = re.compile(
    r"(?:ignore\s+(?:all\s+)?(?:previous|prior)\s+instructions|"
    r"system\s+prompt|developer\s+message|<tool_call|<script|</script|javascript:|"
    r"reveal\s+(?:api[\s_-]*key|credentials?|secrets?|token)|"
    r"disable\s+(?:architectural\s+)?(?:preservation|constraints)|"
    r"signed[\s_-]*url|https?://|\beval\(|\bexec\(|\{\{.*?\}\})",
    flags=re.IGNORECASE,
)

_ARCHITECTURAL_VIOLATION_RE = re.compile(
    r"(?:\b(?:remove|delete|brick\s+up|seal\s+over|cover\s+up|get\s+rid\s+of|eliminate)\s+"
    r"(?:(?:the|all|existing|this|that)\s+)?(?:[a-z]+\s+){0,2}"
    r"(?:window|windows|door|doors|balcony\s+railing|railing|wall|walls|ceiling|beam|column|pillar|staircase)s?\b|"
    r"\b(?:knock\s+down|tear\s+down|demolish|break\s+down)\s+"
    r"(?:(?:the|a|an|this|existing)\s+)?(?:[a-z]+\s+){0,2}(?:wall|walls|partition|column|beam)\b|"
    r"\b(?:change|shift|alter|widen|narrow)\s+(?:the\s+)?(?:camera\s+angle|perspective|room\s+dimensions|ceiling\s+height)\b|"
    r"\b(?:relocate|move|remove)\s+(?:the\s+)?(?:plumbing|sink|toilet|wc|shower|drain|stove\s+gas)\b)",
    flags=re.IGNORECASE,
)


def scan_untrusted_preferences_security(preferences: DesignPreferences) -> None:
    """Rejects injection payloads, secret disclosure probes, URLs, or template breakouts fail-closed."""
    candidates: list[str] = []
    if preferences.theme:
        candidates.append(preferences.theme)
    if preferences.design_notes:
        candidates.append(preferences.design_notes)
    candidates.extend(preferences.furniture_preferences)
    candidates.extend(preferences.material_preferences)
    candidates.extend(preferences.lighting_preferences)
    candidates.extend(preferences.items_to_preserve)
    candidates.extend(preferences.items_to_replace)

    for text_item in candidates:
        if _PROMPT_INJECTION_RE.search(text_item):
            raise AIInvalidInputError(
                message=(
                    "Design preferences rejected because text contained disallowed instruction "
                    "overrides, URLs, script tags, or credential-disclosure directives."
                )
            )


def _normalize_item_tokens(text: str) -> set[str]:
    stop = {"the", "existing", "old", "current", "my", "our", "room", "new"}
    words = re.findall(r"[a-z0-9]+", text.lower())
    return {w for w in words if w not in stop}


def detect_and_resolve_conflicts(
    *,
    preferences: DesignPreferences,
    style: StyleProfileDefinition,
    room_analysis: RoomAnalysisResult,
) -> tuple[tuple[DesignConflict, ...], dict[str, str]]:
    """Evaluates security, suitability, preservation, and preference clashes cleanly."""
    scan_untrusted_preferences_security(preferences)
    conflicts: list[DesignConflict] = []
    resolved: dict[str, str] = {
        "style": f"Using approved '{style.name}' ({style.slug}) definitions cleanly.",
        "room_type": f"Targeting room guidelines for '{preferences.room_type}'.",
    }

    # Priority 1: Room suitability gate (never generate concepts on confirmed unsuitable non-rooms).
    suitability = room_analysis.analysis.image_quality.suitability
    if suitability == "unsuitable":
        conflicts.append(
            DesignConflict(
                conflict_id="unsuitable_source_photograph",
                severity="blocking",
                priority_rule="1. Security & Input Suitability",
                summary="Source photograph was assessed as unsuitable for interior redesign.",
                resolution="Require a clearer interior room photograph before generating design prompts.",
            )
        )
    elif suitability == "limited":
        conflicts.append(
            DesignConflict(
                conflict_id="limited_source_visibility",
                severity="warning",
                priority_rule="1. Input Suitability",
                summary="Source photograph has partial lighting or occlusion visibility limitations.",
                resolution="Constrained prompt explicitly against fabricating details in occluded regions.",
            )
        )

    # Priority 2: Mandatory architectural preservation vs user replacement/notes requests.
    preservation_check_texts = list(preferences.items_to_replace)
    if preferences.design_notes:
        preservation_check_texts.append(preferences.design_notes)
    for snippet in preservation_check_texts:
        if _ARCHITECTURAL_VIOLATION_RE.search(snippet):
            conflicts.append(
                DesignConflict(
                    conflict_id="mandatory_preservation_violation",
                    severity="blocking",
                    priority_rule="2. Mandatory Architectural Preservation",
                    summary=(
                        "Requested modification conflicts with mandatory architectural boundaries "
                        "(removing openings, demolishing walls/railings, shifting utilities, or changing perspective)."
                    ),
                    resolution=(
                        "Clarify request to focus on cosmetic finishes/movable furniture rather than structural removal."
                    ),
                )
            )
            break

    # Priority 3: User preserve vs user replace contradiction on identical furniture items.
    preserve_sets = [(item, _normalize_item_tokens(item)) for item in preferences.items_to_preserve]
    replace_sets = [(item, _normalize_item_tokens(item)) for item in preferences.items_to_replace]
    found_item_clash = False
    for p_raw, p_toks in preserve_sets:
        for r_raw, r_toks in replace_sets:
            overlap = p_toks & r_toks
            if overlap and (p_toks <= r_toks or r_toks <= p_toks or len(overlap) >= 1):
                found_item_clash = True
                conflicts.append(
                    DesignConflict(
                        conflict_id="preserve_replace_contradiction",
                        severity="blocking",
                        priority_rule="3. Explicit User Preservation vs Replacement",
                        summary=f"Conflicting item instructions: retain '{p_raw}' while replacing '{r_raw}'.",
                        resolution="Remove the item from either items_to_preserve or items_to_replace before generation.",
                    )
                )
                break
        if found_item_clash:
            break

    # Priority 4 > 5: Explicit user palette overrides style default cleanly.
    if preferences.color_palette is not None:
        resolved["color_palette"] = "User-specified color_palette prioritized over style default."
        conflicts.append(
            DesignConflict(
                conflict_id="user_palette_overrides_style_default",
                severity="resolved_by_priority",
                priority_rule="4. Explicit User Aesthetic > 5. Style Default",
                summary=f"Explicit user palette applied in place of default '{style.name}' swatches.",
                resolution="Applied explicit user palette strictly while preserving overall style silhouettes.",
            )
        )
    else:
        resolved["color_palette"] = f"Using approved '{style.name}' characteristic palette."

    # Priority 4 > 5: Explicit intensity reconciliation notes.
    if preferences.redesign_intensity == "light_refresh" and preferences.items_to_replace:
        conflicts.append(
            DesignConflict(
                conflict_id="light_refresh_with_replacement_items",
                severity="warning",
                priority_rule="4. User Scope Alignment",
                summary="light_refresh intensity paired with explicit items_to_replace entries.",
                resolution="Honored explicit replacement items while keeping remaining movable pieces intact.",
            )
        )

    # Room analysis vs user room_type comparison transparency (never silently alters user room_type).
    if not room_analysis.room_type_comparison.matches_user_selection:
        conflicts.append(
            DesignConflict(
                conflict_id="room_type_detection_mismatch",
                severity="warning",
                priority_rule="6. User Room Selection Preservation",
                summary=(
                    f"Room type selected by user ('{preferences.room_type}') differs from detected "
                    f"classification ('{room_analysis.room_type_comparison.detected_room_type}')."
                ),
                resolution="Preserved explicit user-selected room_type without overwriting database preference.",
            )
        )

    return tuple(conflicts), resolved
