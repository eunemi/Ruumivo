"""Dependency-aware CatalogueImportWorker task registered in `app.jobs.registry` (PART 13.11)."""

from __future__ import annotations

from typing import Any
from uuid import UUID

from app.jobs.lifecycle import PermanentTaskError
from app.jobs.tasks.diagnostic import JobExecutionContext

_REQUIRED_UUID_KEYS = ("import_job_id", "actor_user_id")


def validate_catalogue_import_payload(payload: dict[str, Any]) -> dict[str, Any]:
    """Strict allowlisted payload validator — never accepts arbitrary SQL, paths, or URLs."""
    allowed = {"import_job_id", "actor_user_id", "validation_snapshot_hash", "allow_partial_import"}
    unexpected = set(payload.keys()) - allowed
    if unexpected:
        raise ValueError(f"Unsupported import task payload keys: {sorted(unexpected)}")

    out: dict[str, Any] = {}
    for key in _REQUIRED_UUID_KEYS:
        raw = payload.get(key)
        if not isinstance(raw, str):
            raise ValueError(f"'{key}' must be a UUID string.")
        out[key] = str(UUID(raw))

    snap = payload.get("validation_snapshot_hash")
    if not isinstance(snap, str) or len(snap) != 64:
        raise ValueError("'validation_snapshot_hash' must be a 64-char SHA-256 hex digest.")
    out["validation_snapshot_hash"] = snap

    partial = payload.get("allow_partial_import", False)
    if not isinstance(partial, bool):
        raise ValueError("'allow_partial_import' must be a boolean.")
    out["allow_partial_import"] = partial
    return out


def run_catalogue_import_task(
    payload: dict[str, Any],
    ctx: JobExecutionContext,
) -> dict[str, Any]:
    """Worker entrypoint executing queued bulk imports only when live DB executor is wired.

    Never auto-retries mutations (`auto_retry_allowed = False` in `TASK_REGISTRY`).
    """
    try:
        validated = validate_catalogue_import_payload(payload)
    except ValueError as exc:
        raise PermanentTaskError(code="invalid_import_payload", message=str(exc)) from exc

    if ctx.is_cancellation_requested():
        return {"status": "cancelled", "import_job_id": validated["import_job_id"]}

    # Live Supabase/PostgreSQL worker execution adapter is attached once live DB credentials exist.
    raise PermanentTaskError(
        code="import_worker_db_not_configured",
        message="Live database executor is not configured in this environment.",
    )
