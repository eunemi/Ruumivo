"""FastAPI dependency providers for authentication and request-scoped Supabase access."""

from app.dependencies.auth import bearer_scheme, get_current_user
from app.dependencies.database import get_user_supabase_client

__all__ = [
    "bearer_scheme",
    "get_current_user",
    "get_user_supabase_client",
]
