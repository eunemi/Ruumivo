"""Job lifecycle states, transition validation, idempotency hashing, and retry policies."""

from __future__ import annotations

import hashlib
import json
import random
from typing import Any, Literal
from uuid import UUID

from app.core.errors import InvalidJobPayloadError, JobStateConflictError

JobStatus = Literal["queued", "running", "retrying", "succeeded", "failed", "cancelled"]
JobType = Literal["diagnostic_echo", "generate_room_design"]

JOB_STATUSES: tuple[JobStatus, ...] = (
    "queued",
    "running",
    "retrying",
    "succeeded",
    "failed",
    "cancelled",
)
TERMINAL_JOB_STATUSES: frozenset[JobStatus] = frozenset({"succeeded", "failed", "cancelled"})

PERMITTED_JOB_TRANSITIONS: dict[JobStatus, frozenset[JobStatus]] = {
    "queued": frozenset({"running", "cancelled", "failed"}),
    "running": frozenset({"succeeded", "retrying", "failed", "cancelled"}),
    "retrying": frozenset({"queued", "running", "cancelled", "failed"}),
    "succeeded": frozenset(),
    "failed": frozenset(),
    "cancelled": frozenset(),
}

_FORBIDDEN_KEY_FRAGMENTS = (
    "access_token",
    "refresh_token",
    "id_token",
    "signed_url",
    "signedurl",
    "authorization",
    "password",
    "secret",
    "service_role",
    "cookie",
)


class RetryableTaskError(Exception):
    """Raised by task handlers on transient infrastructure errors eligible for retry."""

    def __init__(self, *, code: str = "transient_task_error", message: str = "Temporary processing error.") -> None:
        super().__init__(message)
        self.code = code
        self.message = message


class PermanentTaskError(Exception):
    """Raised by task handlers on permanent validation or authorization failures (no retry)."""

    def __init__(self, *, code: str = "permanent_task_error", message: str = "Task cannot proceed.") -> None:
        super().__init__(message)
        self.code = code
        self.message = message


class TaskCancelledError(Exception):
    """Raised when a running task detects cooperative cancellation acknowledgement."""


def validate_job_transition(current: JobStatus, target: JobStatus) -> None:
    """Verifies that transitioning `current -> target` obeys the job lifecycle graph."""
    allowed = PERMITTED_JOB_TRANSITIONS.get(current, frozenset())
    if target not in allowed:
        raise JobStateConflictError(
            message=f"Job state transition from '{current}' to '{target}' is not permitted."
        )


def validate_progress(progress: int | None) -> int | None:
    """Validates nullable progress percentage inside [0, 100]."""
    if progress is None:
        return None
    if isinstance(progress, bool) or not isinstance(progress, int) or not (0 <= progress <= 100):
        raise ValueError("Job progress must be an integer between 0 and 100.")
    return progress


def _assert_safe_payload_node(node: Any) -> None:
    if isinstance(node, dict):
        for key, value in node.items():
            key_lower = str(key).lower()
            if any(frag in key_lower for frag in _FORBIDDEN_KEY_FRAGMENTS):
                raise InvalidJobPayloadError(
                    message=f"Job payload field '{key}' is not permitted."
                )
            _assert_safe_payload_node(value)
    elif isinstance(node, list):
        for item in node:
            _assert_safe_payload_node(item)
    elif isinstance(node, str):
        stripped = node.strip()
        if stripped.startswith("eyJ") and stripped.count(".") >= 2:
            raise InvalidJobPayloadError(
                message="Authentication tokens must never be included inside background job payloads."
            )
        if stripped.startswith(("http://", "https://")) and "token=" in stripped.lower():
            raise InvalidJobPayloadError(
                message="Signed URLs must never be included inside background job payloads."
            )


def sanitize_and_fingerprint_payload(
    *,
    job_type: str,
    project_id: UUID | None,
    room_id: UUID | None,
    payload: dict[str, Any],
    max_bytes: int,
) -> tuple[dict[str, Any], str]:
    """Validates payload limits, blocks tokens/secrets, and returns canonical payload + SHA-256 fingerprint."""
    _assert_safe_payload_node(payload)
    try:
        encoded = json.dumps(payload, sort_keys=True, separators=(",", ":"), allow_nan=False)
    except (TypeError, ValueError) as exc:
        raise InvalidJobPayloadError(message="Job payload must be finite JSON-serializable data.") from exc

    if len(encoded.encode("utf-8")) > max_bytes:
        raise InvalidJobPayloadError(
            message=f"Job payload exceeds maximum allowed size of {max_bytes} bytes."
        )

    fingerprint_input = json.dumps(
        {
            "job_type": job_type,
            "project_id": str(project_id) if project_id is not None else None,
            "room_id": str(room_id) if room_id is not None else None,
            "payload": payload,
        },
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=True,
    )
    fingerprint = hashlib.sha256(fingerprint_input.encode("utf-8")).hexdigest()
    return json.loads(encoded), fingerprint


def compute_retry_schedule(
    *,
    max_retries: int,
    base_seconds: float,
    max_backoff_seconds: float = 120.0,
) -> list[int]:
    """Builds bounded exponential backoff intervals with +/-20% jitter for RQ Retry."""
    intervals: list[int] = []
    for retry_num in range(1, max_retries + 1):
        raw = min(base_seconds * (2 ** (retry_num - 1)), max_backoff_seconds)
        jittered = raw * random.uniform(0.8, 1.2)
        intervals.append(max(1, round(jittered)))
    return intervals
