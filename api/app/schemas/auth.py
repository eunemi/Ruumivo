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
    email_verified: bool | None = Field(
        default=None,
        description="Verified email confirmation status derived strictly from trusted Auth claims.",
    )
    aal: str | None = Field(
        default=None,
        description="Supabase Authentication Assurance Level (`aal1`/`aal2`) when present.",
    )
    authenticated_at: int | None = Field(
        default=None,
        description="Unix timestamp from verified `auth_time` or `iat` claim for step-up checks.",
    )


class AuthMeResponse(BaseModel):
    """Publicly safe identity summary returned by GET /api/v1/auth/me."""

    model_config = ConfigDict(frozen=True)

    user_id: UUID = Field(description="Authenticated user's UUID.")
    role: str = Field(description="Authenticated user's verified Supabase role.")
