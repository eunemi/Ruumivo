"""Deterministic tests for user-scoped Supabase client creation and RLS query behavior."""

import asyncio
import unittest
from uuid import UUID

import httpx

from app.core.config import get_settings
from app.core.errors import AuthenticationError, DatabaseServiceUnavailableError
from app.integrations.supabase import create_user_supabase_client, fetch_own_profile
from tests.jwt_fixtures import (
    TEST_PUBLISHABLE_KEY,
    TEST_SUPABASE_URL,
    USER_A_ID,
    USER_B_ID,
    EphemeralEcKeypair,
    make_jwks_async_client,
)


class SupabaseIntegrationTests(unittest.TestCase):
    """Verifies per-user authorization headers, disabled persistence, and PostgREST error mapping."""

    def setUp(self) -> None:
        self.keypair = EphemeralEcKeypair("db-kid-1")
        self.settings = get_settings(
            env_file=None,
            app_env="testing",
            supabase_url=TEST_SUPABASE_URL,
            supabase_publishable_key=TEST_PUBLISHABLE_KEY,
        )

    def test_user_scoped_client_forwards_user_bearer_token_without_mutating_shared_http(self) -> None:
        token_a = self.keypair.issue_token(sub=USER_A_ID)
        recorded_headers: list[dict[str, str]] = []

        async def postgrest_handler(request: httpx.Request) -> httpx.Response:
            headers = {k.lower(): v for k, v in request.headers.items()}
            recorded_headers.append(headers)
            eq_id = request.url.params.get("id", "")
            if headers.get("authorization") == f"Bearer {token_a}" and eq_id == f"eq.{USER_A_ID}":
                return httpx.Response(
                    200,
                    json=[
                        {
                            "id": USER_A_ID,
                            "full_name": "Arya",
                            "avatar_path": None,
                            "preferred_currency": "INR",
                            "preferred_locale": "en-IN",
                            "created_at": "2026-12-10T00:00:00Z",
                            "updated_at": "2026-12-10T00:00:00Z",
                        }
                    ],
                )
            # Simulated PostgreSQL RLS filtering out other user's rows cleanly (empty list)
            return httpx.Response(200, json=[])

        http_client = make_jwks_async_client(postgrest_handler)

        async def run_scenario():
            client = await create_user_supabase_client(
                self.settings,
                token_a,
                http_client=http_client,
            )
            self.assertFalse(client.options.auto_refresh_token)
            self.assertFalse(client.options.persist_session)
            own = await fetch_own_profile(client, UUID(USER_A_ID))
            other = await fetch_own_profile(client, UUID(USER_B_ID))
            return own, other

        try:
            own_profile, other_profile = asyncio.run(run_scenario())
        finally:
            asyncio.run(http_client.aclose())

        self.assertIsNotNone(own_profile)
        self.assertEqual(own_profile["id"], USER_A_ID)
        self.assertIsNone(other_profile)
        self.assertEqual(len(recorded_headers), 2)
        for req_headers in recorded_headers:
            self.assertEqual(req_headers.get("apikey"), TEST_PUBLISHABLE_KEY)
            self.assertEqual(req_headers.get("authorization"), f"Bearer {token_a}")
        self.assertNotIn("authorization", http_client.headers)
        self.assertNotIn("apikey", http_client.headers)

    def test_postgrest_auth_and_transport_failures_map_safely(self) -> None:
        token_a = self.keypair.issue_token(sub=USER_A_ID)

        async def invalid_jwt_db_handler(_request: httpx.Request) -> httpx.Response:
            return httpx.Response(401, json={"code": "PGRST301", "message": "JWT expired"})

        c1 = make_jwks_async_client(invalid_jwt_db_handler)
        try:
            client = asyncio.run(create_user_supabase_client(self.settings, token_a, http_client=c1))
            with self.assertRaises(AuthenticationError):
                asyncio.run(fetch_own_profile(client, UUID(USER_A_ID)))
        finally:
            asyncio.run(c1.aclose())

        async def timeout_db_handler(request: httpx.Request) -> httpx.Response:
            raise httpx.ReadTimeout("timeout", request=request)

        c2 = make_jwks_async_client(timeout_db_handler)
        try:
            client2 = asyncio.run(create_user_supabase_client(self.settings, token_a, http_client=c2))
            with self.assertRaises(DatabaseServiceUnavailableError) as ctx:
                asyncio.run(fetch_own_profile(client2, UUID(USER_A_ID)))
            self.assertEqual(ctx.exception.code, "database_service_unavailable")
        finally:
            asyncio.run(c2.aclose())


if __name__ == "__main__":
    unittest.main()
