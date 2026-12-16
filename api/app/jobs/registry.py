"""Strict allowlisted registry of internal background tasks (blocks arbitrary code execution)."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from app.core.config import Settings
from app.core.errors import InvalidJobPayloadError, UnsupportedJobTypeError
from app.jobs.tasks.diagnostic import (
    JobExecutionContext,
    run_diagnostic_echo_task,
    validate_diagnostic_payload,
)

TaskValidator = Callable[[dict[str, Any]], dict[str, Any]]
TaskHandler = Callable[[dict[str, Any], JobExecutionContext], dict[str, Any]]


@dataclass(frozen=True, slots=True)
class RegisteredTaskSpec:
    """Explicit task definition registered on both FastAPI dispatcher and worker."""

    job_type: str
    validator: TaskValidator
    handler: TaskHandler
    allow_in_production: bool
    auto_retry_allowed: bool


TASK_REGISTRY: dict[str, RegisteredTaskSpec] = {
    "diagnostic_echo": RegisteredTaskSpec(
        job_type="diagnostic_echo",
        validator=validate_diagnostic_payload,
        handler=run_diagnostic_echo_task,
        allow_in_production=False,
        auto_retry_allowed=True,
    ),
}


def resolve_registered_task(
    job_type: str,
    *,
    settings: Settings,
) -> RegisteredTaskSpec:
    """Resolves an approved task spec or fails cleanly if unknown or blocked in production."""
    spec = TASK_REGISTRY.get(job_type)
    if spec is None:
        raise UnsupportedJobTypeError(
            message=f"Job type '{job_type}' is not registered."
        )
    if settings.is_production and not spec.allow_in_production:
        raise UnsupportedJobTypeError(
            message=f"Job type '{job_type}' is disabled in production."
        )
    if job_type == "diagnostic_echo" and not settings.enable_diagnostic_jobs:
        raise UnsupportedJobTypeError(
            message="Diagnostic background jobs are currently disabled."
        )
    return spec


def validate_registered_payload(
    job_type: str,
    payload: dict[str, Any],
    *,
    settings: Settings,
) -> dict[str, Any]:
    """Validates payload schema through the registered task's strict allowlisted validator."""
    spec = resolve_registered_task(job_type, settings=settings)
    try:
        return spec.validator(payload)
    except ValueError as exc:
        raise InvalidJobPayloadError(message=str(exc)) from exc
