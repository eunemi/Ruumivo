"""Synthetic room analysis and design preference fixtures (clearly offline test fixtures)."""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

from app.ai.prompt_engine.schemas import (
    ColorPalettePreference,
    DesignPreferences,
)
from app.ai.room_understanding.instructions import ROOM_ANALYSIS_INSTRUCTION_VERSION
from app.ai.room_understanding.provenance import RoomAnalysisProvenance
from app.ai.room_understanding.schemas import (
    ROOM_ANALYSIS_SCHEMA_VERSION,
    RoomTypeComparison,
    VisionRoomAnalysisOutput,
)
from app.ai.room_understanding.service import RoomAnalysisResult
from app.ai.room_understanding.validation import (
    MANDATORY_APPLICATION_PRESERVATION_RULES,
    ROOM_ANALYSIS_DISCLAIMER,
)
from app.ai.usage import build_usage_metadata
from app.schemas.rooms import RoomType
from tests.ai.room_understanding_fixtures import (
    build_base_synthetic_analysis,
    make_missing_optionals_fixture,
)


def wrap_synthetic_room_analysis(
    raw_output: dict[str, Any],
    *,
    user_selected_room_type: RoomType = "living_room",
    source_sha256: str = "a" * 64,
) -> RoomAnalysisResult:
    """Wraps a synthetic VisionRoomAnalysisOutput dictionary cleanly into RoomAnalysisResult."""
    parsed = VisionRoomAnalysisOutput.model_validate(raw_output)
    detected = parsed.room_type.detected_room_type
    return RoomAnalysisResult(
        schema_version=ROOM_ANALYSIS_SCHEMA_VERSION,
        analysis=parsed,
        room_type_comparison=RoomTypeComparison(
            user_selected_room_type=user_selected_room_type,
            detected_room_type=detected,
            matches_user_selection=(detected == user_selected_room_type),
            mismatch_note=None
            if detected == user_selected_room_type
            else "Synthetic fixture mismatch note.",
        ),
        mandatory_preservation_rules=MANDATORY_APPLICATION_PRESERVATION_RULES,
        deterministic_pixel_colors=(),
        disclaimer=ROOM_ANALYSIS_DISCLAIMER,
        provenance=RoomAnalysisProvenance(
            analysis_schema_version=ROOM_ANALYSIS_SCHEMA_VERSION,
            analysis_instruction_version=ROOM_ANALYSIS_INSTRUCTION_VERSION,
            provider="deterministic_test",
            model_id="ruumivo-test-vision-v1",
            source_image_path=f"11111111-1111-1111-1111-111111111111/22222222-2222-2222-2222-222222222222/33333333-3333-3333-3333-333333333333/fixture.jpg",
            source_image_sha256=source_sha256,
            source_image_width=1024,
            source_image_height=768,
            provider_request_id="sim-prompt-fixture",
            analyzed_at=datetime(2026, 12, 18, 0, 0, tzinfo=UTC),
            processing_duration_ms=10,
            is_simulated=True,
        ),
        usage=build_usage_metadata(
            provider="deterministic_test",
            model_id="ruumivo-test-vision-v1",
            operation_type="vision_analysis",
            request_duration_ms=10,
            input_tokens=1500,
            output_tokens=220,
            is_simulated=True,
        ),
    )


