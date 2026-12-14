"""External service integration adapters for the Ruumivo backend."""

from app.integrations.supabase import (
    create_anon_supabase_client,
    create_supabase_http_client,
    create_user_supabase_client,
    fetch_own_profile,
)

__all__ = [
    "create_anon_supabase_client",
    "create_supabase_http_client",
    "create_user_supabase_client",
    "fetch_own_profile",
]
