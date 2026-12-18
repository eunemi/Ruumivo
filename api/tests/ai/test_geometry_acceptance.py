"""Tests all 16 Section 31 scenarios, scoring methodology, acceptance gates, prompt refinement, and masks."""

from __future__ import annotations

import unittest

from app.ai.capabilities import ModelCapabilitySpec
from app.ai.errors import AIInvalidInputError
from app.ai.geometry_preservation.acceptance_policy import (
    DEFAULT_CATEGORY_WEIGHTS,
    GeometryAcceptancePolicy,
    evaluate_geometry_acceptance,
)
from app.ai.geometry_preservation.baseline import build_structural_baseline
from app.ai.geometry_preservation.feature_matching import FeatureMatchingOutput
from app.ai.geometry_preservation.mask_and_multimodal import (
    MaskSpecificationContract,
    validate_mask_contract_for_capability,
)
from app.ai.geometry_preservation.prompt_refinement import (
    build_geometry_refinement_suggestion,
)
from app.ai.geometry_preservation.schemas import (
    CameraPerspectiveAssessment,
    FeatureCorrespondenceRecord,
    StructuralDeviation,
    TechnicalGeometryCompatibility,
)
from app.ai.geometry_preservation.service import GeometryPreservationService
from app.core.config import get_settings
from tests.ai.geometry_fixtures import get_sixteen_synthetic_geometry_scenarios


