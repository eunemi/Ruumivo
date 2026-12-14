"""Typed Pydantic request, query, and response schemas for Project Management."""

from datetime import datetime
from typing import Any, Literal, Self
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

ProjectStatus = Literal["draft", "active", "archived"]
ProjectSortField = Literal["updated_at", "created_at", "title"]
SortOrder = Literal["asc", "desc"]

PROJECT_TITLE_MIN_LENGTH = 1
PROJECT_TITLE_MAX_LENGTH = 120
PROJECT_DESCRIPTION_MAX_LENGTH = 2000


def _validate_clean_title(value: Any) -> str:
    """Validates non-empty trimmed project titles aligned with SQL length checks."""
    if not isinstance(value, str):
        raise ValueError("Project title must be a string.")
    if "\x00" in value:
        raise ValueError("Project title must not contain NUL bytes.")
    cleaned = value.strip()
    if len(cleaned) < PROJECT_TITLE_MIN_LENGTH or len(cleaned) > PROJECT_TITLE_MAX_LENGTH:
        raise ValueError(
            f"Project title must be between {PROJECT_TITLE_MIN_LENGTH} and {PROJECT_TITLE_MAX_LENGTH} characters after trimming."
        )
    return cleaned


def _validate_clean_description(value: Any) -> str | None:
    """Validates optional nullable project descriptions against SQL 2000-char limits."""
    if value is None:
        return None
    if not isinstance(value, str):
        raise ValueError("Project description must be a string or null.")
    if "\x00" in value:
        raise ValueError("Project description must not contain NUL bytes.")
    if len(value) > PROJECT_DESCRIPTION_MAX_LENGTH:
        raise ValueError(
            f"Project description must not exceed {PROJECT_DESCRIPTION_MAX_LENGTH} characters."
        )
    cleaned = value.strip()
    return cleaned if cleaned else None


class ProjectCreate(BaseModel):
    """Request payload for creating a new authenticated user project in draft status."""

    model_config = ConfigDict(extra="forbid")

    title: str = Field(
        min_length=PROJECT_TITLE_MIN_LENGTH,
        max_length=PROJECT_TITLE_MAX_LENGTH,
        description="Project title (1..120 characters after trimming whitespace).",
        examples=["My Living Room Makeover"],
    )
    description: str | None = Field(
        default=None,
        max_length=PROJECT_DESCRIPTION_MAX_LENGTH,
        description="Optional project description (maximum 2,000 characters).",
        examples=["A warm Modern Indian living room redesign."],
    )

    @field_validator("title", mode="before")
    @classmethod
    def _validate_title(cls, value: Any) -> str:
        return _validate_clean_title(value)

    @field_validator("description", mode="before")
    @classmethod
    def _validate_description(cls, value: Any) -> str | None:
        return _validate_clean_description(value)


class ProjectUpdate(BaseModel):
    """Partial update payload rejecting unknown fields, empty updates, and immutable keys."""

    model_config = ConfigDict(extra="forbid")

    title: str | None = Field(
        default=None,
        max_length=PROJECT_TITLE_MAX_LENGTH,
        description="Updated project title (omit to keep unchanged; null rejected).",
    )
    description: str | None = Field(
        default=None,
        max_length=PROJECT_DESCRIPTION_MAX_LENGTH,
        description="Updated description (pass explicit null to clear; omit to keep unchanged).",
    )
    status: ProjectStatus | None = Field(
        default=None,
        description="Allowed lifecycle transition target from active/draft projects.",
    )

    @field_validator("title", mode="before")
    @classmethod
    def _validate_title(cls, value: Any) -> str | None:
        if value is None:
            return None
        return _validate_clean_title(value)

    @field_validator("description", mode="before")
    @classmethod
    def _validate_description(cls, value: Any) -> str | None:
        return _validate_clean_description(value)

    @model_validator(mode="after")
    def _ensure_valid_partial_fields(self) -> Self:
        if not self.model_fields_set:
            raise ValueError(
                "Update payload must specify at least one field (title, description, or status)."
            )
        if "title" in self.model_fields_set and self.title is None:
            raise ValueError("Project title cannot be null.")
        if "status" in self.model_fields_set and self.status is None:
            raise ValueError("Project status cannot be null.")
        return self


class ProjectResponse(BaseModel):
    """Serialized project representation matching permitted public.projects columns."""

    model_config = ConfigDict(frozen=True)

    id: UUID = Field(description="Project UUID.")
    user_id: UUID = Field(description="Verified owning user UUID.")
    title: str = Field(description="Project title.")
    description: str | None = Field(default=None, description="Optional project description.")
    status: ProjectStatus = Field(description="Current project lifecycle status.")
    created_at: datetime = Field(description="Project creation timestamp (UTC).")
    updated_at: datetime = Field(description="Last project update timestamp (UTC).")


class ProjectPagination(BaseModel):
    """Offset-based pagination metadata for project listings."""

    model_config = ConfigDict(frozen=True)

    page: int = Field(ge=1, description="Current 1-based page number.")
    limit: int = Field(ge=1, le=100, description="Maximum items returned per page.")
    total: int = Field(ge=0, description="Total matching projects owned by the caller.")
    total_pages: int = Field(ge=0, description="Total pages across matching projects.")
    has_next: bool = Field(description="True when another page follows this page.")
    has_previous: bool = Field(description="True when a prior populated page precedes this page.")


class ProjectListResponse(BaseModel):
    """Paginated response wrapper returned by GET /api/v1/projects."""

    model_config = ConfigDict(frozen=True)

    items: list[ProjectResponse] = Field(description="Projects matching current query criteria.")
    pagination: ProjectPagination = Field(description="Pagination counters and navigation flags.")
