"""Immutable provenance metadata for AI interior design image generation runs."""

from __future__ import annotations

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class GenerationProvenance(BaseModel):
    """Binds generated design outputs immutably to source photograph, analysis, prompt, and model."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    generation_schema_version: str = Field(min_length=1, max_length=32)
    request_id: str = Field(min_length=4, max_length=128)
    idempotency_key: str | None = Field(default=None, max_length=128)
    user_id: UUID
    project_id: UUID
    room_id: UUID
    source_image_path: str = Field(min_length=1, max_length=512)
    source_image_sha256: str = Field(min_length=64, max_length=64)
    prepared_reference_sha256: str = Field(min_length=64, max_length=64)
    room_analysis_schema_version: str = Field(min_length=1, max_length=32)
    prompt_package_schema_version: str = Field(min_length=1, max_length=32)
    prompt_template_version: str = Field(min_length=1, max_length=32)
    style_definition_version: str = Field(min_length=1, max_length=32)
    prompt_reproducibility_sha256: str = Field(min_length=64, max_length=64)
    provider: str = Field(min_length=1, max_length=80)
    model_id: str = Field(min_length=1, max_length=80)
    provider_request_id: str | None = Field(default=None, max_length=160)
    seed: int | None = Field(default=None, ge=0, le=2**31 - 1)
    output_count_requested: int = Field(ge=1, le=3)
    output_count_returned: int = Field(ge=1, le=3)
    generated_at: datetime
    processing_duration_ms: int = Field(ge=0)
    is_simulated: bool = False
    is_ephemeral_only: Literal[True] = True