class GeometryAcceptanceTests(unittest.IsolatedAsyncioTestCase):
    """Verifies conservative acceptance outcomes, unknown handling, critical overrides, and refinement."""

    def setUp(self) -> None:
        self.settings = get_settings(
            env_file=None,
            app_env="testing",
            ai_enabled=True,
            ai_generation_enabled=True,
            ai_test_adapters_enabled=True,
            ai_image_provider="deterministic_test",
            ai_image_model="ruumivo-test-image-v1",
        )
        self.scenarios = get_sixteen_synthetic_geometry_scenarios(self.settings)

    async def test_all_sixteen_synthetic_scenarios_produce_expected_outcomes(self) -> None:
        service = GeometryPreservationService(settings=self.settings)
        self.assertEqual(len(self.scenarios), 16)

        for name, case in self.scenarios.items():
            with self.subTest(scenario=name):
                res = await service.validate_geometry(case.request)
                self.assertEqual(res.acceptance_status, case.expected_acceptance)
                if name != "15_incomplete_generated_analysis":
                    self.assertTrue(res.is_simulated)
                    self.assertGreater(res.evidence_coverage, 0.0)
                else:
                    self.assertEqual(res.evidence_coverage, 0.0)
                    self.assertEqual(res.evaluation_method, "technical_only")

    def test_unknown_categories_never_count_as_pass_and_critical_override_enforced(self) -> None:
        policy = GeometryAcceptancePolicy(min_required_evidence_coverage=0.60)
        tech = TechnicalGeometryCompatibility(
            is_valid_image=True,
            original_width=400,
            original_height=300,
            generated_width=400,
            generated_height=300,
            aspect_ratio_delta=0.0,
            aspect_ratio_compatible=True,
            orientation_consistent=True,
        )
        persp_ok = CameraPerspectiveAssessment(
            status="consistent",
            aspect_ratio_compatible=True,
            aspect_ratio_delta=0.0,
            orientation_consistent=True,
            notes="Perspective looks consistent.",
        )

        # Insufficient evidence coverage (<0.60) yields review_required even with perfect sub-scores
        low_cov_matching = FeatureMatchingOutput(
            correspondences=(
                FeatureCorrespondenceRecord(
                    correspondence_id="corr_ceil_01",
                    category="ceiling_and_floor",
                    subtype="ceiling",
                    status="preserved",
                    match_kind="exact_category_and_location",
                    explanation="Ceiling ok.",
                ),
            ),
            preserved_features=("ceiling",),
            uncertain_features=(),
            user_preservation_results=(),
        )
        out_low = evaluate_geometry_acceptance(
            policy=policy,
            matching=low_cov_matching,
            deviations=(),
            perspective=persp_ok,
            technical=tech,
            has_semantic_observations=True,
        )
        # Only camera_perspective (0.20) + ceiling_and_floor (0.15) = 0.35 < 0.60
        self.assertEqual(out_low.evidence_coverage, 0.35)
        self.assertEqual(out_low.acceptance_status, "review_required")
        assert out_low.optional_score is not None
        self.assertFalse(out_low.optional_score.unknown_treated_as_pass)
        self.assertEqual(sum(DEFAULT_CATEGORY_WEIGHTS.values()), 1.0)

        # Critical deviation forces rejected + critical_override_applied even with high coverage
        crit_dev = StructuralDeviation(
            deviation_id="dev_crit",
            category="openings",
            affected_feature="window (left_of_frame)",
            severity="critical",
            original_observation="Window present.",
            generated_observation="Window removed.",
            evidence_source="synthetic_fixture",
            explanation="Left window confirmed removed.",
            recommended_action="Regenerate with explicit window pin.",
        )
        full_matching = FeatureMatchingOutput(
            correspondences=(
                FeatureCorrespondenceRecord(
                    correspondence_id="c1",
                    category="openings",
                    subtype="window",
                    status="apparently_removed",
                    match_kind="unmatched_missing",
                    explanation="Missing window.",
                ),
                FeatureCorrespondenceRecord(
                    correspondence_id="c2",
                    category="wall_boundaries",
                    subtype="wall",
                    status="preserved",
                    match_kind="exact_category_and_location",
                    explanation="Walls preserved.",
                ),
                FeatureCorrespondenceRecord(
                    correspondence_id="c3",
                    category="ceiling_and_floor",
                    subtype="ceiling",
                    status="preserved",
                    match_kind="exact_category_and_location",
                    explanation="Ceiling ok.",
                ),
                FeatureCorrespondenceRecord(
                    correspondence_id="c4",
                    category="fixed_architecture",
                    subtype="column",
                    status="preserved",
                    match_kind="exact_category_and_location",
                    explanation="Column ok.",
                ),
            ),
            preserved_features=("walls", "ceiling", "column"),
            uncertain_features=(),
            user_preservation_results=(),
        )
        out_crit = evaluate_geometry_acceptance(
            policy=policy,
            matching=full_matching,
            deviations=(crit_dev,),
            perspective=persp_ok,
            technical=tech,
            has_semantic_observations=True,
        )
        self.assertEqual(out_crit.acceptance_status, "rejected")
        assert out_crit.optional_score is not None
        self.assertTrue(out_crit.optional_score.critical_override_applied)

    def test_refinement_suggestions_and_mask_capability_contracts(self) -> None:
        # Refinement produces concrete opening/camera guidance without auto-execution
        dev = StructuralDeviation(
            deviation_id="dev_01",
            category="openings",
            affected_feature="window (left_of_frame)",
            severity="critical",
            original_observation="Window at left.",
            generated_observation="Window moved.",
            evidence_source="synthetic_fixture",
            explanation="Relocated window.",
            recommended_action="Pin window.",
        )
        suggestion = build_geometry_refinement_suggestion(
            acceptance_status="rejected", deviations=(dev,)
        )
        self.assertTrue(suggestion.should_refine)
        self.assertTrue(suggestion.requires_separate_authorization)
        self.assertIn("openings", suggestion.priority_focus)
        self.assertGreater(len(suggestion.suggested_opening_constraints), 0)

        # Mask capability checks: unsupported model vs explicit polarity vs dimension mismatch
        no_mask_cap = ModelCapabilitySpec(
            provider="vertex_ai",
            model_id="gemini-3.1-flash-image",
            operation="image_generation",
            approval_state="pending_approval",
            supports_reference_image_edit=True,
            supports_mask_editing=False,
            documentation_source="Pre-PoC spec",
        )
        mask_ok = MaskSpecificationContract(
            width=400,
            height=300,
            semantics="transparent_alpha_editable_opaque_protected",
        )
        report_no_mask = validate_mask_contract_for_capability(
            mask=mask_ok, reference_width=400, reference_height=300, capability=no_mask_cap
        )
        self.assertFalse(report_no_mask.supported)

        mask_cap = no_mask_cap.model_copy(update={"supports_mask_editing": True})
        with self.assertRaises(AIInvalidInputError):
            validate_mask_contract_for_capability(
                mask=mask_ok, reference_width=800, reference_height=600, capability=mask_cap
            )
        with self.assertRaises(AIInvalidInputError):
            validate_mask_contract_for_capability(
                mask=MaskSpecificationContract(
                    width=400, height=300, semantics="explicit_provider_spec_required"
                ),
                reference_width=400,
                reference_height=300,
                capability=mask_cap,
            )
        report_ok = validate_mask_contract_for_capability(
            mask=mask_ok, reference_width=400, reference_height=300, capability=mask_cap
        )
        self.assertTrue(report_ok.supported)
