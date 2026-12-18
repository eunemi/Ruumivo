"""Tests baseline extraction, feature matching, occlusion vs removal, cosmetics, and user items."""

from __future__ import annotations

import copy
import unittest

from app.ai.errors import AIInvalidInputError
from app.ai.geometry_preservation.baseline import build_structural_baseline
from app.ai.geometry_preservation.feature_matching import match_structural_features
from app.ai.geometry_preservation.schemas import GeneratedImageObservations
from app.ai.geometry_preservation.service import GeometryPreservationService
from app.ai.geometry_preservation.technical_checks import (
    evaluate_technical_and_perspective_compatibility,
)
from app.ai.room_understanding.schemas import VisionRoomAnalysisOutput
from app.core.config import get_settings
from app.core.errors import ImageStateConflictError
from tests.ai.geometry_fixtures import (
    _make_base_raw_analysis,
    get_sixteen_synthetic_geometry_scenarios,
)


class GeometryComparisonTests(unittest.IsolatedAsyncioTestCase):
    """Covers baseline construction, correspondence matching, cosmetics, fixed utilities, and occlusion."""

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

    def test_structural_baseline_construction_and_identity_validation(self) -> None:
        s01 = self.scenarios["01_cosmetic_redesign_preserved"]
        baseline = build_structural_baseline(
            source_image_identity=s01.bundle.room_sha256,
            original_room_analysis=s01.bundle.room_analysis,
            prompt_package=s01.bundle.prompt_package,
        )
        self.assertEqual(baseline.source_image_identity, s01.bundle.room_sha256)
        self.assertEqual(baseline.original_aspect_ratio_label, "4:3")
        self.assertGreaterEqual(len(baseline.features), 5)

        # Reject mismatched source hash or unsuitable photograph
        with self.assertRaises(ImageStateConflictError):
            build_structural_baseline(
                source_image_identity="0" * 64,
                original_room_analysis=s01.bundle.room_analysis,
            )

        unsuitable_raw = _make_base_raw_analysis(suitability="unsuitable")
        unsuitable_analysis = s01.bundle.room_analysis.model_copy(
            update={"analysis": VisionRoomAnalysisOutput.model_validate(unsuitable_raw)}
        )
        with self.assertRaises(AIInvalidInputError):
            build_structural_baseline(
                source_image_identity=s01.bundle.room_sha256,
                original_room_analysis=unsuitable_analysis,
            )

    def test_one_to_one_openings_matching_prevents_duplicates_and_distinguishes_occlusion(self) -> None:
        s01 = self.scenarios["01_cosmetic_redesign_preserved"]
        # Two windows in baseline (left and background) + one door -> verified 1-to-1 without reuse
        two_win_raw = _make_base_raw_analysis(
            openings=[
                {
                    "opening_type": "window",
                    "location": "left_of_frame",
                    "frame_characteristics": "Left window.",
                    "visibility": "clearly_visible",
                    "wall_relationship": "Left wall.",
                    "preservation_constraint": "Preserve.",
                    "count_is_uncertain": False,
                    "uncertainty_note": None,
                    "approximate_region": None,
                },
                {
                    "opening_type": "window",
                    "location": "background",
                    "frame_characteristics": "Rear window.",
                    "visibility": "clearly_visible",
                    "wall_relationship": "Rear wall.",
                    "preservation_constraint": "Preserve.",
                    "count_is_uncertain": False,
                    "uncertainty_note": None,
                    "approximate_region": None,
                },
            ]
        )
        orig_analysis = s01.bundle.room_analysis.model_copy(
            update={"analysis": VisionRoomAnalysisOutput.model_validate(two_win_raw)}
        )
        baseline = build_structural_baseline(
            source_image_identity=s01.bundle.room_sha256,
            original_room_analysis=orig_analysis,
        )

        # Generated output only kept left window (removed rear window without occlusion)
        one_win_gen = copy.deepcopy(two_win_raw)
        one_win_gen["openings"] = [one_win_gen["openings"][0]]
        obs = GeneratedImageObservations(
            generated_output_identity=s01.generated_sha256,
            observation_method="synthetic_fixture",
            is_simulated=True,
            room_analysis=VisionRoomAnalysisOutput.model_validate(one_win_gen),
            image_width=400,
            image_height=300,
        )
        matching = match_structural_features(baseline=baseline, generated_observations=obs)
        opening_corr = [c for c in matching.correspondences if c.category == "openings"]
        used_gen_indices = [
            c.generated_feature_index for c in opening_corr if c.generated_feature_index is not None
        ]
        self.assertEqual(len(used_gen_indices), len(set(used_gen_indices)))
        self.assertEqual([c.status for c in opening_corr], ["preserved", "apparently_removed"])

        # Curtains covering opening -> classified as occluded, NOT apparently_removed
        s11 = self.scenarios["11_curtains_obscuring_opening"]
        base11 = build_structural_baseline(
            source_image_identity=s11.bundle.room_sha256,
            original_room_analysis=s11.bundle.room_analysis,
        )
        m11 = match_structural_features(
            baseline=base11, generated_observations=s11.request.generated_image_observations
        )
        left_win = next(c for c in m11.correspondences if c.baseline_location == "left_of_frame")
        self.assertEqual(left_win.status, "occluded")

    async def test_fixed_kitchen_utility_and_separate_user_furniture_preservation(self) -> None:
        service = GeometryPreservationService()
        # Kitchen with fixed built-in sink cabinetry missing in generated output -> rejected
        s01 = self.scenarios["01_cosmetic_redesign_preserved"]
        kitchen_orig_raw = _make_base_raw_analysis(
            room_type="kitchen",
            furniture=[
                {
                    "category": "cabinet",
                    "description": "Permanent fixed sink cabinet and plumbing counter along rear wall.",
                    "location": "background",
                    "apparent_color": "White",
                    "apparent_material": "wood_like",
                    "visibility": "clearly_visible",
                    "fixity": "fixed",
                    "uncertainty_note": None,
                    "approximate_region": None,
                }
            ],
        )
        kitchen_gen_raw = copy.deepcopy(kitchen_orig_raw)
        kitchen_gen_raw["existing_furniture"] = []  # fixed cabinetry removed!
        kitchen_gen_raw["architectural_features"] = [
            f for f in kitchen_gen_raw["architectural_features"] if f["feature_type"] == "wall"
        ]

        bad_kitchen_req = s01.request.model_copy(
            update={
                "original_room_analysis": s01.bundle.room_analysis.model_copy(
                    update={"analysis": VisionRoomAnalysisOutput.model_validate(kitchen_orig_raw)}
                ),
                "generated_image_observations": s01.observations.model_copy(  # type: ignore[union-attr]
                    update={"room_analysis": VisionRoomAnalysisOutput.model_validate(kitchen_gen_raw)}
                ),
            }
        )
        res = await service.validate_geometry(bad_kitchen_req)
        self.assertEqual(res.acceptance_status, "rejected")
        self.assertTrue(
            any(d.category == "fixed_architecture" and d.severity == "major" for d in res.structural_deviations)
        )

        # User furniture pinned ("existing teak sofa") missing in generated room does NOT fail structural geometry
        s16 = self.scenarios["16_user_requested_furniture_preservation"]
        req_missing_sofa = s16.request.model_copy(
            update={
                "generated_image_observations": GeneratedImageObservations(
                    generated_output_identity=s16.generated_sha256,
                    observation_method="synthetic_fixture",
                    is_simulated=True,
                    room_analysis=VisionRoomAnalysisOutput.model_validate(_make_base_raw_analysis(furniture=[])),
                    image_width=400,
                    image_height=300,
                    preserved_user_items_observed=(),
                )
            }
        )
        pref_res = await service.validate_geometry(req_missing_sofa)
        self.assertEqual(pref_res.acceptance_status, "accepted")
        self.assertEqual(pref_res.user_preference_consistency[0].status, "replaced_or_missing")

    def test_technical_compatibility_flags_orientation_flip_and_excludes_pixel_similarity(self) -> None:
        s01 = self.scenarios["01_cosmetic_redesign_preserved"]
        baseline = build_structural_baseline(
            source_image_identity=s01.bundle.room_sha256,
            original_room_analysis=s01.bundle.room_analysis,
        )
        tech, persp = evaluate_technical_and_perspective_compatibility(
            baseline=baseline,
            generated_width=300,
            generated_height=400,  # Portrait vs 400x300 Landscape flip!
            is_valid_image=True,
            generated_observations=s01.observations,
        )
        self.assertFalse(tech.orientation_consistent)
        self.assertEqual(persp.status, "material_change")
        self.assertFalse(persp.is_pixel_similarity_used)
