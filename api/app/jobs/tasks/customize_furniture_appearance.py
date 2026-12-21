"""Background worker task for AI furniture appearance customization (PART 14.5).

Strictly disabled in production (`allow_in_production = False`) and NEVER auto-retried
(`auto_retry_allowed = False`) so billable editing calls cannot double-charge.
"""

from __future__ import annotations

from typing import Any
from uuid import UUID

from app.jobs.lifecycle import PermanentTaskError
from app.jobs.tasks.diagnostic import JobExecutionContext

ALLOWED_APPEARANCE_OPS = frozenset(
    {"change_color", "change_material", "change_texture", "change_finish"}
)


def validate_appearance_edit_payload(payload: dict[str, Any]) -> dict[str, Any]:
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
        raise ValueError(f"Unsupported appearance edit payload keys: {sorted(extra)}")
    out: dict[str, Any] = {}
    for key in ("edit_id", "session_id", "source_revision_id", "user_id"):
        raw = payload.get(key)
        if not isinstance(raw, str):
            raise ValueError(f"'{key}' must be a UUID string.")
        out[key] = str(UUID(raw))
    op = payload.get("operation_type")
    if not isinstance(op, str) or op not in ALLOWED_APPEARANCE_OPS:
        raise ValueError(
            "'operation_type' must be one of change_color, change_material, change_texture, change_finish."
        )
    out["operation_type"] = op
    idem = payload.get("idempotency_key")
    if not isinstance(idem, str) or not (8 <= len(idem) <= 128):
        raise ValueError("'idempotency_key' must be a string (8-128 chars).")
    out["idempotency_key"] = idem
    return out


def run_appearance_edit_task(
    payload: dict[str, Any],
    ctx: JobExecutionContext,
) -> dict[str, Any]:
    try:
        validated = validate_appearance_edit_payload(payload)
    except ValueError as exc:
        raise PermanentTaskError(code="invalid_appearance_payload", message=str(exc)) from exc

    if ctx.is_cancellation_requested():
        return {
            "status": "cancelled",
            "edit_id": validated["edit_id"],
            "operation_type": validated["operation_type"],
        }

    raise PermanentTaskError(
        code="appearance_edit_disabled",
        message=(
            f"AI {validated['operation_type']} provider execution is disabled pending "
            "approved editing provider verification, AI processing rights, and live DB wiring."
        ),
    )
