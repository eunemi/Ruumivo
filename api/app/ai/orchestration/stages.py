"""AI workflow stages, milestone estimates, and sanitized user-safe error mapping."""

from __future__ import annotations

from app.schemas.generations import WorkflowStage

WORKFLOW_STAGES: tuple[WorkflowStage, ...] = (
    "awaiting_worker",
    "validating_source",
    "analyzing_room",
    "constructing_prompt",
    "generating_image",
    "validating_image",
    "evaluating_geometry",
    "persisting_design",
    "finalizing",
    "completed",
)

# Application-stage milestone estimates (NEVER fabricated vendor percentages; 100 only at terminal completed).
STAGE_ESTIMATED_PROGRESS: dict[WorkflowStage, int | None] = {
    "awaiting_worker": None,
    "validating_source": 5,
    "analyzing_room": 20,
    "constructing_prompt": 35,
    "generating_image": 55,
    "validating_image": 75,
    "evaluating_geometry": 85,
    "persisting_design": 92,
    "finalizing": 97,
    "completed": 100,
}

USER_SAFE_ERROR_MESSAGES: dict[str, str] = {
    "AI_DISABLED": "AI design generation is currently disabled.",
    "GENERATION_NOT_ALLOWED": "Generation is not permitted for this room or project state.",
    "ROOM_IMAGE_REQUIRED": "Upload a room photograph before requesting design generation.",
    "SOURCE_IMAGE_CHANGED": "The source room photograph changed before processing finished.",
    "CONSENT_REQUIRED": "Explicit AI photograph processing consent is required.",
    "ROOM_ANALYSIS_UNSUITABLE": "The uploaded room photograph is not suitable for reliable redesign.",
    "DESIGN_PREFERENCE_CONFLICT": "Selected design preferences conflict with room preservation rules.",
    "GENERATION_LIMIT_REACHED": "Concurrent generation limit reached; try again later.",
    "AI_BUDGET_EXCEEDED": "AI spending authorization is unavailable or exhausted.",
    "IDEMPOTENCY_CONFLICT": "Idempotency key was already used with different design parameters.",
    "AI_PROVIDER_UNAVAILABLE": "The AI design service is temporarily unavailable.",
    "AI_OUTCOME_UNKNOWN": "The AI provider outcome is uncertain and requires reconciliation before retrying.",
    "IMAGE_VALIDATION_FAILED": "Generated image failed technical quality verification.",
    "GEOMETRY_REJECTED": "Generated design altered protected architectural features and was rejected.",
    "DESIGN_PERSISTENCE_FAILED": "Unable to save generated design safely right now.",
    "GENERATION_CANCELLED": "Design generation was cancelled.",
    "worker_lease_expired": "Worker execution lease expired before completion.",
    "stale_worker_lease": "Worker execution ownership changed during processing.",
    "unexpected_worker_error": "An unexpected error occurred during design generation.",
}


def get_user_safe_error_message(error_code: str | None) -> str:
    """Returns a non-sensitive user-facing message for any normalized workflow error code."""
    if not error_code:
        return "Design generation could not be completed."
    return USER_SAFE_ERROR_MESSAGES.get(
        error_code,
        "Design generation could not be completed.",
    )
