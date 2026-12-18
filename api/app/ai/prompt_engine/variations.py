"""Deterministic, non-structural creative variation directives for same-style generation."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class SameStyleVariationDirective:
    """Controlled visual variation cue preserving explicit user preferences & room geometry."""

    key: str
    label: str
    furniture_arrangement_cue: str
    material_combination_cue: str
    lighting_cue: str
    decor_accent_cue: str

    def render_prompt_block(self, variation_index: int) -> str:
        """Formats deterministic variation instructions appended after mandatory constraints."""
        return (
            f"13. VARIATION CREATIVE DIRECTION (Concept {variation_index + 1} — {self.label}):\n"
            f"- Furniture & layout nuance: {self.furniture_arrangement_cue}\n"
            f"- Materials & textures: {self.material_combination_cue}\n"
            f"- Lighting mood: {self.lighting_cue}\n"
            f"- Decor & compatible accents: {self.decor_accent_cue}\n"
            "- Priority rule: This variation cue only adjusts movable styling and finishes; "
            "it must NEVER override explicit user preferences, budget guidance, preservation locks, "
            "or mandatory architectural preservation constraints."
        )


SAME_STYLE_VARIATION_DIRECTIVES: tuple[SameStyleVariationDirective, ...] = (
    SameStyleVariationDirective(
        key="balanced_signature",
        label="Balanced Signature",
        furniture_arrangement_cue=(
            "Anchor movable seating and primary furnishings in a calm, symmetrical arrangement "
            "respecting natural circulation paths."
        ),
        material_combination_cue=(
            "Blend natural medium-toned wood with breathable woven upholstery and matte plaster finishes."
        ),
        lighting_cue=(
            "Layer balanced daylight clarity with warm diffused ambient lighting at eye level."
        ),
        decor_accent_cue=(
            "Introduce restrained ceramic vessels, framed minimal artwork, and one grounded greenery accent."
        ),
    ),
    SameStyleVariationDirective(
        key="warm_tactile",
        label="Warm Tactile",
        furniture_arrangement_cue=(
            "Emphasize an inviting, conversation-forward movable furniture grouping with rounded silhouettes."
        ),
        material_combination_cue=(
            "Foreground richly grained timber, textured bouclé or linen weaves, handwoven rugs, and subtle brushed metal accents."
        ),
        lighting_cue=(
            "Shift toward softer warm-evening glow from shaded lamps and indirect bounce illumination."
        ),
        decor_accent_cue=(
            "Add tactile throw cushions, artisanal pottery, and muted warm earth-toned accents compatible with the chosen palette."
        ),
    ),
    SameStyleVariationDirective(
        key="sculptural_minimal",
        label="Sculptural Minimal",
        furniture_arrangement_cue=(
            "Use lighter-profile movable pieces with generous negative space and crisp visual sightlines."
        ),
        material_combination_cue=(
            "Pair pale matte stone or limewash cues with refined timber legs and crisp flat-weave textiles."
        ),
        lighting_cue=(
            "Highlight clean natural light grazing walls paired with sleek low-glare architectural fixtures."
        ),
        decor_accent_cue=(
            "Curate fewer, larger-scale sculptural objects and understated tonal drapery for editorial calm."
        ),
    ),
    SameStyleVariationDirective(
        key="layered_editorial",
        label="Layered Editorial",
        furniture_arrangement_cue=(
            "Compose movable accent seating, side tables, and focal rugs in an asymmetric editorial balance."
        ),
        material_combination_cue=(
            "Combine contrasting matte and subtle-sheen finishes across stone tops, fluted wood, and patterned soft furnishings."
        ),
        lighting_cue=(
            "Create gentle contrast between bright focal task zones and warm ambient corner glow."
        ),
        decor_accent_cue=(
            "Layer curated books, botanical branches, and deeper compatible accent hues drawn strictly from the style palette."
        ),
    ),
)


def get_same_style_directive(variation_index: int) -> SameStyleVariationDirective:
    """Returns deterministic directive for a same-style variation index (0..3)."""
    if variation_index < 0 or variation_index >= len(SAME_STYLE_VARIATION_DIRECTIVES):
        raise ValueError(
            f"Unsupported same-style variation index {variation_index}; expected 0..{len(SAME_STYLE_VARIATION_DIRECTIVES) - 1}."
        )
    return SAME_STYLE_VARIATION_DIRECTIVES[variation_index]
