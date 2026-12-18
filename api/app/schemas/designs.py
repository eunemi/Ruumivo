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


SourceAvailabilityStatus = Literal["available", "unavailable"]
GeometryCategoryKey = Literal[
    "openings",
    "wall_boundaries",
    "camera_perspective",
    "ceiling_and_floor",
    "fixed_architecture",
]
GeometryCategoryFindingStatus = Literal[
    "verified",
    "deviation_detected",
    "insufficient_evidence",
    "not_evaluated",
]


class ComparisonSourceImageSummary(BaseModel):
    """Exact historical source photograph revision metadata & optional short-TTL signed URL."""

    model_config = ConfigDict(frozen=True)

    version_id: UUID
    version_number: int | None = Field(default=None, ge=1)
    availability: SourceAvailabilityStatus
    unavailable_reason: str | None = None
    width: int | None = Field(default=None, ge=1)
    height: int | None = Field(default=None, ge=1)
    content_type: AllowedDesignMime | None = None
    created_at: datetime | None = None
    signed_url: str | None = Field(default=None, repr=False)
    expires_in_seconds: int | None = Field(default=None, ge=30, le=3600)

    def __repr__(self) -> str:
        return (
            f"ComparisonSourceImageSummary(version_id={self.version_id}, "
            f"availability={self.availability!r}, has_url={self.signed_url is not None})"
        )


class GeometryCategoryFinding(BaseModel):
    """Sanitized category-level structural comparison finding omitting internal prompts or raw payloads."""

    model_config = ConfigDict(frozen=True)

    category: GeometryCategoryKey
    label: str
    status: GeometryCategoryFindingStatus
    summary: str


class ComparisonGeometrySummary(BaseModel):
    """User-safe geometry evaluation summary omitting unvalidated accuracy percentages."""

    model_config = ConfigDict(frozen=True)

    acceptance_status: GeometryStatus
    evaluation_method: str = "not_evaluated"
    evaluated_at: datetime | None = None
    perspective_status: str | None = None
    aspect_ratio_compatible: bool | None = None
    orientation_consistent: bool | None = None
    suspected_cropping: bool | None = None
    suspected_stretching: bool | None = None
    categories: list[GeometryCategoryFinding] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    limitations: list[str] = Field(default_factory=list)
    disclaimer: str


class DesignComparisonResponse(BaseModel):
    """Authorized comparison payload binding a publishable design to its exact source revision."""

    model_config = ConfigDict(frozen=True)

    design: GeneratedDesignDetailResponse
    redesign_intensity: str | None = None
    source_image: ComparisonSourceImageSummary
    geometry: ComparisonGeometrySummary


class DesignSourceImageUrlResponse(BaseModel):
    """Short-lived signed retrieval URL for a design's exact immutable source photograph revision."""

    model_config = ConfigDict(frozen=True)

    design_id: UUID
    source_image_version_id: UUID
    signed_url: str = Field(repr=False)
    content_type: AllowedDesignMime
    expires_in_seconds: int = Field(ge=30, le=3600)

    def __repr__(self) -> str:
        return (
            f"DesignSourceImageUrlResponse(design_id={self.design_id}, "
            f"source_image_version_id={self.source_image_version_id}, "
            f"expires_in_seconds={self.expires_in_seconds})"
        )
