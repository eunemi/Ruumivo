"""Background worker task for AI furniture recognition (PART 13.12).

Disabled in production (`allow_in_production = False`) and NEVER auto-retried
(`auto_retry_allowed = False`) so billable provider calls cannot double-charge.
"""

from __future__ import annotations

from typing import Any
from uuid import UUID

from app.jobs.lifecycle import PermanentTaskError
from app.jobs.tasks.diagnostic import JobExecutionContext


def validate_recognize_furniture_payload(payload: dict[str, Any]) -> dict[str, Any]:
    allowed = {"design_id", "user_id", "recognition_run_id", "source_image_identity"}
    extra = set(payload.keys()) - allowed
    if extra:
        raise ValueError(f"Unsupported furniture recognition payload keys: {sorted(extra)}")
    out: dict[str, Any] = {}
    for key in ("design_id", "user_id", "recognition_run_id"):
        raw = payload.get(key)
        if not isinstance(raw, str):
            raise ValueError(f"'{key}' must be a UUID string.")
        out[key] = str(UUID(raw))
    ident = payload.get("source_image_identity")
    if not isinstance(ident, str) or not (8 <= len(ident) <= 256):
        raise ValueError("'source_image_identity' must be a string (8-256 chars).")
    out["source_image_identity"] = ident
    return out


def run_recognize_furniture_task(
    payload: dict[str, Any],
    ctx: JobExecutionContext,
) -> dict[str, Any]:
    try:
        validated = validate_recognize_furniture_payload(payload)
    except ValueError as exc:
        raise PermanentTaskError(code="invalid_recognition_payload", message=str(exc)) from exc

    if ctx.is_cancellation_requested():
        return {"status": "cancelled", "recognition_run_id": validated["recognition_run_id"]}

    raise PermanentTaskError(
        code="furniture_recognition_disabled",
        message="AI furniture recognition provider execution is disabled pending stakeholder approval and live DB wiring.",
    )
