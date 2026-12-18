"""Fail-closed administrative authorization guard (no client metadata/email RBAC)."""

from __future__ import annotations

from typing import Annotated

from fastapi import Depends

from app.core.errors import AdminAuthorizationNotConfiguredError
from app.dependencies.auth import get_current_user
from app.schemas.auth import AuthenticatedUser


async def require_ai_admin(
    _current_user: Annotated[AuthenticatedUser, Depends(get_current_user)],
) -> AuthenticatedUser:
    """Strictly denies admin endpoints until a verified server-side RBAC role system is approved.

    Never inspects user-editable profile fields, email addresses, or client-supplied role claims.
    """
    raise AdminAuthorizationNotConfiguredError()
