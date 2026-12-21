"""Background worker task for AI furniture addition & removal (PART 14.4).

Strictly disabled in production (`allow_in_production = False`) and NEVER auto-retried
(`auto_retry_allowed = False`) so billable editing calls cannot double-charge.
"""

from __future__ import annotations

from typing import Any
from uuid import UUID

from app.jobs.lifecycle import PermanentTaskError
from app.jobs.tasks.diagnostic import JobExecutionContext

ALLOWED_EDIT_OPS = frozenset({"add_furniture", "remove_furniture"})


def validate_edit_room_furniture_payload(payload: dict[str, Any]) -> dict[str, Any]:
    allowed = {
        "edit_id",
        "session_id",
        "source_revision_id",
        "user_id",
        "operation_type",
        "idempotency_key",
    }
    extra = set(payload.keys()) - allowed
    if extra:
        raise ValueError(f"Unsupported furniture edit payload keys: {sorted(extra)}")
    out: dict[str, Any] = {}
    for key in ("edit_id", "session_id", "source_revision_id", "user_id"):
        raw = payload.get(key)
        if not isinstance(raw, str):
            raise ValueError(f"'{key}' must be a UUID string.")
        out[key] = str(UUID(raw))
    op = payload.get("operation_type")
    if not isinstance(op, str) or op not in ALLOWED_EDIT_OPS:
        raise ValueError("'operation_type' must be 'add_furniture' or 'remove_furniture'.")
    out["operation_type"] = op
    idem = payload.get("idempotency_key")
    if not isinstance(idem, str) or not (8 <= len(idem) <= 128):
        raise ValueError("'idempotency_key' must be a string (8-128 chars).")
    out["idempotency_key"] = idem
    return out


def run_edit_room_furniture_task(
    payload: dict[str, Any],
    ctx: JobExecutionContext,
) -> dict[str, Any]:
    try:
        validated = validate_edit_room_furniture_payload(payload)
    except ValueError as exc:
        raise PermanentTaskError(code="invalid_edit_payload", message=str(exc)) from exc

    if ctx.is_cancellation_requested():
        return {
            "status": "cancelled",
            "edit_id": validated["edit_id"],
            "operation_type": validated["operation_type"],
        }

    raise PermanentTaskError(
        code="furniture_edit_disabled",
        message=(
            f"AI {validated['operation_type']} provider execution is disabled pending "
            "approved editing provider verification, AI processing rights, and live DB wiring."
        ),
    )
