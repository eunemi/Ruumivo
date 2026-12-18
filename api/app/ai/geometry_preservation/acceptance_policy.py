"""Configurable acceptance policy, transparent weighting, and uncertainty gates."""

from __future__ import annotations

from dataclasses import dataclass

from app.ai.geometry_preservation.feature_matching import FeatureMatchingOutput
from app.ai.geometry_preservation.schemas import (
    CameraPerspectiveAssessment,
    EvaluationCategory,
    GEOMETRY_EVALUATION_POLICY_VERSION,
    GeometryAcceptanceOutcome,
    GeometryEvaluationScore,
    StructuralDeviation,
    TechnicalGeometryCompatibility,
)

ALL_EVALUATION_CATEGORIES: tuple[EvaluationCategory, ...] = (
    "openings",
    "wall_boundaries",
    "camera_perspective",
    "ceiling_and_floor",
    "fixed_architecture",
)

# Illustrative baseline weights per PART 12.6 design specification (require stakeholder calibration).
DEFAULT_CATEGORY_WEIGHTS: dict[EvaluationCategory, float] = {
    "openings": 0.25,
    "wall_boundaries": 0.25,
    "camera_perspective": 0.20,
    "ceiling_and_floor": 0.15,
    "fixed_architecture": 0.15,
}


@dataclass(frozen=True)
class GeometryAcceptancePolicy:
    """Conservative, evidence-driven policy separating unknown from accepted results."""

    policy_version: str = GEOMETRY_EVALUATION_POLICY_VERSION
    min_required_evidence_coverage: float = 0.60
    min_acceptance_score: float = 0.80
    enable_optional_score: bool = True
    require_manual_review_on_occlusion: bool = True
    require_manual_review_on_preference_mismatch: bool = False


@dataclass(frozen=True)
class AcceptanceDecisionOutput:
    """Evaluated coverage, optional score, and final conservative acceptance decision."""

    evaluated_categories: tuple[EvaluationCategory, ...]
    unevaluated_categories: tuple[EvaluationCategory, ...]
    evidence_coverage: float
    optional_score: GeometryEvaluationScore | None
    acceptance_status: GeometryAcceptanceOutcome


def _score_category(
    *,
    category: EvaluationCategory,
    correspondences,
    deviations: tuple[StructuralDeviation, ...],
    perspective: CameraPerspectiveAssessment,
    has_semantic_observations: bool,
) -> float | None:
    """Scores one category in [0.0..1.0], or returns None when evidence is missing/unknown."""
    cat_devs = [d for d in deviations if d.category == category]
    if any(d.severity == "critical" for d in cat_devs):
        return 0.0
    if any(d.severity == "major" for d in cat_devs):
        return 0.25

    if category == "camera_perspective":
        if perspective.status == "not_evaluated":
            return None
        if perspective.status == "uncertain":
            return None
        if perspective.status == "minor_composition_shift":
            return 0.75
        return 1.0

    if not has_semantic_observations:
        return None

    cat_corr = [c for c in correspondences if c.category == category]
    if not cat_corr:
        # Ceiling/floor always emitted if semantic analysis ran; empty wall/opening means baseline had none.
        return None

    unknown_statuses = [c for c in cat_corr if c.status in ("occluded", "uncertain", "not_evaluated")]
    preserved_statuses = [c for c in cat_corr if c.status == "preserved"]
    if len(unknown_statuses) == len(cat_corr):
        return None

    penalty = 0.15 * len([d for d in cat_devs if d.severity == "minor"]) + 0.10 * len(unknown_statuses)
    raw = (len(preserved_statuses) / float(len(cat_corr))) - penalty
    return max(0.0, min(1.0, round(raw, 4)))


def evaluate_geometry_acceptance(
    *,
    policy: GeometryAcceptancePolicy,
    matching: FeatureMatchingOutput,
    deviations: tuple[StructuralDeviation, ...],
    perspective: CameraPerspectiveAssessment,
    technical: TechnicalGeometryCompatibility,
    has_semantic_observations: bool,
) -> AcceptanceDecisionOutput:
    """Computes category coverage, non-inflated score, and conservative acceptance decision."""
    cat_scores: dict[EvaluationCategory, float | None] = {}
    evaluated: list[EvaluationCategory] = []
    unevaluated: list[EvaluationCategory] = []

    for cat in ALL_EVALUATION_CATEGORIES:
        val = _score_category(
            category=cat,
            correspondences=matching.correspondences,
            deviations=deviations,
            perspective=perspective,
            has_semantic_observations=has_semantic_observations,
        )
        cat_scores[cat] = val
        if val is not None:
            evaluated.append(cat)
        else:
            unevaluated.append(cat)

    evaluated_weight = round(
        sum(DEFAULT_CATEGORY_WEIGHTS[cat] for cat in evaluated), 4
    )

    has_critical_or_major = any(d.severity in ("critical", "major") for d in deviations)
    weighted_score: float | None = None
    if evaluated_weight > 0.0:
        weighted_sum = sum(
            DEFAULT_CATEGORY_WEIGHTS[cat] * (cat_scores[cat] or 0.0)
            for cat in evaluated
        )
        # Never inflate unknown categories to 1.0; normalize strictly over evaluated weight
        # AND separately gate acceptance via evaluated_weight >= min_required_evidence_coverage.
        weighted_score = round(weighted_sum / evaluated_weight, 4)

    optional_score = (
        GeometryEvaluationScore(
            weights_version=policy.policy_version,
            weighted_score=weighted_score,
            evaluated_weight_total=evaluated_weight,
            category_scores=cat_scores,
            evaluated_categories=tuple(evaluated),
            unevaluated_categories=tuple(unevaluated),
            critical_override_applied=has_critical_or_major,
            methodology_note=(
                "Proposed weighted visual score computed strictly over evaluated categories; "
                "unknown/occluded features never count as passes, and weights require PoC calibration."
            ),
        )
        if policy.enable_optional_score
        else None
    )

    # Acceptance Decision Engine (strict fail-safe ordering)
    if not technical.is_valid_image or not technical.aspect_ratio_compatible or not technical.orientation_consistent:
        decision: GeometryAcceptanceOutcome = "rejected"
    elif has_critical_or_major:
        decision = "rejected"
    elif not has_semantic_observations and evaluated_weight == 0.0:
        decision = "not_evaluated"
    elif not has_semantic_observations:
        # Technical dimension checks ran without semantic room analysis -> cannot accept, remains not_evaluated/review.
        decision = "not_evaluated"
    elif evaluated_weight < policy.min_required_evidence_coverage:
        decision = "review_required"
    elif policy.require_manual_review_on_occlusion and any(
        d.severity == "uncertain" for d in deviations
    ):
        decision = "review_required"
    elif policy.require_manual_review_on_preference_mismatch and any(
        p.status in ("replaced_or_missing", "occluded", "uncertain")
        for p in matching.user_preservation_results
    ):
        decision = "review_required"
    elif weighted_score is not None and weighted_score >= policy.min_acceptance_score:
        decision = "accepted"
    else:
        decision = "review_required"

    return AcceptanceDecisionOutput(
        evaluated_categories=tuple(evaluated),
        unevaluated_categories=tuple(unevaluated),
        evidence_coverage=evaluated_weight,
        optional_score=optional_score,
        acceptance_status=decision,
    )
