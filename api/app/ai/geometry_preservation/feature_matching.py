"""Deterministic, non-duplicating one-to-one architectural feature correspondence engine."""

from __future__ import annotations

from dataclasses import dataclass

from app.ai.geometry_preservation.schemas import (
    FeatureComparisonStatus,
    FeatureCorrespondenceRecord,
    GeneratedImageObservations,
    NormalizedArchitecturalFeature,
    StructuralBaseline,
    UserPreservationEvaluationItem,
    UserPreservationStatus,
)
from app.ai.room_understanding.schemas import VisionRoomAnalysisOutput

_OPPOSITE_LOCATION_PAIRS: frozenset[tuple[str, str]] = frozenset(
    {
        ("left_of_frame", "right_of_frame"),
        ("right_of_frame", "left_of_frame"),
        ("foreground", "background"),
        ("background", "foreground"),
    }
)

_COMPATIBLE_OPENINGS: dict[str, set[str]] = {
    "window": {"window"},
    "door": {"door", "sliding_glass_door"},
    "sliding_glass_door": {"sliding_glass_door", "door", "balcony_opening", "window"},
    "balcony_opening": {"balcony_opening", "sliding_glass_door"},
    "archway": {"archway", "door", "pass_through"},
    "pass_through": {"pass_through", "archway"},
}

_OCCLUDING_ITEM_CATEGORIES: frozenset[str] = frozenset(
    {"curtains", "bookshelf", "wardrobe", "cabinet", "sofa", "indoor_plants"}
)

_FIXED_ARCHITECTURAL_SUBTYPES: frozenset[str] = frozenset(
    {"column", "beam", "staircase", "alcove", "built_in_shelf", "fixed_cabinetry"}
)

_FLOOR_COSMETIC_FINISHES: frozenset[str] = frozenset(
    {"tile", "wood_like", "stone_like", "concrete_like", "carpet", "laminate_like", "other"}
)


@dataclass(frozen=True)
class FeatureMatchingOutput:
    """Typed output separating feature correspondences from user preference checks."""

    correspondences: tuple[FeatureCorrespondenceRecord, ...]
    preserved_features: tuple[str, ...]
    uncertain_features: tuple[str, ...]
    user_preservation_results: tuple[UserPreservationEvaluationItem, ...]
    material_layout_mismatch: bool = False
    wall_layout_note: str | None = None


def _location_score(loc_a: str, loc_b: str) -> tuple[float, bool]:
    if loc_a == loc_b and loc_a != "unknown":
        return 1.0, False
    if loc_a == "unknown" or loc_b == "unknown":
        return 0.4, False
    if (loc_a, loc_b) in _OPPOSITE_LOCATION_PAIRS:
        return 0.0, True
    if "near_window" in (loc_a, loc_b) or "adjacent_to_wall" in (loc_a, loc_b):
        return 0.5, False
    return 0.35, False


def _has_occlusion_clue(
    feature: NormalizedArchitecturalFeature,
    gen_analysis: VisionRoomAnalysisOutput,
) -> tuple[bool, str | None]:
    if feature.occluded or feature.visibility in ("partially_occluded", "heavily_occluded"):
        return True, "Baseline opening had limited visibility or partial occlusion."
    if "heavy_occlusion" in gen_analysis.image_quality.issues:
        return True, "Generated image contains heavy occlusion limiting visibility."

    for item in gen_analysis.existing_furniture + gen_analysis.decorative_elements:
        is_curtain = item.category == "curtains" or (
            "curtain" in item.description.lower() or "drape" in item.description.lower()
        )
        if item.category not in _OCCLUDING_ITEM_CATEGORIES and not is_curtain:
            continue
        same_wall = item.location != "unknown" and item.location == feature.location
        spanning = item.location == "spanning_frame"
        window_curtain = (
            is_curtain and feature.subtype == "window" and item.location == "near_window"
        )
        if same_wall or spanning or window_curtain:
            return (
                True,
                f"{item.category.replace('_', ' ')} ({item.location}) may obscure this opening.",
            )

    notes = " ".join(
        (*gen_analysis.uncertainties, *gen_analysis.analysis_limitations)
    ).lower()
    if ("occlud" in notes or "obscur" in notes) and (
        feature.subtype.replace("_", " ") in notes or "opening" in notes
    ):
        return True, "Generated analysis notes occlusion or obscured architectural details."
    return False, None


