"""Typed Pydantic schemas for room management requests, query filters, and responses."""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal, InvalidOperation
from typing import Annotated, Any, Literal
from uuid import UUID

from pydantic import (
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    field_validator,
    model_validator,
)

from app.schemas.projects import ProjectPagination, SortOrder

RoomType = Literal[
    "living_room",
    "bedroom",
    "kitchen",
    "dining_room",
    "home_office",
    "bathroom",
    "balcony",
    "other",
]
SupportedCurrency = Literal["INR", "USD", "EUR", "GBP", "AED", "SGD"]
RoomSortField = Literal["updated_at", "created_at", "name"]

ROOM_TYPES: tuple[RoomType, ...] = (
    "living_room",
    "bedroom",
    "kitchen",
    "dining_room",
    "home_office",
    "bathroom",
    "balcony",
    "other",
)
SUPPORTED_CURRENCIES: tuple[SupportedCurrency, ...] = (
    "INR",
    "USD",
    "EUR",
    "GBP",
    "AED",
    "SGD",
)

ROOM_NAME_MAX_LENGTH = 120
ROOM_DESIGN_NOTES_MAX_LENGTH = 2000
MAX_BUDGET_AMOUNT = Decimal("9999999999.99")
_BUDGET_QUANTIZER = Decimal("0.01")


def _validate_room_name(value: Any) -> str:
    if not isinstance(value, str):
        raise ValueError("Room name must be a string.")
    if "\x00" in value:
        raise ValueError("Room name contains invalid control characters.")
    trimmed = value.strip()
    if not trimmed:
        raise ValueError("Room name must not be blank.")
    if len(trimmed) > ROOM_NAME_MAX_LENGTH:
        raise ValueError(f"Room name must not exceed {ROOM_NAME_MAX_LENGTH} characters.")
    return trimmed


def _validate_design_notes(value: Any) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise ValueError("Design notes must be a string.")
    if "\x00" in value:
        raise ValueError("Design notes contain invalid control characters.")
    trimmed = value.strip()
    if not trimmed:
        return None
    if len(trimmed) > ROOM_DESIGN_NOTES_MAX_LENGTH:
        raise ValueError(
            f"Design notes must not exceed {ROOM_DESIGN_NOTES_MAX_LENGTH} characters."
        )
    return trimmed


def _validate_budget_decimal(value: Any) -> Decimal | None:
    if value is None:
        return None
    if isinstance(value, bool):
        raise ValueError("Budget values must be numeric amounts, not booleans.")

    try:
        if isinstance(value, Decimal):
            parsed = value
        elif isinstance(value, int):
            parsed = Decimal(value)
        elif isinstance(value, float):
            parsed = Decimal(str(value))
        elif isinstance(value, str):
            raw = value.strip()
            if not raw:
                raise ValueError("Budget values must not be blank.")
            parsed = Decimal(raw)
        else:
            raise ValueError("Budget values must be valid decimal amounts.")
    except (InvalidOperation, ValueError) as exc:
        raise ValueError("Budget values must be valid finite decimal numbers.") from exc

    if not parsed.is_finite():
        raise ValueError("Budget values must be finite numbers.")
    if parsed < Decimal("0"):
        raise ValueError("Budget values must be greater than or equal to 0.")
    if parsed > MAX_BUDGET_AMOUNT:
        raise ValueError(
            f"Budget values must not exceed {MAX_BUDGET_AMOUNT}."
        )

    quantized = parsed.quantize(_BUDGET_QUANTIZER)
    if quantized != parsed:
        raise ValueError("Budget values support at most 2 decimal places.")
    return quantized


RoomNameField = Annotated[str, BeforeValidator(_validate_room_name)]
RoomDesignNotesField = Annotated[str | None, BeforeValidator(_validate_design_notes)]
RoomBudgetField = Annotated[Decimal | None, BeforeValidator(_validate_budget_decimal)]


