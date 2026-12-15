"""Request-isolated async Supabase client factories and RLS-scoped query helpers."""

from typing import Any
from uuid import UUID

import httpx
from postgrest.exceptions import APIError as PostgrestAPIError
from supabase import AsyncClient, AsyncClientOptions

from app.core.config import Settings
from app.core.errors import (
    AuthenticationError,
    AuthServiceUnavailableError,
    DatabaseServiceUnavailableError,
    StorageServiceUnavailableError,
)
from app.core.logging import get_logger

_logger = get_logger()


def create_supabase_http_client(settings: Settings) -> httpx.AsyncClient:
    """Creates a clean, headerless async HTTP client pool for outbound Supabase calls."""
    return httpx.AsyncClient(
        timeout=httpx.Timeout(settings.supabase_http_timeout_seconds),
        follow_redirects=False,
        http2=True,
    )


def _require_supabase_config(settings: Settings) -> tuple[str, str]:
    """Ensures Supabase URL and publishable/anon key exist without exposing service_role."""
    if not settings.is_supabase_configured or not settings.supabase_url or not settings.supabase_publishable_key:
        raise AuthServiceUnavailableError(
            message="Supabase authentication is not configured on the backend."
        )
    return settings.supabase_url, settings.supabase_publishable_key


async def create_anon_supabase_client(
    settings: Settings,
    *,
    http_client: httpx.AsyncClient | None = None,
) -> AsyncClient:
    """Creates a stateless Supabase Auth client using only the configured publishable/anon key.

    Used strictly for Auth-server fallback verification (get_user) when enabled, never for
    global shared session storage or service-role bypasses.
    """
    supabase_url, publishable_key = _require_supabase_config(settings)
    options = AsyncClientOptions(
        auto_refresh_token=False,
        persist_session=False,
        httpx_client=http_client,
        postgrest_client_timeout=settings.supabase_http_timeout_seconds,
        postgrest_client_retry=False,
    )
    return await AsyncClient.create(supabase_url, publishable_key, options=options)


async def create_user_supabase_client(
    settings: Settings,
    access_token: str,
    *,
    http_client: httpx.AsyncClient | None = None,
) -> AsyncClient:
    """Creates an isolated per-request Supabase AsyncClient scoped by the user's Bearer JWT.

    PostgreSQL Row Level Security evaluates auth.uid() against the forwarded access token;
    auto-refresh and persistence are disabled so credentials never bleed across requests.
    """
    supabase_url, publishable_key = _require_supabase_config(settings)
    if not access_token or any(ch.isspace() for ch in access_token):
        raise AuthenticationError(
            code="invalid_access_token",
            message="Invalid authentication credentials.",
        )

    options = AsyncClientOptions(
        auto_refresh_token=False,
        persist_session=False,
        headers={"Authorization": f"Bearer {access_token}"},
        httpx_client=http_client,
        postgrest_client_timeout=settings.supabase_http_timeout_seconds,
        postgrest_client_retry=False,
    )
    return await AsyncClient.create(supabase_url, publishable_key, options=options)


async def create_storage_admin_supabase_client(
    settings: Settings,
    *,
    http_client: httpx.AsyncClient | None = None,
) -> AsyncClient:
    """Creates an isolated server-only Supabase AsyncClient for trusted room image storage/CAS ops.

    Must ONLY be invoked after caller JWT authentication and RLS project/room ownership checks pass.
    Never used for general user reads/writes or exposed to browser clients.
    """
    if not settings.is_storage_admin_configured or not settings.supabase_url or not settings.supabase_secret_key:
        raise StorageServiceUnavailableError(
            message="Room photograph storage service is not configured."
        )
    options = AsyncClientOptions(
        auto_refresh_token=False,
        persist_session=False,
        httpx_client=http_client,
        postgrest_client_timeout=settings.supabase_http_timeout_seconds,
        postgrest_client_retry=False,
    )
    return await AsyncClient.create(settings.supabase_url, settings.supabase_secret_key, options=options)


async def fetch_own_profile(
    client: AsyncClient,
    user_id: UUID,
) -> dict[str, Any] | None:
    """Fetches only permitted public.profiles columns under active RLS for user_id."""
    try:
        response = await (
            client.table("profiles")
            .select(
                "id, full_name, avatar_path, preferred_currency, preferred_locale, created_at, updated_at"
            )
            .eq("id", str(user_id))
            .maybe_single()
            .execute()
        )
    except PostgrestAPIError as exc:
        if str(exc.code) in {"PGRST301", "PGRST302", "42501"}:
            raise AuthenticationError(
                code="invalid_access_token",
                message="Database authorization could not verify the user token.",
            ) from exc
        _logger.error("Supabase PostgREST query failed cleanly (code=%s)", exc.code or "unknown")
        raise DatabaseServiceUnavailableError() from exc
    except (httpx.TimeoutException, httpx.RequestError) as exc:
        _logger.error("Supabase PostgREST transport failure (%s)", type(exc).__name__)
        raise DatabaseServiceUnavailableError() from exc

    data = response.data if response is not None else None
    return data if isinstance(data, dict) else None