def _match_openings(
    baseline_openings: list[NormalizedArchitecturalFeature],
    gen_analysis: VisionRoomAnalysisOutput,
) -> tuple[list[FeatureCorrespondenceRecord], list[str], list[str]]:
    records: list[FeatureCorrespondenceRecord] = []
    preserved: list[str] = []
    uncertain: list[str] = []

    gen_openings = list(enumerate(gen_analysis.openings))
    used_gen_indices: set[int] = set()

    for base in baseline_openings:
        best_idx: int | None = None
        best_score = -1.0
        best_opposite = False

        for g_idx, g_open in gen_openings:
            if g_idx in used_gen_indices:
                continue
            compatible = g_open.opening_type in _COMPATIBLE_OPENINGS.get(
                base.subtype, {base.subtype}
            )
            if not compatible:
                continue
            loc_pts, is_opposite = _location_score(base.location, g_open.location)
            exact_bonus = 0.5 if g_open.opening_type == base.subtype else 0.1
            total = exact_bonus + loc_pts
            if total > best_score:
                best_score = total
                best_idx = g_idx
                best_opposite = is_opposite

        if best_idx is not None:
            used_gen_indices.add(best_idx)
            matched = gen_analysis.openings[best_idx]
            if best_opposite:
                records.append(
                    FeatureCorrespondenceRecord(
                        correspondence_id=f"corr_{base.feature_id}",
                        category="openings",
                        subtype=base.subtype,
                        baseline_feature_id=base.feature_id,
                        generated_feature_index=best_idx,
                        baseline_location=base.location,
                        generated_location=matched.location,
                        status="changed",
                        match_kind="semantic_approximate",
                        explanation=(
                            f"{base.subtype.replace('_', ' ')} appears relocated from "
                            f"{base.location} to opposite region {matched.location}."
                        ),
                    )
                )
            elif (
                base.location == "unknown"
                or matched.location == "unknown"
                or matched.count_is_uncertain
                or matched.visibility == "heavily_occluded"
            ):
                label = f"{base.subtype} at {base.location} matched with occlusion/location uncertainty."
                uncertain.append(label)
                records.append(
                    FeatureCorrespondenceRecord(
                        correspondence_id=f"corr_{base.feature_id}",
                        category="openings",
                        subtype=base.subtype,
                        baseline_feature_id=base.feature_id,
                        generated_feature_index=best_idx,
                        baseline_location=base.location,
                        generated_location=matched.location,
                        status="uncertain",
                        match_kind="semantic_approximate",
                        confidence_note=matched.uncertainty_note or base.uncertainty_note,
                        explanation="Matched opening has partial occlusion or ambiguous count.",
                    )
                )
            else:
                preserved.append(f"{base.subtype} ({base.location})")
                records.append(
                    FeatureCorrespondenceRecord(
                        correspondence_id=f"corr_{base.feature_id}",
                        category="openings",
                        subtype=base.subtype,
                        baseline_feature_id=base.feature_id,
                        generated_feature_index=best_idx,
                        baseline_location=base.location,
                        generated_location=matched.location,
                        status="preserved",
                        match_kind=(
                            "exact_category_and_location"
                            if matched.location == base.location
                            else "semantic_approximate"
                        ),
                        explanation=(
                            f"Original {base.subtype.replace('_', ' ')} preserved cleanly near {matched.location}."
                        ),
                    )
                )
        else:
            occluded, occ_reason = _has_occlusion_clue(base, gen_analysis)
            status: FeatureComparisonStatus = "occluded" if occluded else "apparently_removed"
            if occluded:
                uncertain.append(f"{base.subtype} ({base.location}): {occ_reason}")
            records.append(
                FeatureCorrespondenceRecord(
                    correspondence_id=f"corr_{base.feature_id}",
                    category="openings",
                    subtype=base.subtype,
                    baseline_feature_id=base.feature_id,
                    generated_feature_index=None,
                    baseline_location=base.location,
                    generated_location="unknown",
                    status=status,
                    match_kind="unmatched_missing",
                    confidence_note=occ_reason,
                    explanation=(
                        occ_reason
                        if occluded
                        else f"Original visible {base.subtype.replace('_', ' ')} at {base.location} is missing in generated room."
                    ),
                )
            )

    # Check unmatched extra openings in generated room
    for g_idx, g_open in gen_openings:
        if g_idx in used_gen_indices:
            continue
        records.append(
            FeatureCorrespondenceRecord(
                correspondence_id=f"corr_added_open_{g_idx:02d}",
                category="openings",
                subtype=g_open.opening_type,
                baseline_feature_id=None,
                generated_feature_index=g_idx,
                baseline_location="unknown",
                generated_location=g_open.location,
                status="added",
                match_kind="unsupported_addition",
                explanation=(
                    f"Generated design introduced an unsupported {g_open.opening_type.replace('_', ' ')} "
                    f"at {g_open.location} absent from the original room."
                ),
            )
        )

    return records, preserved, uncertain


