"""Strict allowlisted registry of internal background tasks (blocks arbitrary code execution)."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from app.core.config import Settings
from app.core.errors import InvalidJobPayloadError, UnsupportedJobTypeError
from app.jobs.tasks.catalogue_import import (
    run_catalogue_import_task,
    validate_catalogue_import_payload,
)
from app.jobs.tasks.diagnostic import (
    JobExecutionContext,
    run_diagnostic_echo_task,
    validate_diagnostic_payload,
)
from app.jobs.tasks.generate_room_design import (
    run_generate_room_design_task,
    validate_generate_room_design_payload,
)
from app.jobs.tasks.recognize_design_furniture import (
    run_recognize_furniture_task,
    validate_recognize_furniture_payload,
)
from app.jobs.tasks.customize_furniture_appearance import (
    run_appearance_edit_task,
    validate_appearance_edit_payload,
)
from app.jobs.tasks.edit_room_furniture import (
    run_edit_room_furniture_task,
    validate_edit_room_furniture_payload,
)
from app.jobs.tasks.replace_design_furniture import (
    run_replace_furniture_task,
    validate_replace_furniture_payload,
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
    "generate_room_design": RegisteredTaskSpec(
        job_type="generate_room_design",
        validator=validate_generate_room_design_payload,
        handler=run_generate_room_design_task,
        allow_in_production=False,
        auto_retry_allowed=False,
    ),
    "catalogue_import": RegisteredTaskSpec(
        job_type="catalogue_import",
        validator=validate_catalogue_import_payload,
        handler=run_catalogue_import_task,
        allow_in_production=False,
        auto_retry_allowed=False,
    ),
    "recognize_design_furniture": RegisteredTaskSpec(
        job_type="recognize_design_furniture",
        validator=validate_recognize_furniture_payload,
        handler=run_recognize_furniture_task,
        allow_in_production=False,
        auto_retry_allowed=False,
    ),
    "replace_design_furniture": RegisteredTaskSpec(
        job_type="replace_design_furniture",
        validator=validate_replace_furniture_payload,
        handler=run_replace_furniture_task,
        allow_in_production=False,
        auto_retry_allowed=False,
    ),
    "edit_room_furniture": RegisteredTaskSpec(
        job_type="edit_room_furniture",
        validator=validate_edit_room_furniture_payload,
        handler=run_edit_room_furniture_task,
        allow_in_production=False,
        auto_retry_allowed=False,
    ),
    "customize_furniture_appearance": RegisteredTaskSpec(
        job_type="customize_furniture_appearance",
        validator=validate_appearance_edit_payload,
        handler=run_appearance_edit_task,
        allow_in_production=False,
        auto_retry_allowed=False,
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
    if job_type == "generate_room_design" and (
        settings.ai_generation_emergency_disable
        or not settings.ai_enabled
        or not settings.ai_generation_enabled
        or not settings.ai_workflow_enabled
    ):
        raise UnsupportedJobTypeError(
            message="AI room design generation jobs are currently disabled."
        )
    if job_type == "recognize_design_furniture" and not settings.ai_furniture_recognition_enabled:
        raise UnsupportedJobTypeError(
            message="AI furniture recognition jobs are currently disabled."
        )
    if job_type == "replace_design_furniture" and (
        settings.ai_generation_emergency_disable
        or not settings.ai_room_customization_enabled
        or not settings.ai_furniture_replacement_enabled
    ):
        raise UnsupportedJobTypeError(
            message="AI furniture replacement jobs are currently disabled."
        )
    if job_type == "edit_room_furniture" and (
        settings.ai_generation_emergency_disable
        or not settings.ai_room_customization_enabled
        or not (
            settings.ai_furniture_addition_enabled
            or settings.ai_furniture_removal_enabled
        )
    ):
        raise UnsupportedJobTypeError(
            message="AI furniture addition/removal jobs are currently disabled."
        )
    if job_type == "customize_furniture_appearance" and (
        settings.ai_generation_emergency_disable
        or not settings.ai_room_customization_enabled
        or not (
            settings.ai_furniture_color_enabled
            or settings.ai_furniture_material_enabled
            or settings.ai_furniture_texture_enabled
            or settings.ai_furniture_finish_enabled
        )
    ):
        raise UnsupportedJobTypeError(
            message="AI furniture appearance customization jobs are currently disabled."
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