class RoomCreate(BaseModel):
    """Request payload for creating a room under an owned non-archived project."""

    model_config = ConfigDict(extra="forbid")

    name: RoomNameField = Field(
        description="Room display name (trimmed to 1-120 characters).",
    )
    room_type: RoomType = Field(
        description="Categorized room type matching public.rooms constraints.",
    )
    preferred_style_id: UUID | None = Field(
        default=None,
        description="Optional active interior style UUID.",
    )
    budget_min: RoomBudgetField = Field(
        default=None,
        description="Optional non-negative minimum budget in NUMERIC(12, 2).",
    )
    budget_max: RoomBudgetField = Field(
        default=None,
        description="Optional non-negative maximum budget in NUMERIC(12, 2).",
    )
    currency: SupportedCurrency = Field(
        default="INR",
        description="ISO currency code for room budget values.",
    )
    design_notes: RoomDesignNotesField = Field(
        default=None,
        description="Optional user notes describing room goals (<= 2000 characters).",
    )

    @model_validator(mode="after")
    def validate_budget_range(self) -> RoomCreate:
        if (
            self.budget_min is not None
            and self.budget_max is not None
            and self.budget_max < self.budget_min
        ):
            raise ValueError("budget_max must be greater than or equal to budget_min.")
        return self


class RoomUpdate(BaseModel):
    """Request payload for partially updating an owned room."""

    model_config = ConfigDict(extra="forbid")

    name: RoomNameField | None = Field(
        default=None,
        description="Updated room name (cannot be null when provided).",
    )
    room_type: RoomType | None = Field(
        default=None,
        description="Updated room type (cannot be null when provided).",
    )
    preferred_style_id: UUID | None = Field(
        default=None,
        description="Updated active interior style UUID, or null to clear.",
    )
    budget_min: RoomBudgetField = Field(
        default=None,
        description="Updated minimum budget (NUMERIC(12, 2)), or null to clear.",
    )
    budget_max: RoomBudgetField = Field(
        default=None,
        description="Updated maximum budget (NUMERIC(12, 2)), or null to clear.",
    )
    currency: SupportedCurrency | None = Field(
        default=None,
        description="Updated supported currency code (cannot be null when provided).",
    )
    design_notes: RoomDesignNotesField = Field(
        default=None,
        description="Updated design notes (<= 2000 characters), or null to clear.",
    )

    @field_validator("name", mode="before")
    @classmethod
    def reject_null_name(cls, value: Any) -> Any:
        if value is None:
            raise ValueError("Room name cannot be null.")
        return value

    @field_validator("room_type", mode="before")
    @classmethod
    def reject_null_room_type(cls, value: Any) -> Any:
        if value is None:
            raise ValueError("room_type cannot be null.")
        return value

    @field_validator("currency", mode="before")
    @classmethod
    def reject_null_currency(cls, value: Any) -> Any:
        if value is None:
            raise ValueError("currency cannot be null.")
        return value

    @model_validator(mode="after")
    def validate_update_payload(self) -> RoomUpdate:
        if not self.model_fields_set:
            raise ValueError("At least one updatable room field must be provided.")
        if (
            "budget_min" in self.model_fields_set
            and "budget_max" in self.model_fields_set
            and self.budget_min is not None
            and self.budget_max is not None
            and self.budget_max < self.budget_min
        ):
            raise ValueError("budget_max must be greater than or equal to budget_min.")
        return self


class RoomResponse(BaseModel):
    """Serialized room representation matching permitted public.rooms columns."""

    model_config = ConfigDict(frozen=True)

    id: UUID = Field(description="Room UUID.")
    project_id: UUID = Field(description="Parent project UUID.")
    name: str = Field(description="Room display name.")
    room_type: RoomType = Field(description="Room category.")
    original_image_path: str | None = Field(
        default=None,
        description="Private storage path of uploaded room photo when present.",
    )
    preferred_style_id: UUID | None = Field(
        default=None,
        description="Selected interior style UUID when set.",
    )
    budget_min: Decimal | None = Field(
        default=None,
        description="Optional minimum budget amount.",
    )
    budget_max: Decimal | None = Field(
        default=None,
        description="Optional maximum budget amount.",
    )
    currency: SupportedCurrency = Field(description="Room budget currency code.")
    design_notes: str | None = Field(
        default=None,
        description="Optional room design notes.",
    )
    created_at: datetime = Field(description="Room creation timestamp (UTC).")
    updated_at: datetime = Field(description="Last room update timestamp (UTC).")


class RoomListResponse(BaseModel):
    """Paginated response wrapper returned by GET /api/v1/projects/{project_id}/rooms."""

    model_config = ConfigDict(frozen=True)

    items: list[RoomResponse] = Field(description="Rooms matching current query criteria.")
    pagination: ProjectPagination = Field(
        description="Pagination counters and navigation flags.",
    )