def _match_walls_and_fixed(
    baseline: StructuralBaseline,
    gen_analysis: VisionRoomAnalysisOutput,
) -> tuple[list[FeatureCorrespondenceRecord], list[str], list[str], bool, str | None]:
    records: list[FeatureCorrespondenceRecord] = []
    preserved: list[str] = []
    uncertain: list[str] = []

    gen_arch = list(enumerate(gen_analysis.architectural_features))
    used_arch: set[int] = set()

    # Check apparent room layout flip conservatively
    orig_rt = baseline.room_type
    gen_rt = gen_analysis.room_type.detected_room_type
    layout_note = None
    material_layout_mismatch = False
    if gen_rt != "unknown" and gen_rt != orig_rt and not (
        gen_analysis.room_type.is_multi_purpose and gen_analysis.room_type.secondary_room_type == orig_rt
    ):
        material_layout_mismatch = True
        layout_note = (
            f"Generated room was classified as '{gen_rt}' rather than '{orig_rt}', indicating "
            "a potential architectural or room-type transformation."
        )

    wall_and_fixed_baseline = [
        feat
        for feat in baseline.features
        if feat.category in ("wall_boundaries", "fixed_architecture")
    ]

    for base in wall_and_fixed_baseline:
        if base.subtype.startswith("fixed_item:"):
            # Match against fixed items or fixed cabinetry in generated room
            item_cat = base.subtype.split(":", 1)[1]
            found_fixed = False
            matched_idx: int | None = None
            for idx, item in enumerate(gen_analysis.existing_furniture):
                if item.category == item_cat and (item.fixity == "fixed" or baseline.room_type in ("kitchen", "bathroom")):
                    _, opp = _location_score(base.location, item.location)
                    if not opp:
                        found_fixed = True
                        matched_idx = idx
                        break
            if not found_fixed and item_cat == "cabinet":
                for idx, ga in gen_arch:
                    if ga.feature_type in ("fixed_cabinetry", "built_in_shelf"):
                        found_fixed = True
                        matched_idx = idx
                        used_arch.add(idx)
                        break

            if found_fixed:
                preserved.append(f"fixed {item_cat} ({base.location})")
                records.append(
                    FeatureCorrespondenceRecord(
                        correspondence_id=f"corr_{base.feature_id}",
                        category="fixed_architecture",
                        subtype=base.subtype,
                        baseline_feature_id=base.feature_id,
                        generated_feature_index=matched_idx,
                        baseline_location=base.location,
                        generated_location=base.location,
                        status="preserved",
                        match_kind="semantic_approximate",
                        explanation=f"Fixed {item_cat} retained within expected position ({base.location}).",
                    )
                )
            else:
                uncertain_flag = base.occluded or "heavy_occlusion" in gen_analysis.image_quality.issues
                status: FeatureComparisonStatus = "uncertain" if uncertain_flag else "apparently_removed"
                if uncertain_flag:
                    uncertain.append(f"Fixed {item_cat} ({base.location}) visibility unclear.")
                records.append(
                    FeatureCorrespondenceRecord(
                        correspondence_id=f"corr_{base.feature_id}",
                        category="fixed_architecture",
                        subtype=base.subtype,
                        baseline_feature_id=base.feature_id,
                        generated_feature_index=None,
                        baseline_location=base.location,
                        generated_location="unknown",
                        status=status,
                        match_kind="unmatched_missing",
                        explanation=(
                            f"Fixed element '{item_cat}' at {base.location} could not be confirmed"
                            + (" due to occlusion." if uncertain_flag else " and appears moved or removed.")
                        ),
                    )
                )
            continue

        # Regular architectural feature (wall, column, beam, alcove, staircase, etc.)
        best_idx = None
        best_score = -1.0
        for idx, ga in gen_arch:
            if idx in used_arch:
                continue
            if ga.feature_type != base.subtype:
                continue
            loc_pts, opp = _location_score(base.location, ga.location)
            if not opp and loc_pts >= best_score:
                best_score = loc_pts
                best_idx = idx

        if best_idx is not None:
            used_arch.add(best_idx)
            matched_arch = gen_arch[best_idx][1]
            preserved.append(f"{base.subtype} ({matched_arch.location})")
            records.append(
                FeatureCorrespondenceRecord(
                    correspondence_id=f"corr_{base.feature_id}",
                    category=base.category,
                    subtype=base.subtype,
                    baseline_feature_id=base.feature_id,
                    generated_feature_index=best_idx,
                    baseline_location=base.location,
                    generated_location=matched_arch.location,
                    status="preserved",
                    match_kind="exact_category_and_location"
                    if matched_arch.location == base.location
                    else "semantic_approximate",
                    explanation=(
                        f"{base.subtype.replace('_', ' ')} boundary preserved at {matched_arch.location} "
                        "(surface paint/finish updates allowed)."
                    ),
                )
            )
        else:
            is_missing_fixed = base.subtype in _FIXED_ARCHITECTURAL_SUBTYPES or base.subtype == "wall"
            occluded = base.occluded or "heavy_occlusion" in gen_analysis.image_quality.issues
            if occluded:
                uncertain.append(f"{base.subtype} ({base.location}) occluded in comparison.")
                records.append(
                    FeatureCorrespondenceRecord(
                        correspondence_id=f"corr_{base.feature_id}",
                        category=base.category,
                        subtype=base.subtype,
                        baseline_feature_id=base.feature_id,
                        generated_feature_index=None,
                        baseline_location=base.location,
                        generated_location="unknown",
                        status="occluded",
                        match_kind="unmatched_missing",
                        explanation=f"{base.subtype} at {base.location} is obscured by occlusion or furniture.",
                    )
                )
            elif is_missing_fixed:
                records.append(
                    FeatureCorrespondenceRecord(
                        correspondence_id=f"corr_{base.feature_id}",
                        category=base.category,
                        subtype=base.subtype,
                        baseline_feature_id=base.feature_id,
                        generated_feature_index=None,
                        baseline_location=base.location,
                        generated_location="unknown",
                        status="apparently_removed",
                        match_kind="unmatched_missing",
                        explanation=(
                            f"Visible {base.subtype.replace('_', ' ')} at {base.location} is not present in generated output."
                        ),
                    )
                )
            else:
                uncertain.append(f"{base.subtype} ({base.location}) comparison inconclusive.")
                records.append(
                    FeatureCorrespondenceRecord(
                        correspondence_id=f"corr_{base.feature_id}",
                        category=base.category,
                        subtype=base.subtype,
                        baseline_feature_id=base.feature_id,
                        generated_feature_index=None,
                        baseline_location=base.location,
                        generated_location="unknown",
                        status="uncertain",
                        match_kind="unmatched_missing",
                        explanation=f"Could not verify structural match for {base.subtype}.",
                    )
                )

    return records, preserved, uncertain, material_layout_mismatch, layout_note


