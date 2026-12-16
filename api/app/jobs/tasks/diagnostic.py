"""Deterministic, harmless internal diagnostic task verifying queue -> worker -> DB execution."""

from __future__ import annotations

import hashlib
import time
from typing import Any, Protocol
from uuid import UUID

from app.jobs.lifecycle import (
    PermanentTaskError,
    RetryableTaskError,
    TaskCancelledError,
)


class JobExecutionContext(Protocol):
    """Minimal safe interface exposed by the worker harness to task handlers."""

    @property
    def job_id(self) -> UUID: ...

    @property
    def user_id(self) -> UUID: ...

    @property
    def project_id(self) -> UUID | None: ...

    @property
    def room_id(self) -> UUID | None: ...

    @property
    def attempt_count(self) -> int: ...

    def report_progress(self, percent: int) -> None: ...

    def is_cancellation_requested(self) -> bool: ...


def validate_diagnostic_payload(payload: dict[str, Any]) -> dict[str, Any]:
    """Validates bounded diagnostic task input without accepting arbitrary code or paths."""
    allowed_keys = {
        "message",
        "iterations",
        "simulate_transient_failures",
        "simulate_permanent_failure",
        "simulate_sleep_seconds",
    }
    unexpected = set(payload.keys()) - allowed_keys
    if unexpected:
        raise ValueError(f"Unsupported diagnostic payload keys: {sorted(unexpected)}")

    raw_message = payload.get("message", "ruumivo-diagnostic")
    if not isinstance(raw_message, str) or "\x00" in raw_message:
        raise ValueError("Diagnostic 'message' must be a valid string.")
    message = raw_message.strip()
    if not (1 <= len(message) <= 120):
        raise ValueError("Diagnostic 'message' length must be between 1 and 120 characters.")

    iterations = payload.get("iterations", 2)
    if isinstance(iterations, bool) or not isinstance(iterations, int) or not (1 <= iterations <= 10):
        raise ValueError("Diagnostic 'iterations' must be an integer between 1 and 10.")

    transient = payload.get("simulate_transient_failures", 0)
    if isinstance(transient, bool) or not isinstance(transient, int) or not (0 <= transient <= 5):
        raise ValueError("'simulate_transient_failures' must be between 0 and 5.")

    perm_fail = payload.get("simulate_permanent_failure", False)
    if not isinstance(perm_fail, bool):
        raise ValueError("'simulate_permanent_failure' must be a boolean.")

    sleep_secs = payload.get("simulate_sleep_seconds", 0.0)
    if isinstance(sleep_secs, bool) or not isinstance(sleep_secs, (int, float)) or not (0.0 <= float(sleep_secs) <= 2.0):
        raise ValueError("'simulate_sleep_seconds' must be between 0.0 and 2.0 seconds.")

    return {
        "message": message,
        "iterations": iterations,
        "simulate_transient_failures": transient,
        "simulate_permanent_failure": perm_fail,
        "simulate_sleep_seconds": float(sleep_secs),
    }


def run_diagnostic_echo_task(
    payload: dict[str, Any],
    ctx: JobExecutionContext,
) -> dict[str, Any]:
    """Performs deterministic SHA-256 hashing rounds with cooperative progress & cancel checks."""
    try:
        validated = validate_diagnostic_payload(payload)
    except ValueError as exc:
        raise PermanentTaskError(code="invalid_diagnostic_payload", message=str(exc)) from exc

    if validated["simulate_permanent_failure"]:
        raise PermanentTaskError(
            code="simulated_permanent_failure",
            message="Diagnostic task aborted permanently as requested.",
        )

    iterations: int = validated["iterations"]
    sleep_secs: float = validated["simulate_sleep_seconds"]
    digest_input = f"{ctx.job_id}:{validated['message']}".encode("utf-8")

    for step in range(1, iterations + 1):
        if ctx.is_cancellation_requested():
            raise TaskCancelledError()
        if sleep_secs > 0:
            time.sleep(sleep_secs / iterations)
        if ctx.is_cancellation_requested():
            raise TaskCancelledError()
        digest_input = hashlib.sha256(digest_input).digest()
        pct = min(95, int((step / iterations) * 90))
        ctx.report_progress(pct)

    if ctx.attempt_count <= validated["simulate_transient_failures"]:
        raise RetryableTaskError(
            code="simulated_transient_failure",
            message="Simulated transient worker failure for retry verification.",
        )

    return {
        "status": "verified",
        "iterations_completed": iterations,
        "digest_prefix": digest_input.hex()[:16],
    }
