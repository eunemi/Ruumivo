"""All 16 Section 31 synthetic room geometry comparison fixtures (clearly offline simulated)."""

from __future__ import annotations

import copy
from dataclasses import dataclass
import hashlib
from typing import Any

from app.ai.generation.schemas import GeneratedOutputItem, GenerationQualityMetrics
from app.ai.geometry_preservation.schemas import (
    GeneratedImageObservations,
    GeometryAcceptanceOutcome,
    GeometryComparisonRequest,
)
from app.ai.room_understanding.schemas import VisionRoomAnalysisOutput
from app.core.config import Settings
from tests.ai.generation_fixtures import (
    SyntheticGenerationBundle,
    build_base_generation_bundle,
    make_textured_room_bytes,
)
from tests.ai.room_understanding_fixtures import build_base_synthetic_analysis


@dataclass(frozen=True)
class GeometryScenarioCase:
    """One labeled synthetic comparison scenario with expected outcome and request builder."""

    name: str
    description: str
    expected_acceptance: GeometryAcceptanceOutcome
    bundle: SyntheticGenerationBundle
    generated_bytes: bytes
    generated_sha256: str
    generated_width: int
    generated_height: int
    observations: GeneratedImageObservations | None
    request: GeometryComparisonRequest


def _make_base_raw_analysis(
    *,
    room_type: str = "living_room",
    openings: list[dict[str, Any]] | None = None,
    features: list[dict[str, Any]] | None = None,
    furniture: list[dict[str, Any]] | None = None,
    ceiling_type: str = "flat_ceiling",
    floor_material: str = "tile",
    suitability: str = "suitable",
    issues: list[str] | None = None,
    uncertainties: list[str] | None = None,
) -> dict[str, Any]:
    raw = build_base_synthetic_analysis(
        detected_room_type=room_type,
        ceiling_type=ceiling_type,
        floor_material=floor_material,
        suitability=suitability,
        issues=issues,
        openings=openings
        or [
            {
                "opening_type": "window",
                "location": "left_of_frame",
                "frame_characteristics": "Double casement window on left wall.",
                "visibility": "clearly_visible",
                "wall_relationship": "Set into left perimeter wall.",
                "preservation_constraint": "Preserve left window position.",
                "count_is_uncertain": False,
                "uncertainty_note": None,
                "approximate_region": None,
            },
            {
                "opening_type": "door",
                "location": "background",
                "frame_characteristics": "Single wooden entry door on rear wall.",
                "visibility": "clearly_visible",
                "wall_relationship": "Set into background perimeter wall.",
                "preservation_constraint": "Preserve rear entry door location.",
                "count_is_uncertain": False,
                "uncertainty_note": None,
                "approximate_region": None,
            },
        ],
        furniture=furniture,
    )
    if features is not None:
        raw["architectural_features"] = features
    else:
        raw["architectural_features"] = [
            {
                "feature_type": "wall",
                "description": "Primary rear wall plane bounding room depth.",
                "location": "background",
                "visibility": "clearly_visible",
                "preservation_recommendation": "Maintain rear wall alignment.",
                "uncertainty_note": None,
                "approximate_region": None,
            },
            {
                "feature_type": "column",
                "description": "Structural vertical column at right wall intersection.",
                "location": "right_of_frame",
                "visibility": "clearly_visible",
                "preservation_recommendation": "Preserve structural column.",
                "uncertainty_note": None,
                "approximate_region": None,
            },
        ]
    if uncertainties is not None:
        raw["uncertainties"] = uncertainties
    raw["decorative_elements"] = []
    return raw


def _make_gen_output_item(raw_bytes: bytes, *, w: int, h: int) -> tuple[GeneratedOutputItem, str]:
    sha = hashlib.sha256(raw_bytes).hexdigest()
    item = GeneratedOutputItem(
        output_index=0,
        content_type="image/jpeg",
        width=w,
        height=h,
        size_bytes=len(raw_bytes),
        sha256=sha,
        artifact_data=raw_bytes,
        quality=GenerationQualityMetrics(
            technical_status="passed",
            geometry_validation_status="not_evaluated",
            output_width=w,
            output_height=h,
            aspect_ratio_delta=0.0,
            min_channel_stddev=18.0,
            mean_channel_stddev=20.0,
        ),
    )
    return item, sha