def _match_ceiling_and_floor(
    baseline: StructuralBaseline,
    gen_analysis: VisionRoomAnalysisOutput,
) -> tuple[list[FeatureCorrespondenceRecord], list[str], list[str]]:
    records: list[FeatureCorrespondenceRecord] = []
    preserved: list[str] = []
    uncertain: list[str] = []

    base_ceil = next((f for f in baseline.features if f.feature_id == "ceil_01"), None)
    if base_ceil is not None:
        base_type = base_ceil.subtype.split(":", 1)[1]
        gen_type = gen_analysis.ceiling.ceiling_type
        if base_type == "unknown" or gen_type == "unknown":
            uncertain.append("Ceiling structure visibility was limited or unknown.")
            records.append(
                FeatureCorrespondenceRecord(
                    correspondence_id="corr_ceil_01",
                    category="ceiling_and_floor",
                    subtype="ceiling",
                    baseline_feature_id="ceil_01",
                    baseline_location="upper_region",
                    generated_location="upper_region",
                    status="uncertain",
                    match_kind="semantic_approximate",
                    explanation="Ceiling structure cannot be verified because classification is unknown.",
                )
            )
        elif base_type == gen_type or (
            base_type in ("flat_ceiling", "recessed_lighting")
            and gen_type in ("flat_ceiling", "recessed_lighting", "false_ceiling")
        ):
            preserved.append(f"ceiling structure ({gen_type})")
            records.append(
                FeatureCorrespondenceRecord(
                    correspondence_id="corr_ceil_01",
                    category="ceiling_and_floor",
                    subtype="ceiling",
                    baseline_feature_id="ceil_01",
                    baseline_location="upper_region",
                    generated_location="upper_region",
                    status="preserved",
                    match_kind="exact_category_and_location",
                    explanation="Ceiling geometry matches baseline; lighting/paint styling permitted.",
                )
            )
        else:
            records.append(
                FeatureCorrespondenceRecord(
                    correspondence_id="corr_ceil_01",
                    category="ceiling_and_floor",
                    subtype="ceiling",
                    baseline_feature_id="ceil_01",
                    baseline_location="upper_region",
                    generated_location="upper_region",
                    status="changed",
                    match_kind="semantic_approximate",
                    explanation=(
                        f"Apparent ceiling structure changed from '{base_type}' to '{gen_type}'."
                    ),
                )
            )

    base_floor = next((f for f in baseline.features if f.feature_id == "floor_01"), None)
    if base_floor is not None:
        base_mat = base_floor.subtype.split(":", 1)[1]
        gen_mat = gen_analysis.flooring.material_appearance
        if gen_mat == "unknown" and base_mat == "unknown":
            uncertain.append("Flooring boundary visibility was limited.")
            records.append(
                FeatureCorrespondenceRecord(
                    correspondence_id="corr_floor_01",
                    category="ceiling_and_floor",
                    subtype="floor",
                    baseline_feature_id="floor_01",
                    baseline_location="lower_region",
                    generated_location="lower_region",
                    status="uncertain",
                    match_kind="semantic_approximate",
                    explanation="Floor boundary could not be confirmed clearly.",
                )
            )
        elif gen_mat in _FLOOR_COSMETIC_FINISHES or gen_mat == base_mat:
            preserved.append(f"floor plane ({gen_mat})")
            records.append(
                FeatureCorrespondenceRecord(
                    correspondence_id="corr_floor_01",
                    category="ceiling_and_floor",
                    subtype="floor",
                    baseline_feature_id="floor_01",
                    baseline_location="lower_region",
                    generated_location="lower_region",
                    status="preserved",
                    match_kind="semantic_approximate",
                    explanation=(
                        f"Floor plane preserved cleanly; material finish update ({base_mat} -> {gen_mat}) is cosmetic."
                    ),
                )
            )

    return records, preserved, uncertain


