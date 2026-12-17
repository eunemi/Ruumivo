"""Deterministic color palette resolution enforcing explicit user-preference precedence."""

from __future__ import annotations

from app.ai.prompt_engine.schemas import (
    ColorPalettePreference,
    ColorStrategyPlan,
    StyleProfileDefinition,
)
from app.ai.room_understanding.service import RoomAnalysisResult
from app.schemas.rooms import RoomType

_NEUTRAL_FALLBACK_PALETTE: tuple[str, ...] = ("#F8F6F0", "#EFE9DF", "#74766F", "#222521")

_COLOR_LIMITATIONS_NOTE = (
    "Target colors guide overall visual harmony only and do not guarantee exact physical "
    "paint codes, commercial dye lots, or lighting-invariant color reproduction."
)


def _dedupe_tokens(tokens: list[str] | tuple[str, ...]) -> tuple[str, ...]:
    seen: set[str] = set()
    ordered: list[str] = []
    for item in tokens:
        key = item.lower()
        if key not in seen:
            seen.add(key)
            ordered.append(item)
    return tuple(ordered)


def resolve_color_strategy(
    *,
    user_palette: ColorPalettePreference | None,
    style: StyleProfileDefinition,
    room_analysis: RoomAnalysisResult,
    room_type: RoomType = "living_room",
    use_style_palette_default: bool = True,
) -> ColorStrategyPlan:
    """Resolves palette priority: 1) User explicit, 2) Approved style, 3) Room analysis, 4) Neutral."""
    if user_palette is not None:
        primary = (
            user_palette.primary_color
            or (user_palette.secondary_colors[0] if user_palette.secondary_colors else None)
            or (user_palette.neutral_colors[0] if user_palette.neutral_colors else None)
            or (user_palette.accent_colors[0] if user_palette.accent_colors else None)
            or style.characteristic_palette[0]
        )
        secondary = _dedupe_tokens(
            [c for c in user_palette.secondary_colors if c.lower() != primary.lower()]
        )
        accents = _dedupe_tokens(user_palette.accent_colors)
        neutrals = _dedupe_tokens(
            list(user_palette.neutral_colors)
            if user_palette.neutral_colors
            else [c for c in style.characteristic_palette[1:3] if c.lower() != primary.lower()]
        )
        source_precedence = "explicit_user_palette"
    elif use_style_palette_default and style.characteristic_palette:
        palette = style.characteristic_palette
        primary = palette[0]
        secondary = _dedupe_tokens(palette[1:3])
        accents = _dedupe_tokens(palette[3:5])
        neutrals = _dedupe_tokens([palette[0], palette[-1]])
        source_precedence = "approved_style_default"  # type: ignore[assignment]
    else:
        analysis_hexes = [
            col.approximate_hex or col.color_name
            for col in (
                *room_analysis.analysis.dominant_colors,
                *room_analysis.deterministic_pixel_colors,
            )
            if col.approximate_hex or col.color_name
        ]
        if analysis_hexes:
            deduped = _dedupe_tokens(analysis_hexes)
            primary = deduped[0]
            secondary = deduped[1:3]
            accents = deduped[3:4]
            neutrals = _NEUTRAL_FALLBACK_PALETTE[:2]
            source_precedence = "compatible_room_analysis"  # type: ignore[assignment]
        else:
            primary = _NEUTRAL_FALLBACK_PALETTE[0]
            secondary = (_NEUTRAL_FALLBACK_PALETTE[1],)
            accents = (_NEUTRAL_FALLBACK_PALETTE[2],)
            neutrals = _NEUTRAL_FALLBACK_PALETTE[:2]
            source_precedence = "neutral_fallback"  # type: ignore[assignment]

    secondary = _dedupe_tokens(list(secondary))
    accents = _dedupe_tokens(list(accents))
    neutrals = _dedupe_tokens([n for n in neutrals if n.lower() != primary.lower()])

    secondary_desc = ", ".join(secondary) if secondary else primary
    accent_desc = ", ".join(accents) if accents else secondary_desc
    neutral_desc = ", ".join(neutrals) if neutrals else primary

    if room_type == "kitchen":
        targets = {
            "walls": f"Keep kitchen walls and backsplash surfaces cohesive in {primary}" + (f" with {neutral_desc}." if neutral_desc != primary else "."),
            "cabinetry_and_seating": f"Finish lower/upper cabinetry and counter stools in {secondary_desc}" + (f" balanced with {neutral_desc}." if neutral_desc != secondary_desc else "."),
            "surfaces_and_linens": f"Coordinate countertop/island tones and kitchen linen in {secondary_desc} and {accent_desc}.",
            "hardware_and_accents": f"Introduce {accent_desc} sparingly across cabinet pulls, faucets, pendants, and ceramics.",
        }
    elif room_type == "bathroom":
        targets = {
            "walls_and_tile": f"Anchor wall tiles and vanity plane cleanly in {primary}" + (f" with {neutral_desc}." if neutral_desc != primary else "."),
            "vanity_and_storage": f"Finish floating/floor vanity cabinetry in {secondary_desc}" + (f" balanced with {neutral_desc}." if neutral_desc != secondary_desc else "."),
            "bath_textiles": f"Layer waffle/cotton towels and bath mats in {secondary_desc} and {accent_desc}.",
            "fixtures_and_accents": f"Apply {accent_desc} sparingly across mirror frames, sconces, and hardware finishes.",
        }
    elif room_type == "home_office":
        targets = {
            "walls": f"Keep study walls calm in {primary}" + (f" with subtle {neutral_desc}." if neutral_desc != primary else "."),
            "desk_and_seating": f"Finish work desk, ergonomic chair, and shelving in {secondary_desc} / {neutral_desc}.",
            "textiles": f"Layer window shades and low-pile floor rug combining {secondary_desc} and {accent_desc}.",
            "task_accents": f"Apply {accent_desc} sparingly across task lamps, organizers, and framed art.",
        }
    else:
        targets = {
            "walls": f"Keep walls calm using {primary}" + (f" with subtle {neutral_desc} undertones." if neutral_desc != primary else "."),
            "furniture": f"Ground main furniture and timber pieces in {secondary_desc}" + (f" balanced with {neutral_desc}." if neutral_desc != secondary_desc else "."),
            "textiles": f"Layer curtains, soft furnishings, and rugs combining {secondary_desc} and {accent_desc}.",
            "decorative_and_accents": f"Introduce {accent_desc} sparingly across lampshades, vessels, art frames, hardware, and trim.",
        }
    if user_palette is not None and user_palette.preferred_material_tones:
        tones_text = ", ".join(user_palette.preferred_material_tones)
        furn_key = next((k for k in ("furniture", "cabinetry_and_seating", "vanity_and_storage", "desk_and_seating") if k in targets), "walls")
        targets[furn_key] = (
            f"Honor user material tones ({tones_text}) harmonized with {secondary_desc}."
        )

    return ColorStrategyPlan(
        source_precedence=source_precedence,
        primary_color=primary,
        secondary_colors=secondary,
        accent_colors=accents,
        neutral_colors=neutrals,
        application_targets=targets,
        limitations_note=_COLOR_LIMITATIONS_NOTE,
    )