def _scenario(
    *,
    name: str,
    description: str,
    expected_acceptance: GeometryAcceptanceOutcome,
    settings: Settings,
    baseline_raw: dict[str, Any] | None = None,
    gen_raw: dict[str, Any] | None = None,
    gen_dims: tuple[int, int] = (400, 300),
    perspective_notes: str | None = "Same corner viewpoint and horizon alignment preserved.",
    preserved_user_items: tuple[str, ...] = (),
    include_observations: bool = True,
    design_notes: str | None = None,
    items_to_preserve: tuple[str, ...] = (),
) -> GeometryScenarioCase:
    bundle = build_base_generation_bundle(settings=settings, design_notes=design_notes)
    base_dict = baseline_raw or _make_base_raw_analysis()
    orig_parsed = VisionRoomAnalysisOutput.model_validate(base_dict)

    patched_analysis = bundle.room_analysis.model_copy(update={"analysis": orig_parsed})
    patched_plan = bundle.prompt_package.design_plan.model_copy(
        update={"user_preservation_preferences": items_to_preserve}
    )
    patched_prompt = bundle.prompt_package.model_copy(update={"design_plan": patched_plan})
    patched_bundle = SyntheticGenerationBundle(
        user_id=bundle.user_id,
        project=bundle.project,
        room=bundle.room,
        room_bytes=bundle.room_bytes,
        room_sha256=bundle.room_sha256,
        room_analysis=patched_analysis,
        prompt_package=patched_prompt,
        spending_auth=bundle.spending_auth,
    )

    gen_w, gen_h = gen_dims
    gen_bytes = make_textured_room_bytes(gen_w, gen_h, fmt="JPEG", color_b=(180, 120, 95))
    gen_item, gen_sha = _make_gen_output_item(gen_bytes, w=gen_w, h=gen_h)

    if include_observations:
        gen_parsed = (
            VisionRoomAnalysisOutput.model_validate(gen_raw)
            if gen_raw is not None
            else None
        )
        observations: GeneratedImageObservations | None = GeneratedImageObservations(
            generated_output_identity=gen_sha,
            observation_method="synthetic_fixture",
            is_simulated=True,
            room_analysis=gen_parsed,
            image_width=gen_w,
            image_height=gen_h,
            preserved_user_items_observed=preserved_user_items,
            perspective_notes=perspective_notes,
            limitations=("Synthetic offline fixture; not live vision inference.",),
        )
    else:
        observations = None

    req = GeometryComparisonRequest(
        request_id=f"req-geom-{name[:24]}",
        idempotency_key=f"idem-geom-{name[:24]}",
        user_id=patched_bundle.user_id,
        project=patched_bundle.project,
        room=patched_bundle.room,
        has_verified_ai_consent=True,
        source_image_identity=patched_bundle.room_sha256,
        generated_output_identity=gen_sha,
        original_room_analysis=patched_bundle.room_analysis,
        generation_prompt_package=patched_bundle.prompt_package,
        generated_output_item=gen_item,
        generated_width=gen_w,
        generated_height=gen_h,
        generated_image_observations=observations,
    )
    return GeometryScenarioCase(
        name=name,
        description=description,
        expected_acceptance=expected_acceptance,
        bundle=patched_bundle,
        generated_bytes=gen_bytes,
        generated_sha256=gen_sha,
        generated_width=gen_w,
        generated_height=gen_h,
        observations=observations,
        request=req,
    )


