"""Deterministic prompt refinement suggestions mapped safely from structural deviations."""

from __future__ import annotations

from app.ai.geometry_preservation.schemas import (
    EvaluationCategory,
    GeometryAcceptanceOutcome,
    PromptRefinementSuggestion,
    StructuralDeviation,
)


def build_geometry_refinement_suggestion(
    *,
    acceptance_status: GeometryAcceptanceOutcome,
    deviations: tuple[StructuralDeviation, ...],
) -> PromptRefinementSuggestion:
    """Produces non-automatic prompt refinement guidance without weakening preservation rules."""
    if acceptance_status in ("accepted", "not_evaluated") and not any(
        d.severity in ("critical", "major") for d in deviations
    ):
        return PromptRefinementSuggestion(
            should_refine=False,
            notes=("No structural refinement required under current evaluation.",),
        )

    focus: list[EvaluationCategory] = []
    strengthened: list[str] = []
    openings: list[str] = []
    camera: list[str] = []
    scope: list[str] = []

    for dev in deviations:
        if dev.category != "user_preservation" and dev.category not in focus:
            focus.append(dev.category)

        if dev.category == "openings" and dev.severity in ("critical", "major", "uncertain"):
            openings.append(
                f"Pin exact {dev.affected_feature} presence/location without covering or adding openings."
            )
            strengthened.append("Prohibit adding unverified windows/doors or bricking over existing openings.")
        elif dev.category == "wall_boundaries":
            strengthened.append("Restrict changes to surface finishes and movable furniture; keep wall corners fixed.")
            scope.append("Reduce redesign intensity toward 'light_refresh' if room layout drifted.")
        elif dev.category == "camera_perspective":
            camera.append("Lock camera viewpoint, focal framing, orientation, and vanishing-line horizon.")
        elif dev.category == "ceiling_and_floor":
            strengthened.append("Preserve ceiling plane geometry and structural beams; modify finishes only.")
        elif dev.category == "fixed_architecture":
            strengthened.append(
                f"Retain fixed element '{dev.affected_feature}' in its baseline location without relocation."
            )
        elif dev.category == "user_preservation":
            scope.append(
                f"Explicitly elevate preservation emphasis for user-pinned item '{dev.affected_feature}'."
            )

    return PromptRefinementSuggestion(
        should_refine=True,
        priority_focus=tuple(focus),
        suggested_strengthened_constraints=tuple(dict.fromkeys(strengthened)),
        suggested_opening_constraints=tuple(dict.fromkeys(openings)),
        suggested_camera_directives=tuple(dict.fromkeys(camera)),
        suggested_scope_reductions=tuple(dict.fromkeys(scope)),
        notes=(
            "Suggested refinements strengthen existing PromptEngine rules; any regeneration requires a "
            "separately authorized operation with fresh idempotency and spend controls.",
        ),
    )
