"""Structural deviation classification separating structural faults from cosmetic redesign."""

from __future__ import annotations

from app.ai.geometry_preservation.feature_matching import FeatureMatchingOutput
from app.ai.geometry_preservation.schemas import (
    CameraPerspectiveAssessment,
    ObservationSourceType,
    StructuralBaseline,
    StructuralDeviation,
    TechnicalGeometryCompatibility,
)


def classify_structural_deviations(
    *,
    baseline: StructuralBaseline,
    matching: FeatureMatchingOutput,
    perspective: CameraPerspectiveAssessment,
    technical: TechnicalGeometryCompatibility,
    evidence_source: ObservationSourceType,
) -> tuple[StructuralDeviation, ...]:
    """Translates correspondences, layout signals, and technical metrics into StructuralDeviations."""
    deviations: list[StructuralDeviation] = []
    dev_idx = 0

    def _next_id(prefix: str) -> str:
        nonlocal dev_idx
        dev_idx += 1
        return f"dev_{prefix}_{dev_idx:02d}"

    # 1. Correspondences across openings, walls, ceiling/floor, fixed architecture
    for corr in matching.correspondences:
        if corr.status == "preserved" or corr.status == "not_evaluated":
            continue

        if corr.status == "added":
            deviations.append(
                StructuralDeviation(
                    deviation_id=_next_id("open_add"),
                    category=corr.category,
                    affected_feature=f"{corr.subtype} ({corr.generated_location})",
                    severity="critical",
                    original_observation="No corresponding architectural opening in baseline.",
                    generated_observation=f"Added {corr.subtype} observed at {corr.generated_location}.",
                    evidence_source=evidence_source,
                    explanation=corr.explanation,
                    recommended_action="Reject or regenerate with explicit 'no new openings' prompt constraint.",
                )
            )
        elif corr.status == "apparently_removed":
            severity = "critical" if corr.category == "openings" else "major"
            deviations.append(
                StructuralDeviation(
                    deviation_id=_next_id("removed"),
                    category=corr.category,
                    affected_feature=f"{corr.subtype} ({corr.baseline_location})",
                    severity=severity,
                    original_observation=f"Visible {corr.subtype} at {corr.baseline_location}.",
                    generated_observation="Feature not present in unobstructed generated output.",
                    evidence_source=evidence_source,
                    explanation=corr.explanation,
                    recommended_action="Reinforce fixed location constraints or treat output as structurally non-compliant.",
                )
            )
        elif corr.status == "changed":
            severity = "critical" if corr.category == "openings" else "major"
            deviations.append(
                StructuralDeviation(
                    deviation_id=_next_id("changed"),
                    category=corr.category,
                    affected_feature=f"{corr.subtype}",
                    severity=severity,
                    original_observation=f"{corr.subtype} baseline position/type: {corr.baseline_location}.",
                    generated_observation=f"Generated position/type shifted: {corr.generated_location}.",
                    evidence_source=evidence_source,
                    explanation=corr.explanation,
                    recommended_action="Reject output and constrain architectural geometry against relocation.",
                )
            )
        elif corr.status in ("occluded", "uncertain"):
            deviations.append(
                StructuralDeviation(
                    deviation_id=_next_id("uncertain"),
                    category=corr.category,
                    affected_feature=f"{corr.subtype} ({corr.baseline_location})",
                    severity="uncertain",
                    original_observation=f"Baseline {corr.subtype} at {corr.baseline_location}.",
                    generated_observation="Occluded or ambiguous visibility in generated design.",
                    evidence_source=evidence_source,
                    uncertainty=corr.confidence_note or "Obscured by furniture, drapery, or limited clarity.",
                    explanation=corr.explanation,
                    recommended_action="Route for visual review rather than treating occlusion as confirmed removal.",
                )
            )

    # 2. Apparent room layout mismatch
    if matching.material_layout_mismatch and matching.wall_layout_note:
        deviations.append(
            StructuralDeviation(
                deviation_id=_next_id("layout"),
                category="wall_boundaries",
                affected_feature="room_layout",
                severity="major",
                original_observation=f"Baseline room type '{baseline.room_type}'.",
                generated_observation="Generated observations suggest conflicting room layout/function.",
                evidence_source=evidence_source,
                explanation=matching.wall_layout_note,
                recommended_action="Verify whether walls/layout drifted or classification mislabeled stylistic furniture.",
            )
        )

    # 3. Camera perspective & technical framing signals
    if not technical.is_valid_image or not technical.aspect_ratio_compatible or not technical.orientation_consistent:
        deviations.append(
            StructuralDeviation(
                deviation_id=_next_id("tech_frame"),
                category="camera_perspective",
                affected_feature="frame_orientation_or_aspect",
                severity="major",
                original_observation=f"{technical.original_width}x{technical.original_height}",
                generated_observation=(
                    f"{technical.generated_width}x{technical.generated_height}"
                    if technical.generated_width and technical.generated_height
                    else "invalid"
                ),
                evidence_source="deterministic_technical_check",
                explanation=perspective.notes,
                recommended_action="Reject distorted/inverted outputs cleanly; inspect aspect ratio lock.",
            )
        )
    elif perspective.status == "material_change":
        deviations.append(
            StructuralDeviation(
                deviation_id=_next_id("persp"),
                category="camera_perspective",
                affected_feature="camera_viewpoint",
                severity="major",
                original_observation="Baseline room camera viewpoint.",
                generated_observation=perspective.notes,
                evidence_source=evidence_source,
                explanation=perspective.notes,
                recommended_action="Strengthen camera angle and perspective vanishing-line instructions.",
            )
        )
    elif perspective.status == "minor_composition_shift" or technical.suspected_cropping:
        deviations.append(
            StructuralDeviation(
                deviation_id=_next_id("crop"),
                category="camera_perspective",
                affected_feature="frame_crop_or_shift",
                severity="minor",
                original_observation=f"{technical.original_width}x{technical.original_height}",
                generated_observation=f"{technical.generated_width}x{technical.generated_height}",
                evidence_source="deterministic_technical_check",
                explanation=perspective.notes,
                recommended_action="Allow with minor warning or verify acceptable framing margin.",
            )
        )

    # 4. Separate User Preservation Preferences (furniture retention failures are NOT structural failures)
    for pref in matching.user_preservation_results:
        if pref.status == "replaced_or_missing":
            deviations.append(
                StructuralDeviation(
                    deviation_id=_next_id("user_pref"),
                    category="user_preservation",
                    affected_feature=pref.requested_item,
                    severity="minor",
                    original_observation=f"User requested preserving '{pref.requested_item}'.",
                    generated_observation="Requested item appears missing or replaced.",
                    evidence_source=evidence_source,
                    explanation=pref.explanation,
                    recommended_action="Route for review or explicitly reinforce item retention preferences separately.",
                )
            )
        elif pref.status in ("occluded", "uncertain"):
            deviations.append(
                StructuralDeviation(
                    deviation_id=_next_id("user_unc"),
                    category="user_preservation",
                    affected_feature=pref.requested_item,
                    severity="uncertain",
                    original_observation=f"User requested preserving '{pref.requested_item}'.",
                    generated_observation="Presence unclear due to occlusion or lighting.",
                    evidence_source=evidence_source,
                    uncertainty=pref.explanation,
                    explanation=pref.explanation,
                    recommended_action="Require visual confirmation for user-pinned furniture.",
                )
            )

    return tuple(deviations)