def get_fifteen_synthetic_prompt_scenarios() -> dict[str, tuple[RoomAnalysisResult, DesignPreferences]]:
    """Returns all 15 synthetic Section 24 prompt engineering scenarios (clearly labeled simulated)."""
    living_ok = wrap_synthetic_room_analysis(
        build_base_synthetic_analysis(detected_room_type="living_room"),
        user_selected_room_type="living_room",
    )
    bedroom_ok = wrap_synthetic_room_analysis(
        build_base_synthetic_analysis(detected_room_type="bedroom"),
        user_selected_room_type="bedroom",
    )
    office_ok = wrap_synthetic_room_analysis(
        build_base_synthetic_analysis(detected_room_type="home_office"),
        user_selected_room_type="home_office",
    )
    kitchen_raw = build_base_synthetic_analysis(
        detected_room_type="kitchen",
        room_description="Synthetic L-shaped home kitchen with fixed cabinetry and daylight window.",
    )
    kitchen_raw["design_opportunities"] = [
        {
            "category": "color_palette",
            "suggestion": "Refresh visible cabinet shutter tones and backsplash matte finishes harmonizing cleanly.",
            "rationale": "Cosmetic finish improvement without altering plumbing or utilities.",
        }
    ]
    kitchen_ok = wrap_synthetic_room_analysis(
        kitchen_raw,
        user_selected_room_type="kitchen",
    )
    small_apt = wrap_synthetic_room_analysis(
        build_base_synthetic_analysis(
            detected_room_type="living_room",
            room_description="Compact urban Indian flat living hall with ceiling fan and balcony slider.",
        ),
        user_selected_room_type="living_room",
    )
    unfurnished = wrap_synthetic_room_analysis(
        build_base_synthetic_analysis(detected_room_type="bedroom", furniture=[], decorative=[]),
        user_selected_room_type="bedroom",
    )
    incomplete = wrap_synthetic_room_analysis(
        make_missing_optionals_fixture(),
        user_selected_room_type="living_room",
    )
    unsuitable = wrap_synthetic_room_analysis(
        build_base_synthetic_analysis(
            detected_room_type="unknown",
            suitability="unsuitable",
            issues=["non_room_photograph"],
        ),
        user_selected_room_type="living_room",
    )

    return {
        "modern_indian_living_room": (
            living_ok,
            DesignPreferences(
                room_type="living_room",
                interior_style_slug="modern-indian",
                furniture_preferences=["Cane-accented accent chair"],
                material_preferences=["Warm teakwood", "Handloom cotton"],
            ),
        ),
        "traditional_indian_bedroom": (
            bedroom_ok,
            DesignPreferences(
                room_type="bedroom",
                interior_style_slug="traditional-indian",
                lighting_preferences=["Warm golden bedside table lamps"],
            ),
        ),
        "minimalist_home_office": (
            office_ok,
            DesignPreferences(
                room_type="home_office",
                interior_style_slug="soft-minimal",
                theme="calm desk ergonomics",
            ),
        ),
        "scandinavian_living_room": (
            living_ok,
            DesignPreferences(room_type="living_room", interior_style_slug="scandinavian"),
        ),
        "japandi_bedroom": (
            bedroom_ok,
            DesignPreferences(room_type="bedroom", interior_style_slug="japandi"),
        ),
        "contemporary_kitchen": (
            kitchen_ok,
            DesignPreferences(room_type="kitchen", interior_style_slug="contemporary"),
        ),
        "small_apartment_interior": (
            small_apt,
            DesignPreferences(
                room_type="living_room",
                interior_style_slug="modern-indian",
                design_notes="Keep compact clearances open around the balcony slider.",
            ),
        ),
        "unfurnished_room": (
            unfurnished,
            DesignPreferences(
                room_type="bedroom",
                interior_style_slug="earthy",
                redesign_intensity="complete_restyle",
            ),
        ),
        "budget_conscious_cosmetic_refresh": (
            living_ok,
            DesignPreferences(
                room_type="living_room",
                interior_style_slug="cozy",
                budget_min=Decimal("15000.00"),
                budget_max=Decimal("45000.00"),
                currency="INR",
                redesign_intensity="light_refresh",
            ),
        ),
        "premium_interior_restyling": (
            living_ok,
            DesignPreferences(
                room_type="living_room",
                interior_style_slug="contemporary-indian",
                budget_min=Decimal("350000.00"),
                budget_max=Decimal("700000.00"),
                currency="INR",
                redesign_intensity="complete_restyle",
            ),
        ),
        "user_selected_custom_palette": (
            living_ok,
            DesignPreferences(
                room_type="living_room",
                interior_style_slug="japandi",
                color_palette=ColorPalettePreference(
                    primary_color="#3E5C76",
                    secondary_colors=["#F0EBD8"],
                    accent_colors=["#C58B70"],
                ),
            ),
        ),
        "furniture_preservation_preferences": (
            living_ok,
            DesignPreferences(
                room_type="living_room",
                interior_style_slug="modern-indian",
                items_to_preserve=["three-seater sofa"],
                items_to_replace=["coffee table"],
            ),
        ),
        "conflicting_user_instructions": (
            living_ok,
            DesignPreferences(
                room_type="living_room",
                interior_style_slug="modern-indian",
                items_to_preserve=["three-seater sofa"],
                items_to_replace=["sofa"],
                design_notes="Please remove the left window completely for an accent wall.",
            ),
        ),
        "incomplete_room_analysis": (
            incomplete,
            DesignPreferences(room_type="living_room", interior_style_slug="scandinavian"),
        ),
        "unsuitable_room_photograph_analysis": (
            unsuitable,
            DesignPreferences(room_type="living_room", interior_style_slug="contemporary"),
        ),
    }