def _evaluate_user_preservation(
    baseline: StructuralBaseline,
    generated_obs: GeneratedImageObservations,
) -> tuple[UserPreservationEvaluationItem, ...]:
    if not baseline.user_preservation_preferences:
        return ()

    gen_analysis = generated_obs.room_analysis
    explicit_kept = [item.lower() for item in generated_obs.preserved_user_items_observed]
    results: list[UserPreservationEvaluationItem] = []

    for req_item in baseline.user_preservation_preferences:
        needle = req_item.lower()
        tokens = [t for t in needle.replace("_", " ").split() if len(t) > 2]
        if any(needle in k or k in needle for k in explicit_kept):
            results.append(
                UserPreservationEvaluationItem(
                    requested_item=req_item,
                    status="preserved",
                    matched_observation="Confirmed in generated item preservation annotations.",
                    explanation=f"Requested preserved item '{req_item}' appears present (cosmetic lighting variance allowed).",
                )
            )
            continue

        if gen_analysis is None:
            results.append(
                UserPreservationEvaluationItem(
                    requested_item=req_item,
                    status="not_evaluated",
                    explanation="No generated room observations available to check item retention.",
                )
            )
            continue

        all_items = list(gen_analysis.existing_furniture) + list(gen_analysis.decorative_elements)
        matched_item = None
        for candidate in all_items:
            desc = f"{candidate.category.replace('_', ' ')} {candidate.description}".lower()
            if needle in desc or (tokens and any(tok in desc for tok in tokens)):
                matched_item = candidate
                break

        if matched_item is not None:
            status: UserPreservationStatus = (
                "uncertain"
                if matched_item.visibility in ("partially_occluded", "heavily_occluded")
                else "preserved"
            )
            results.append(
                UserPreservationEvaluationItem(
                    requested_item=req_item,
                    status=status,
                    matched_observation=matched_item.description,
                    explanation=(
                        f"Visually similar category '{matched_item.category}' found at {matched_item.location}; "
                        "exact SKU/product identity cannot be established from appearance alone."
                    ),
                )
            )
        elif "heavy_occlusion" in gen_analysis.image_quality.issues:
            results.append(
                UserPreservationEvaluationItem(
                    requested_item=req_item,
                    status="occluded",
                    explanation=f"'{req_item}' could not be verified due to visual occlusion.",
                )
            )
        else:
            results.append(
                UserPreservationEvaluationItem(
                    requested_item=req_item,
                    status="replaced_or_missing",
                    explanation=(
                        f"Requested preserved item '{req_item}' was not detected in generated image observations."
                    ),
                )
            )

    return tuple(results)


