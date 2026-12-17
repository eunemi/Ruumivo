"""Tests strict versioning, enum/collection bounds, and schema validation for room analysis."""

from __future__ import annotations

import unittest

from pydantic import ValidationError

from app.ai.room_understanding.schemas import (
    ROOM_ANALYSIS_SCHEMA_VERSION,
    DominantColorObservation,
    OptionalNormalizedRegion,
    VisionRoomAnalysisOutput,
)
from tests.ai.room_understanding_fixtures import (
    build_base_synthetic_analysis,
    get_eleven_synthetic_room_scenarios,
    make_missing_optionals_fixture,
)


class RoomAnalysisSchemaTests(unittest.TestCase):
    """Covers valid/invalid schemas, nullability, enum rejection, hex validation, and limits."""

    def test_all_eleven_synthetic_room_scenarios_validate_cleanly(self) -> None:
        scenarios = get_eleven_synthetic_room_scenarios()
        self.assertEqual(len(scenarios), 11)
        for name, raw_payload in scenarios.items():
            with self.subTest(scenario=name):
                parsed = VisionRoomAnalysisOutput.model_validate(raw_payload)
                self.assertEqual(parsed.schema_version, ROOM_ANALYSIS_SCHEMA_VERSION)

    def test_unknown_values_and_missing_optional_fields_supported(self) -> None:
        minimal = make_missing_optionals_fixture()
        parsed = VisionRoomAnalysisOutput.model_validate(minimal)
        self.assertEqual(parsed.ceiling.ceiling_type, "unknown")
        self.assertEqual(parsed.flooring.material_appearance, "unknown")
        self.assertIsNone(parsed.ceiling.apparent_color)
        self.assertEqual(parsed.existing_furniture, [])

    def test_rejects_extra_fields_confidence_hallucinations_and_bad_enums(self) -> None:
        bad_extra = build_base_synthetic_analysis()
        bad_extra["confidence_score"] = 0.99
        with self.assertRaises(ValidationError):
            VisionRoomAnalysisOutput.model_validate(bad_extra)

        bad_enum = build_base_synthetic_analysis(detected_room_type="spaceship_bridge")
        with self.assertRaises(ValidationError):
            VisionRoomAnalysisOutput.model_validate(bad_enum)

        bad_schema_ver = build_base_synthetic_analysis()
        bad_schema_ver["schema_version"] = "9.9.9"
        with self.assertRaises(ValidationError):
            VisionRoomAnalysisOutput.model_validate(bad_schema_ver)

    def test_enforces_collection_text_hex_and_optional_bbox_bounds(self) -> None:
        # Exceeds max_length=25 for existing_furniture
        too_many_items = [
            {
                "category": "chair",
                "description": f"Chair #{i}",
                "location": "center_frame",
            }
            for i in range(26)
        ]
        bad_count_payload = build_base_synthetic_analysis(furniture=too_many_items)
        with self.assertRaises(ValidationError):
            VisionRoomAnalysisOutput.model_validate(bad_count_payload)

        # Exceeds room_description max length (600 chars)
        too_long_desc = build_base_synthetic_analysis(room_description="x" * 601)
        with self.assertRaises(ValidationError):
            VisionRoomAnalysisOutput.model_validate(too_long_desc)

        # NUL control bytes rejected
        nul_desc = build_base_synthetic_analysis(room_description="Nice\x00room")
        with self.assertRaises(ValidationError):
            VisionRoomAnalysisOutput.model_validate(nul_desc)

        # Hex color format normalization and rejection
        valid_color = DominantColorObservation(
            color_name="Warm Ivory",
            approximate_hex="#f8f6f0",
            associated_surface_or_object="Wall",
        )
        self.assertEqual(valid_color.approximate_hex, "#F8F6F0")
        with self.assertRaises(ValidationError):
            DominantColorObservation(
                color_name="Warm Ivory",
                approximate_hex="not-hex",
                associated_surface_or_object="Wall",
            )

        # Optional normalized region bounds [0..1] and x_max > x_min
        valid_box = OptionalNormalizedRegion(x_min=0.1, y_min=0.2, x_max=0.6, y_max=0.8)
        self.assertEqual(valid_box.x_max, 0.6)
        with self.assertRaises(ValidationError):
            OptionalNormalizedRegion(x_min=0.7, y_min=0.2, x_max=0.4, y_max=0.8)
        with self.assertRaises(ValidationError):
            OptionalNormalizedRegion(x_min=-0.1, y_min=0.2, x_max=0.6, y_max=0.8)
