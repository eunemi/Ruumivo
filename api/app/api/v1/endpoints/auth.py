"""Protected authentication identity endpoint verifying incoming Supabase sessions."""

from typing import Annotated

from fastapi import APIRouter, Depends, Response, status

from app.core.errors import ErrorResponse
from app.dependencies.auth import get_current_user
from app.schemas.auth import AuthenticatedUser, AuthMeResponse

router = APIRouter(prefix="/auth", tags=["auth"])


@router.get(
    "/me",
    response_model=AuthMeResponse,
    status_code=status.HTTP_200_OK,
    summary="Verify current authenticated identity",
    description=(
        "Verifies the caller's Supabase Bearer JWT and returns minimal verified identity "
        "claims without forwarding secrets or reading mutable client identity headers."
    ),
    responses={
        status.HTTP_401_UNAUTHORIZED: {
            "model": ErrorResponse,
            "description": "Missing, malformed, invalid, or expired Bearer access token.",
        },
        status.HTTP_403_FORBIDDEN: {
            "model": ErrorResponse,
            "description": "Verified token does not hold an authenticated user role.",
        },
        status.HTTP_503_SERVICE_UNAVAILABLE: {
            "model": ErrorResponse,
            "description": "Authentication configuration or upstream verification unavailable.",
        },
    },
)
async def get_authenticated_me(
    response: Response,
    current_user: Annotated[AuthenticatedUser, Depends(get_current_user)],
) -> AuthMeResponse:
    """Returns minimal verified user identity derived strictly from validated JWT claims."""
    response.headers["Cache-Control"] = "private, no-store"
    response.headers["Pragma"] = "no-cache"
    return AuthMeResponse(user_id=current_user.user_id, role=current_user.role)
