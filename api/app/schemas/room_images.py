"""Typed Pydantic schemas for room photograph uploads and signed URL retrieval."""

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class RoomImageUploadResponse(BaseModel):
    """Metadata returned after validating, normalizing, and linking a room photograph."""

    model_config = ConfigDict(frozen=True)

    room_id: UUID = Field(description="Verified room UUID.")
    has_image: Literal[True] = Field(
        default=True,
        description="Indicates the room currently stores a validated photograph reference.",
    )
    width: int = Field(ge=1, description="Normalized output photograph width in pixels.")
    height: int = Field(ge=1, description="Normalized output photograph height in pixels.")
    content_type: Literal["image/jpeg"] = Field(
        default="image/jpeg",
        description="Normalized stored image MIME type.",
    )
    size_bytes: int = Field(ge=1, description="Normalized stored image byte size.")
    updated_at: datetime = Field(description="Room timestamp after committing image reference (UTC).")


class RoomImageUrlResponse(BaseModel):
    """Short-lived signed preview URL response for an authorized room photograph."""

    model_config = ConfigDict(frozen=True)

    room_id: UUID = Field(description="Verified room UUID.")
    image_url: str = Field(
        description="Short-lived bearer-style signed URL for private room preview.",
    )
    expires_in: int = Field(
        ge=1,
        description="Signed URL validity duration in seconds.",
    )
