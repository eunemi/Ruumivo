"""Configurable budget-aware styling rules avoiding fabricated pricing or universal thresholds."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal

from app.ai.prompt_engine.schemas import BudgetGuidancePlan, RedesignIntensity
from app.schemas.rooms import SupportedCurrency


@dataclass(frozen=True, slots=True)
class BudgetTierThresholds:
    """Explicitly configurable currency-specific cutoffs (not universal purchasing-power constants)."""

    cosmetic_upper_bound: Decimal
    balanced_upper_bound: Decimal


@dataclass(frozen=True, slots=True)
class BudgetGuidancePolicy:
    """Configurable server policy mapping approved currency bands when explicitly configured."""

    currency_thresholds: dict[SupportedCurrency, BudgetTierThresholds] | None = None


_BUDGET_DISCLAIMER = (
    "Budget guidance shapes visual material complexity only; it does not estimate actual "
    "renovation cost, verify regional purchasing power, guarantee retail availability, or quote product prices."
)


def build_budget_guidance(
    *,
    budget_min: Decimal | None,
    budget_max: Decimal | None,
    currency: SupportedCurrency,
    redesign_intensity: RedesignIntensity,
    policy: BudgetGuidancePolicy | None = None,
) -> BudgetGuidancePlan:
    """Converts budget preference and redesign intensity into safe visual guidance."""
    has_budget = budget_min is not None or budget_max is not None

    if not has_budget:
        intensity_priorities = {
            "light_refresh": (
                "Favor keeping healthy existing furniture frames while refreshing textiles, paint tones, and portable lamps.",
                "Emphasize high-impact low-disruption cosmetic accessories.",
            ),
            "balanced_makeover": (
                "Balance selective replacement of dated movable furniture with coordinated textiles and practical finishes.",
                "Keep room architectural envelope intact without bespoke construction styling.",
            ),
            "complete_restyle": (
                "Explore comprehensive movable furniture, material palette, and decorative lighting coordination within room layout.",
                "Keep walls, windows, and fixed architectural bones strictly unchanged.",
            ),
        }
        return BudgetGuidancePlan(
            budget_specified=False,
            budget_tier="unspecified",
            currency=currency,
            guidance_summary=(
                "No numeric budget specified; focus on practical, cohesive styling aligned with "
                f"'{redesign_intensity}' redesign scope without custom structural work."
            ),
            visual_priorities=intensity_priorities[redesign_intensity],
            disclaimer=_BUDGET_DISCLAIMER,
        )

    effective_policy = policy or BudgetGuidancePolicy()
    thresholds = (
        effective_policy.currency_thresholds.get(currency)
        if effective_policy.currency_thresholds
        else None
    )

    if thresholds is None:
        return BudgetGuidancePlan(
            budget_specified=True,
            budget_tier="user_specified_preference",
            currency=currency,
            guidance_summary=(
                f"User specified budget range preference in {currency} without regional purchasing-power "
                f"thresholds configured; align visual styling with '{redesign_intensity}' prioritizing practical, "
                "attainable furnishings, reuse where fitting, and proportionate material finishes."
            ),
            visual_priorities=(
                "Favor practical retail-plausible furniture silhouettes over ultra-bespoke millwork.",
                "Encourage retaining suitable core pieces alongside value-conscious cushions, rugs, and lighting.",
                "Avoid unrequested luxury marble walls or custom architectural remodeling cues.",
            ),
            disclaimer=_BUDGET_DISCLAIMER,
        )

    reference_cap = budget_max if budget_max is not None else budget_min
    assert reference_cap is not None
    if reference_cap <= thresholds.cosmetic_upper_bound:
        return BudgetGuidancePlan(
            budget_specified=True,
            budget_tier="cosmetic_refresh",
            currency=currency,
            guidance_summary=(
                f"Configured {currency} cosmetic band aligns with practical soft-furnishing, paint, lighting, "
                "and selective accessory updates while retaining primary movable seating/bedding."
            ),
            visual_priorities=(
                "Prioritize retaining suitable existing major furniture frames.",
                "Focus visual transformation on wall paint, curtains, area rugs, cushions, and affordable accent lamps.",
                "Avoid suggesting bespoke built-in joinery or full-room luxury furniture replacement.",
            ),
            disclaimer=_BUDGET_DISCLAIMER,
        )

    if reference_cap <= thresholds.balanced_upper_bound:
        return BudgetGuidancePlan(
            budget_specified=True,
            budget_tier="balanced_investment",
            currency=currency,
            guidance_summary=(
                f"Configured {currency} balanced band supports selective movable furniture upgrades, "
                "mid-tier natural veneers/fabrics, and cohesive ambient lighting without structural remodeling."
            ),
            visual_priorities=(
                "Selectively upgrade worn focal pieces while blending complementary existing storage.",
                "Use practical engineered/solid timber looks, textured weaves, and coordinated pendants/lamps.",
            ),
            disclaimer=_BUDGET_DISCLAIMER,
        )

    return BudgetGuidancePlan(
        budget_specified=True,
        budget_tier="extensive_restyle",
        currency=currency,
        guidance_summary=(
            f"Configured {currency} upper band supports elevated natural materials, cohesive curated "
            "movable furnishings, and layered architectural-safe ambient lighting."
        ),
        visual_priorities=(
            "Specify refined natural upholstery, honed stone-look accents, rich timber joinery, and layered fixtures.",
            "Still avoid structural wall removals or fabricated bespoke construction engineering.",
        ),
        disclaimer=_BUDGET_DISCLAIMER,
    )
