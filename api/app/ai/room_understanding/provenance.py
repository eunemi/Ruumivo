"""Immutable source provenance and execution metadata for room understanding runs."""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class RoomAnalysisProvenance(BaseModel):
    """Binds validated room observations immutably to source image SHA-256 and model metadata."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    analysis_schema_version: str = Field(min_length=1, max_length=32)
    analysis_instruction_version: str = Field(min_length=1, max_length=32)
    provider: str = Field(min_length=1, max_length=80)
    model_id: str = Field(min_length=1, max_length=80)
    source_image_path: str = Field(min_length=1, max_length=512)
    source_image_sha256: str = Field(min_length=64, max_length=64)
    source_image_width: int = Field(ge=1)
    source_image_height: int = Field(ge=1)
    provider_request_id: str | None = Field(default=None, max_length=160)
    analyzed_at: datetime
    processing_duration_ms: int = Field(ge=0)
    is_simulated: bool = False
