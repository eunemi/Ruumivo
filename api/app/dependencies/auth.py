"""FastAPI dependencies extracting and verifying Supabase Bearer JWTs per request."""

from dataclasses import dataclass
from typing import Annotated

from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.core.config import get_settings
from app.core.errors import AuthenticationError
from app.core.security import SupabaseJwtVerifier
from app.schemas.auth import AuthenticatedUser

bearer_scheme = HTTPBearer(
    scheme_name="SupabaseBearerAuth",
    bearerFormat="JWT",
    description="Supabase Auth user access token supplied as `Authorization: Bearer <jwt>`.",
    auto_error=False,
)


@dataclass(frozen=True, slots=True)
class VerifiedRequestAuth:
    """Internal per-request container holding verified identity alongside its raw bearer token."""

    user: AuthenticatedUser
    access_token: str


def _get_verifier(request: Request) -> SupabaseJwtVerifier:
    verifier = getattr(request.app.state, "jwt_verifier", None)
    if isinstance(verifier, SupabaseJwtVerifier):
        return verifier

    app_settings = getattr(request.app.state, "settings", None) or get_settings()
    http_client = getattr(request.app.state, "supabase_http_client", None)
    created = SupabaseJwtVerifier(app_settings, http_client=http_client)
    request.app.state.jwt_verifier = created
    return created


async def resolve_verified_auth(
    request: Request,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer_scheme)],
) -> VerifiedRequestAuth:
    """Extracts Bearer token strictly from Authorization header and verifies Supabase claims."""
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise AuthenticationError(
            code="auth_required",
            message="Authentication credentials were not provided.",
        )

    token = credentials.credentials.strip()
    if not token:
        raise AuthenticationError(
            code="auth_required",
            message="Authentication credentials were not provided.",
        )

    verifier = _get_verifier(request)
    user = await verifier.verify_access_token(token)
    return VerifiedRequestAuth(user=user, access_token=token)


async def get_current_user(
    verified: Annotated[VerifiedRequestAuth, Depends(resolve_verified_auth)],
) -> AuthenticatedUser:
    """Returns the verified AuthenticatedUser model without exposing raw tokens."""
    return verified.user
