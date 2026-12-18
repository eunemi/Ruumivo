"""Typed Pydantic schemas for authorized generated interior design retrieval APIs."""

from __future__ import annotations

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.design_persistence import (
    AllowedDesignMime,
    GeometryStatus,
    PublicationStatus,
)
from app.schemas.projects import ProjectPagination

DesignAvailabilityStatus = Literal["available", "private_review"]


class GeneratedDesignSummaryResponse(BaseModel):
    """User-safe generated design summary omitting private prompts, storage paths, and provider secrets."""

    model_config = ConfigDict(frozen=True)

    design_id: UUID
    generation_id: UUID
    source_image_version_id: UUID
    interior_style: str | None = Field(
        default=None,
        description="Selected interior style name or slug when recorded.",
    )
    width: int = Field(ge=1)
    height: int = Field(ge=1)
    content_type: AllowedDesignMime
    geometry_validation_status: GeometryStatus
    availability_status: PublicationStatus
    is_saved: bool = False
    created_at: datetime


class GeneratedDesignDetailResponse(GeneratedDesignSummaryResponse):
    """Detailed user-safe design metadata including optional aspect ratio / technical state."""

    output_index: int = Field(ge=0, le=2)
    size_bytes: int = Field(ge=1)
    technical_validation_status: str
    is_simulated: bool = False


class GeneratedDesignListResponse(BaseModel):
    """Paginated response of caller-owned publishable generated designs for a room."""

    model_config = ConfigDict(frozen=True)

    items: list[GeneratedDesignSummaryResponse]
    pagination: ProjectPagination


class GeneratedDesignImageUrlResponse(BaseModel):
    """Short-lived signed retrieval URL response (never cached or logged)."""

    model_config = ConfigDict(frozen=True)

    design_id: UUID
    signed_url: str = Field(repr=False)
    content_type: AllowedDesignMime
    expires_in_seconds: int = Field(ge=30, le=3600)
    availability_status: PublicationStatus

    def __repr__(self) -> str:
        return (
            f"GeneratedDesignImageUrlResponse(design_id={self.design_id}, "
            f"content_type={self.content_type!r}, expires_in_seconds={self.expires_in_seconds})"
        )