def match_structural_features(
    *,
    baseline: StructuralBaseline,
    generated_observations: GeneratedImageObservations | None,
) -> FeatureMatchingOutput:
    """Runs deterministic structural correspondence and separate user preference evaluation."""
    if generated_observations is None or generated_observations.room_analysis is None:
        user_items = tuple(
            UserPreservationEvaluationItem(
                requested_item=item,
                status="not_evaluated",
                explanation="Generated image observations are unavailable for preference check.",
            )
            for item in baseline.user_preservation_preferences
        )
        return FeatureMatchingOutput(
            correspondences=(),
            preserved_features=(),
            uncertain_features=(),
            user_preservation_results=user_items,
        )

    gen_analysis = generated_observations.room_analysis
    baseline_openings = [f for f in baseline.features if f.category == "openings"]

    open_rec, open_pres, open_unc = _match_openings(baseline_openings, gen_analysis)
    wf_rec, wf_pres, wf_unc, layout_mismatch, layout_note = _match_walls_and_fixed(
        baseline, gen_analysis
    )
    cf_rec, cf_pres, cf_unc = _match_ceiling_and_floor(baseline, gen_analysis)
    user_pref_res = _evaluate_user_preservation(baseline, generated_observations)

    return FeatureMatchingOutput(
        correspondences=tuple([*open_rec, *wf_rec, *cf_rec]),
        preserved_features=tuple(dict.fromkeys([*open_pres, *wf_pres, *cf_pres])),
        uncertain_features=tuple(dict.fromkeys([*open_unc, *wf_unc])),
        user_preservation_results=user_pref_res,
        material_layout_mismatch=layout_mismatch,
        wall_layout_note=layout_note,
    )
