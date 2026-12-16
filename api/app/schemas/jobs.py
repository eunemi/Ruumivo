"""Typed Pydantic schemas for background job status, cancellation, and readiness checks."""

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.jobs.lifecycle import JobStatus, JobType

ComponentHealthStatus = Literal["ok", "unavailable", "unconfigured"]


class BackgroundJobResponse(BaseModel):
    """Sanitized user-facing representation of a durable public.background_jobs record."""

    model_config = ConfigDict(frozen=True)

    id: UUID = Field(description="Background job UUID.")
    project_id: UUID | None = Field(default=None, description="Optional target project UUID.")
    room_id: UUID | None = Field(default=None, description="Optional target room UUID.")
    job_type: JobType = Field(description="Registered internal job type identifier.")
    status: JobStatus = Field(description="Current authoritative lifecycle status.")
    progress: int | None = Field(
        default=None,
        ge=0,
        le=100,
        description="Actual execution percentage (0-100) or null if indeterminate.",
    )
    attempt_count: int = Field(ge=0, description="Number of worker execution attempts started.")
    max_retries: int = Field(ge=0, description="Maximum allowed retries after initial attempt.")
    cancel_requested: bool = Field(
        default=False,
        description="True when cancellation has been requested for a queued or running job.",
    )
    error_code: str | None = Field(
        default=None,
        description="Sanitized error identifier when retrying or permanently failed.",
    )
    created_at: datetime = Field(description="Job creation timestamp (UTC).")
    updated_at: datetime = Field(description="Last durable status update timestamp (UTC).")
    started_at: datetime | None = Field(default=None, description="First attempt start timestamp (UTC).")
    completed_at: datetime | None = Field(default=None, description="Terminal completion timestamp (UTC).")


class ReadinessResponse(BaseModel):
    """Sanitized infrastructure readiness summary omitting credentials, hosts, and internal counts."""

    model_config = ConfigDict(frozen=True)

    status: Literal["ready", "degraded"] = Field(description="Overall readiness state.")
    process: Literal["ok"] = Field(default="ok", description="FastAPI process liveness.")
    database: ComponentHealthStatus = Field(description="PostgreSQL/Supabase configuration & reachability status.")
    redis: ComponentHealthStatus = Field(description="Redis queue broker reachability status.")
    worker_active: bool = Field(description="True when at least one active RQ worker is polling this environment's queue.")
