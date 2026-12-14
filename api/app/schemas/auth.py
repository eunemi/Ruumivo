"""Typed Pydantic identity models derived strictly from verified Supabase JWT claims."""

from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class AuthenticatedUser(BaseModel):
    """Minimal verified request identity without tokens, secrets, or unverified metadata."""

    model_config = ConfigDict(frozen=True)

    user_id: UUID = Field(description="Verified Supabase auth.users UUID (`sub` claim).")
    role: str = Field(min_length=1, max_length=64, description="Verified Supabase JWT role.")
    session_id: UUID | None = Field(
        default=None,
        description="Verified Supabase Auth session UUID (`session_id` claim) if present.",
    )


class AuthMeResponse(BaseModel):
    """Publicly safe identity summary returned by GET /api/v1/auth/me."""

    model_config = ConfigDict(frozen=True)

    user_id: UUID = Field(description="Authenticated user's UUID.")
    role: str = Field(description="Authenticated user's verified Supabase role.")
