"""Tests schemas, catalog style profiles, color precedence, budget guidance, room rules, and conflicts."""

from __future__ import annotations

from decimal import Decimal
import unittest
from uuid import uuid4

from pydantic import ValidationError

from app.ai.prompt_engine.budget_rules import (
    BudgetGuidancePolicy,
    BudgetTierThresholds,
    build_budget_guidance,
)
from app.ai.prompt_engine.color_rules import resolve_color_strategy
from app.ai.prompt_engine.conflicts import detect_and_resolve_conflicts
from app.ai.prompt_engine.design_plan import build_deterministic_design_plan
from app.ai.prompt_engine.preservation import assemble_mandatory_preservation_rules
from app.ai.prompt_engine.room_rules import get_room_design_guidelines
from app.ai.prompt_engine.schemas import (
    CatalogStyleRecord,
    ColorPalettePreference,
    DesignPreferences,
)
from app.ai.prompt_engine.style_definitions import (
    SeededInteriorStyleCatalog,
    list_supported_approved_style_slugs,
    resolve_approved_style_profile,
)
from app.core.errors import InvalidInteriorStyleError
from app.schemas.rooms import ROOM_TYPES
from tests.ai.prompt_engine_fixtures import get_fifteen_synthetic_prompt_scenarios


class PromptEngineSchemasAndRulesTests(unittest.TestCase):
    """Verifies preference contracts, all 24 seeded styles, color priority, budget & conflict logic."""

    def test_valid_preferences_validation_and_rejection_cases(self) -> None:
        scenarios = get_fifteen_synthetic_prompt_scenarios()
        self.assertEqual(len(scenarios), 15)

        with self.assertRaises(ValidationError):
            DesignPreferences(room_type="living_room")  # neither style_id nor slug

        with self.assertRaises(ValidationError):
            DesignPreferences(
                room_type="garage",  # type: ignore[arg-type]
                interior_style_slug="modern-indian",
            )

        with self.assertRaises(ValidationError):
            DesignPreferences(
                room_type="living_room",
                interior_style_slug="modern-indian",
                budget_min=Decimal("10000"),
                budget_max=Decimal("5000"),
            )

        with self.assertRaises(ValidationError):
            DesignPreferences(
                room_type="living_room",
                interior_style_slug="modern-indian",
                design_notes="x" * 2001,
            )

        with self.assertRaises(ValidationError):
            ColorPalettePreference(primary_color="#ZZZZZZ")

        with self.assertRaises(ValidationError):
            ColorPalettePreference()

    def test_all_twenty_four_seeded_styles_resolve_and_inactive_or_unknown_reject(self) -> None:
        catalog = SeededInteriorStyleCatalog()
        slugs = list_supported_approved_style_slugs()
        self.assertEqual(len(slugs), 24)
        for slug in slugs:
            with self.subTest(slug=slug):
                profile = resolve_approved_style_profile(
                    style_id=None, style_slug=slug, catalog=catalog
                )
                self.assertEqual(profile.slug, slug)
                self.assertGreaterEqual(len(profile.characteristic_palette), 2)

        with self.assertRaises(InvalidInteriorStyleError):
            resolve_approved_style_profile(
                style_id=uuid4(), style_slug=None, catalog=catalog
            )

        inactive_rec = CatalogStyleRecord(
            id=uuid4(),
            slug="modern-indian",
            name="Modern Indian",
            description="Temporarily retired style description.",
            category="Indian",
            is_active=False,
        )
        inactive_catalog = SeededInteriorStyleCatalog(records=(inactive_rec,))
        with self.assertRaises(InvalidInteriorStyleError):
            resolve_approved_style_profile(
                style_id=inactive_rec.id, style_slug=None, catalog=inactive_catalog
            )

    def test_color_precedence_hierarchy(self) -> None:
        scenarios = get_fifteen_synthetic_prompt_scenarios()
        analysis, _ = scenarios["modern_indian_living_room"]
        catalog = SeededInteriorStyleCatalog()
        style = resolve_approved_style_profile(
            style_id=None, style_slug="japandi", catalog=catalog
        )

        # 1. Explicit user palette overrides style default cleanly
        custom = ColorPalettePreference(primary_color="#3E5C76", accent_colors=["#C58B70"])
        res_user = resolve_color_strategy(
            user_palette=custom, style=style, room_analysis=analysis
        )
        self.assertEqual(res_user.source_precedence, "explicit_user_palette")
        self.assertEqual(res_user.primary_color, "#3E5C76")

        # 2. Style default
        res_style = resolve_color_strategy(
            user_palette=None, style=style, room_analysis=analysis
        )
        self.assertEqual(res_style.source_precedence, "approved_style_default")
        self.assertEqual(res_style.primary_color, style.characteristic_palette[0])

        # 3. Compatible room analysis observations when style default omitted
        res_analysis = resolve_color_strategy(
            user_palette=None,
            style=style,
            room_analysis=analysis,
            use_style_palette_default=False,
        )
        self.assertEqual(res_analysis.source_precedence, "compatible_room_analysis")
        self.assertEqual(res_analysis.primary_color, "#F8F6F0")

        # 4. Neutral fallback when room analysis also lacks colors
        incomplete_analysis, _ = scenarios["incomplete_room_analysis"]
        res_neutral = resolve_color_strategy(
            user_palette=None,
            style=style,
            room_analysis=incomplete_analysis,
            use_style_palette_default=False,
        )
        self.assertEqual(res_neutral.source_precedence, "neutral_fallback")

    def test_budget_rules_never_invent_universal_thresholds_without_policy(self) -> None:
        # Unconfigured currency policy keeps qualitative user_specified_preference cleanly
        unconfigured = build_budget_guidance(
            budget_min=Decimal("20000"),
            budget_max=Decimal("50000"),
            currency="INR",
            redesign_intensity="light_refresh",
        )
        self.assertEqual(unconfigured.budget_tier, "user_specified_preference")
        self.assertNotIn("cost ₹", unconfigured.guidance_summary.lower())

        policy = BudgetGuidancePolicy(
            currency_thresholds={
                "INR": BudgetTierThresholds(
                    cosmetic_upper_bound=Decimal("60000"),
                    balanced_upper_bound=Decimal("250000"),
                )
            }
        )
        cosmetic = build_budget_guidance(
            budget_min=Decimal("15000"),
            budget_max=Decimal("45000"),
            currency="INR",
            redesign_intensity="light_refresh",
            policy=policy,
        )
        self.assertEqual(cosmetic.budget_tier, "cosmetic_refresh")

    def test_room_guidelines_mandatory_preservation_and_conflicts(self) -> None:
        for rt in ROOM_TYPES:
            guidelines = get_room_design_guidelines(rt)
            self.assertGreaterEqual(len(guidelines), 2)

        kitchen_rules = assemble_mandatory_preservation_rules(room_type="kitchen")
        self.assertTrue(any(r.rule_id == "preserve_fixed_plumbing_utility" for r in kitchen_rules))

        scenarios = get_fifteen_synthetic_prompt_scenarios()
        analysis, bad_prefs = scenarios["conflicting_user_instructions"]
        catalog = SeededInteriorStyleCatalog()
        style = resolve_approved_style_profile(
            style_id=None, style_slug="modern-indian", catalog=catalog
        )
        conflicts, _ = detect_and_resolve_conflicts(
            preferences=bad_prefs, style=style, room_analysis=analysis
        )
        conflict_ids = {c.conflict_id for c in conflicts}
        self.assertIn("mandatory_preservation_violation", conflict_ids)
        self.assertIn("preserve_replace_contradiction", conflict_ids)

        # Deterministic DesignPlan retains non-overridable rules even with user custom palette
        good_analysis, custom_prefs = scenarios["user_selected_custom_palette"]
        plan = build_deterministic_design_plan(
            preferences=custom_prefs,
            style=resolve_approved_style_profile(
                style_id=None, style_slug="japandi", catalog=catalog
            ),
            room_analysis=good_analysis,
        )
        self.assertEqual(plan.color_strategy.primary_color, "#3E5C76")
        self.assertGreaterEqual(len(plan.mandatory_preservation_constraints), 9)

        # Kitchen plan excludes inappropriate living-room sofas/coffee tables cleanly
        kitchen_analysis, kitchen_prefs = scenarios["contemporary_kitchen"]
        kitchen_plan = build_deterministic_design_plan(
            preferences=kitchen_prefs,
            style=resolve_approved_style_profile(
                style_id=None, style_slug="contemporary", catalog=catalog
            ),
            room_analysis=kitchen_analysis,
        )
        combined_kitchen_text = " ".join(
            (*kitchen_plan.furniture_strategy, *kitchen_plan.decorative_strategy)
        ).lower()
        self.assertNotIn("coffee table", combined_kitchen_text)
        self.assertNotIn("cushion", combined_kitchen_text)
