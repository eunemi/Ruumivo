"""Concurrent cross-user request isolation tests verifying zero auth/RLS bleed."""

import asyncio
import json
from typing import Annotated
import unittest

from fastapi import Depends
import httpx
from supabase import AsyncClient

from app.core.config import get_settings
from app.core.security import SupabaseJwtVerifier
from app.dependencies.auth import get_current_user
from app.dependencies.database import get_user_supabase_client
from app.integrations.supabase import fetch_own_profile
from app.main import create_application
from app.schemas.auth import AuthenticatedUser
from tests.asgi_helpers import invoke_asgi
from tests.jwt_fixtures import (
    TEST_PUBLISHABLE_KEY,
    TEST_SUPABASE_URL,
    USER_A_ID,
    USER_B_ID,
    EphemeralEcKeypair,
    make_jwks_async_client,
)


class RequestIsolationTests(unittest.TestCase):
    """Runs simultaneous requests for User A and User B and proves strict state separation."""

    def setUp(self) -> None:
        self.keypair = EphemeralEcKeypair("iso-kid-1")
        self.token_a = self.keypair.issue_token(sub=USER_A_ID)
        self.token_b = self.keypair.issue_token(sub=USER_B_ID)
        self.observed_db_auth: list[tuple[str, str]] = []

        self.settings = get_settings(
            env_file=None,
            app_env="testing",
            supabase_url=TEST_SUPABASE_URL,
            supabase_publishable_key=TEST_PUBLISHABLE_KEY,
        )
        self.app = create_application(self.settings)

        async def mock_handler(request: httpx.Request) -> httpx.Response:
            if request.url.path.endswith("/.well-known/jwks.json"):
                return httpx.Response(200, json={"keys": [self.keypair.to_jwk()]})

            if request.url.path.endswith("/rest/v1/profiles"):
                auth_header = request.headers.get("authorization", "")
                eq_id = request.url.params.get("id", "")
                self.observed_db_auth.append((auth_header, eq_id))
                # Yield deliberately mid-request to expose any shared mutable state bugs.
                await asyncio.sleep(0)

                if auth_header == f"Bearer {self.token_a}" and eq_id == f"eq.{USER_A_ID}":
                    return httpx.Response(200, json=[{"id": USER_A_ID, "full_name": "User A"}])
                if auth_header == f"Bearer {self.token_b}" and eq_id == f"eq.{USER_B_ID}":
                    return httpx.Response(200, json=[{"id": USER_B_ID, "full_name": "User B"}])
                return httpx.Response(200, json=[])

            return httpx.Response(404)

        self.mock_http = make_jwks_async_client(mock_handler)
        asyncio.run(self.app.state.supabase_http_client.aclose())
        self.app.state.supabase_http_client = self.mock_http
        self.app.state.jwt_verifier = SupabaseJwtVerifier(
            self.settings,
            http_client=self.mock_http,
        )

        # Ephemeral test-only route exercising get_current_user + get_user_supabase_client together.
        @self.app.get("/_test/isolated-profile")
        async def _isolated_profile(
            user: Annotated[AuthenticatedUser, Depends(get_current_user)],
            client: Annotated[AsyncClient, Depends(get_user_supabase_client)],
        ) -> dict[str, str | None]:
            profile = await fetch_own_profile(client, user.user_id)
            return {
                "auth_user_id": str(user.user_id),
                "profile_id": profile["id"] if profile else None,
                "full_name": profile["full_name"] if profile else None,
            }

    def tearDown(self) -> None:
        asyncio.run(self.mock_http.aclose())

    def test_concurrent_users_maintain_isolated_identities_and_rls_clients(self) -> None:
        async def run_burst():
            tasks = []
            for idx in range(20):
                tok = self.token_a if idx % 2 == 0 else self.token_b
                tasks.append(
                    invoke_asgi(
                        self.app,
                        "GET",
                        "/api/v1/auth/me",
                        headers=[("Authorization", f"Bearer {tok}")],
                    )
                )
                tasks.append(
                    invoke_asgi(
                        self.app,
                        "GET",
                        "/_test/isolated-profile",
                        headers=[("Authorization", f"Bearer {tok}")],
                    )
                )
            return await asyncio.gather(*tasks)

        results = asyncio.run(run_burst())
        self.assertEqual(len(results), 40)

        seen_request_ids: set[str] = set()
        for pair_idx in range(20):
            expected_user = USER_A_ID if pair_idx % 2 == 0 else USER_B_ID
            expected_name = "User A" if pair_idx % 2 == 0 else "User B"

            me_status, me_headers, me_raw = results[pair_idx * 2]
            prof_status, prof_headers, prof_raw = results[pair_idx * 2 + 1]

            self.assertEqual(me_status, 200)
            self.assertEqual(prof_status, 200)
            self.assertEqual(me_headers.get("cache-control"), "private, no-store")
            seen_request_ids.add(me_headers["x-request-id"])
            seen_request_ids.add(prof_headers["x-request-id"])

            me_body = json.loads(me_raw.decode("utf-8"))
            prof_body = json.loads(prof_raw.decode("utf-8"))
            self.assertEqual(me_body["user_id"], expected_user)
            self.assertEqual(prof_body["auth_user_id"], expected_user)
            self.assertEqual(prof_body["profile_id"], expected_user)
            self.assertEqual(prof_body["full_name"], expected_name)

        self.assertEqual(len(seen_request_ids), 40)
        for auth_header, eq_id in self.observed_db_auth:
            if auth_header == f"Bearer {self.token_a}":
                self.assertEqual(eq_id, f"eq.{USER_A_ID}")
            else:
                self.assertEqual(auth_header, f"Bearer {self.token_b}")
                self.assertEqual(eq_id, f"eq.{USER_B_ID}")


if __name__ == "__main__":
    unittest.main()
