"""FastAPI dependency providing per-request, RLS-scoped Supabase database access."""

from typing import Annotated

from fastapi import Depends, Request
from supabase import AsyncClient

from app.core.config import get_settings
from app.dependencies.auth import VerifiedRequestAuth, resolve_verified_auth
from app.integrations.supabase import create_user_supabase_client


async def get_user_supabase_client(
    request: Request,
    verified: Annotated[VerifiedRequestAuth, Depends(resolve_verified_auth)],
) -> AsyncClient:
    """Builds a fresh per-request Supabase AsyncClient executing under verified user RLS."""
    app_settings = getattr(request.app.state, "settings", None) or get_settings()
    http_client = getattr(request.app.state, "supabase_http_client", None)
    return await create_user_supabase_client(
        app_settings,
        verified.access_token,
        http_client=http_client,
    )