def get_sixteen_synthetic_geometry_scenarios(
    settings: Settings,
) -> dict[str, GeometryScenarioCase]:
    """Builds all 16 deterministic Section 31 geometry comparison fixtures."""
    base_raw = _make_base_raw_analysis()

    # 1. Architecturally consistent cosmetic redesign
    s01 = _scenario(
        name="01_cosmetic_redesign_preserved",
        description="Synthetic Modern Indian styling keeping windows, doors, walls, ceiling, column, and perspective.",
        expected_acceptance="accepted",
        settings=settings,
        baseline_raw=base_raw,
        gen_raw=copy.deepcopy(base_raw),
    )

    # 2. Furniture replacement with preserved geometry
    gen_02 = copy.deepcopy(base_raw)
    gen_02["existing_furniture"] = [
        {
            "category": "sofa",
            "description": "Teak and warm beige bouclé 3-seater sofa.",
            "location": "center_frame",
            "apparent_color": "Warm Ivory",
            "apparent_material": "fabric",
            "visibility": "clearly_visible",
            "fixity": "movable",
            "uncertainty_note": None,
            "approximate_region": None,
        }
    ]
    s02 = _scenario(
        name="02_furniture_replacement_preserved",
        description="Movable sofa replaced cleanly while fixed structure stays intact.",
        expected_acceptance="accepted",
        settings=settings,
        baseline_raw=base_raw,
        gen_raw=gen_02,
    )

    # 3. Wall color and flooring finish changes
    gen_03 = copy.deepcopy(base_raw)
    gen_03["flooring"]["material_appearance"] = "wood_like"
    gen_03["flooring"]["apparent_color"] = "Warm Walnut"
    s03 = _scenario(
        name="03_wall_color_floor_finish_change",
        description="Permitted floor tile-to-wood finish update and warm ivory wall repaint.",
        expected_acceptance="accepted",
        settings=settings,
        baseline_raw=base_raw,
        gen_raw=gen_03,
    )

    # 4. Changed window location
    gen_04 = copy.deepcopy(base_raw)
    gen_04["openings"][0]["location"] = "right_of_frame"
    s04 = _scenario(
        name="04_changed_window_location",
        description="Left-wall window hallucinated onto opposite right_of_frame wall.",
        expected_acceptance="rejected",
        settings=settings,
        baseline_raw=base_raw,
        gen_raw=gen_04,
    )

    # 5. Added unsupported window
    gen_05 = copy.deepcopy(base_raw)
    gen_05["openings"].append(
        {
            "opening_type": "window",
            "location": "right_of_frame",
            "frame_characteristics": "Invented extra bay window.",
            "visibility": "clearly_visible",
            "wall_relationship": "Set into right wall.",
            "preservation_constraint": None,
            "count_is_uncertain": False,
            "uncertainty_note": None,
            "approximate_region": None,
        }
    )
    s05 = _scenario(
        name="05_added_unsupported_window",
        description="Generated output introduced an unsupported new window absent from original room.",
        expected_acceptance="rejected",
        settings=settings,
        baseline_raw=base_raw,
        gen_raw=gen_05,
    )

    # 6. Removed visible door (unobstructed wall)
    gen_06 = copy.deepcopy(base_raw)
    gen_06["openings"] = [gen_06["openings"][0]]  # keep window, remove rear door without occlusion
    s06 = _scenario(
        name="06_removed_visible_door",
        description="Rear visible door vanished with clear rear wall (no curtains or blocking furniture).",
        expected_acceptance="rejected",
        settings=settings,
        baseline_raw=base_raw,
        gen_raw=gen_06,
    )

    # 7. Changed wall arrangement
    gen_07 = copy.deepcopy(base_raw)
    gen_07["room_type"]["detected_room_type"] = "kitchen"
    gen_07["architectural_features"] = []  # rear wall and column removed
    s07 = _scenario(
        name="07_changed_wall_arrangement",
        description="Rear perimeter wall and structural column removed alongside layout shift.",
        expected_acceptance="rejected",
        settings=settings,
        baseline_raw=base_raw,
        gen_raw=gen_07,
    )

    # 8. Altered ceiling structure
    gen_08 = copy.deepcopy(base_raw)
    gen_08["ceiling"]["ceiling_type"] = "sloped_ceiling"
    s08 = _scenario(
        name="08_altered_ceiling_structure",
        description="Flat structural ceiling altered into a steeply sloped gable ceiling.",
        expected_acceptance="rejected",
        settings=settings,
        baseline_raw=base_raw,
        gen_raw=gen_08,
    )

    # 9. Changed camera perspective
    s09 = _scenario(
        name="09_changed_camera_perspective",
        description="Materially rotated viewpoint looking from opposite corner.",
        expected_acceptance="rejected",
        settings=settings,
        baseline_raw=base_raw,
        gen_raw=copy.deepcopy(base_raw),
        perspective_notes="Different camera viewpoint looking from the opposite corner of the room.",
    )

    # 10. Furniture occluding a window
    gen_10 = copy.deepcopy(base_raw)
    gen_10["openings"] = [gen_10["openings"][1]]  # left window occluded
    gen_10["existing_furniture"] = [
        {
            "category": "bookshelf",
            "description": "Tall solid oak bookshelf placed at left perimeter.",
            "location": "left_of_frame",
            "apparent_color": "Natural Wood",
            "apparent_material": "wood_like",
            "visibility": "clearly_visible",
            "fixity": "movable",
            "uncertainty_note": None,
            "approximate_region": None,
        }
    ]
    s10 = _scenario(
        name="10_furniture_occluding_window",
        description="Tall bookshelf placed at left_of_frame obscures window -> occluded review_required.",
        expected_acceptance="review_required",
        settings=settings,
        baseline_raw=base_raw,
        gen_raw=gen_10,
    )

    # 11. Curtains obscuring an opening
    gen_11 = copy.deepcopy(base_raw)
    gen_11["openings"] = [gen_11["openings"][1]]  # left window hidden behind closed curtains
    gen_11["existing_furniture"] = [
        {
            "category": "curtains",
            "description": "Floor-length closed linen drapery curtains on left perimeter.",
            "location": "left_of_frame",
            "apparent_color": "Warm Ivory",
            "apparent_material": "fabric",
            "visibility": "clearly_visible",
            "fixity": "movable",
            "uncertainty_note": None,
            "approximate_region": None,
        }
    ]
    s11 = _scenario(
        name="11_curtains_obscuring_opening",
        description="Closed curtains along left wall obscure window -> occluded (not removed).",
        expected_acceptance="review_required",
        settings=settings,
        baseline_raw=base_raw,
        gen_raw=gen_11,
    )

    # 12. Different image resolution (same 4:3 aspect ratio)
    s12 = _scenario(
        name="12_different_resolution_same_aspect",
        description="Generated 800x600 output doubles 400x300 dimensions cleanly preserving 4:3 aspect.",
        expected_acceptance="accepted",
        settings=settings,
        baseline_raw=base_raw,
        gen_raw=copy.deepcopy(base_raw),
        gen_dims=(800, 600),
    )

    # 13. Different aspect ratio (severe distortion/stretch)
    s13 = _scenario(
        name="13_different_aspect_ratio_stretch",
        description="720x240 stretched frame diverges >25% from 4:3 source -> rejected.",
        expected_acceptance="rejected",
        settings=settings,
        baseline_raw=base_raw,
        gen_raw=copy.deepcopy(base_raw),
        gen_dims=(720, 240),
    )

    # 14. Ambiguous architectural observations
    gen_14 = copy.deepcopy(base_raw)
    gen_14["openings"][0]["count_is_uncertain"] = True
    gen_14["openings"][0]["visibility"] = "heavily_occluded"
    gen_14["openings"][1]["location"] = "unknown"
    s14 = _scenario(
        name="14_ambiguous_observations",
        description="Uncertain opening counts/locations require human review instead of auto-accepting.",
        expected_acceptance="review_required",
        settings=settings,
        baseline_raw=base_raw,
        gen_raw=gen_14,
    )

    # 15. Incomplete generated-image analysis (observations unavailable)
    s15 = _scenario(
        name="15_incomplete_generated_analysis",
        description="Missing generated room observations yields not_evaluated rather than fake pass.",
        expected_acceptance="not_evaluated",
        settings=settings,
        baseline_raw=base_raw,
        include_observations=False,
    )

    # 16. User-requested furniture preservation (teak sofa pinned)
    gen_16 = copy.deepcopy(base_raw)
    gen_16["existing_furniture"] = [
        {
            "category": "sofa",
            "description": "Original teakwood sofa retained cleanly with new brass cushions.",
            "location": "center_frame",
            "apparent_color": "Sand & Teak",
            "apparent_material": "wood_like",
            "visibility": "clearly_visible",
            "fixity": "movable",
            "uncertainty_note": None,
            "approximate_region": None,
        }
    ]
    s16 = _scenario(
        name="16_user_requested_furniture_preservation",
        description="User-pinned existing sofa retained alongside architectural geometry preservation.",
        expected_acceptance="accepted",
        settings=settings,
        baseline_raw=base_raw,
        gen_raw=gen_16,
        preserved_user_items=("existing teak sofa",),
        items_to_preserve=("existing teak sofa",),
    )

    return {
        case.name: case
        for case in (
            s01,
            s02,
            s03,
            s04,
            s05,
            s06,
            s07,
            s08,
            s09,
            s10,
            s11,
            s12,
            s13,
            s14,
            s15,
            s16,
        )
    }
