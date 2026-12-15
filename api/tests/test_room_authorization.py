"""Authorization, authentication, and cross-tenant/cross-project isolation tests for Room APIs."""

import asyncio
import json
import unittest
import uuid

from app.core.config import get_settings
from app.core.security import SupabaseJwtVerifier
from app.main import create_application
from tests.asgi_helpers import invoke_asgi
from tests.jwt_fixtures import (
    TEST_PUBLISHABLE_KEY,
    TEST_SUPABASE_URL,
    USER_A_ID,
    USER_B_ID,
    EphemeralEcKeypair,
    make_jwks_async_client,
)
from tests.room_fixtures import MockRoomsSupabaseBackend


class RoomAuthorizationAndIsolationTests(unittest.TestCase):
    """Enforces 401/403 authentication and 404 cross-tenant/cross-project isolation."""

    def setUp(self) -> None:
        self.keypair = EphemeralEcKeypair("room-auth-kid")
        self.backend = MockRoomsSupabaseBackend(self.keypair)
        self.token_a = self.keypair.issue_token(sub=USER_A_ID)
        self.token_b = self.keypair.issue_token(sub=USER_B_ID)
        self.anon_token = self.keypair.issue_token(sub=USER_A_ID, role="anon")
        self.custom_role_token = self.keypair.issue_token(sub=USER_A_ID, role="viewer")
        self.expired_token = self.keypair.issue_token(sub=USER_A_ID, exp_offset=-60)

        self.proj_a1 = self.backend.seed_project(user_id=USER_A_ID, title="User A Project 1", status="active")
        self.proj_a2 = self.backend.seed_project(user_id=USER_A_ID, title="User A Project 2", status="active")
        self.room_a1 = self.backend.seed_room(project_id=self.proj_a1["id"], name="User A Living Room")

        self.settings = get_settings(
            env_file=None,
            app_env="testing",
            supabase_url=TEST_SUPABASE_URL,
            supabase_publishable_key=TEST_PUBLISHABLE_KEY,
        )
        self.app = create_application(self.settings)
        self.mock_http = make_jwks_async_client(self.backend.handle_request)
        asyncio.run(self.app.state.supabase_http_client.aclose())
        self.app.state.supabase_http_client = self.mock_http
        self.app.state.jwt_verifier = SupabaseJwtVerifier(self.settings, http_client=self.mock_http)

    def tearDown(self) -> None:
        asyncio.run(self.mock_http.aclose())

    def _call(
        self,
        method: str,
        path: str,
        *,
        token: str | None = None,
        body: dict[str, object] | None = None,
    ) -> tuple[int, dict[str, str], bytes]:
        headers: list[tuple[str, str]] = []
        if token is not None:
            headers.append(("Authorization", f"Bearer {token}"))
        raw_body = b""
        if body is not None:
            headers.append(("Content-Type", "application/json"))
            raw_body = json.dumps(body).encode("utf-8")
        return asyncio.run(
            invoke_asgi(
                self.app,
                method,
                path,
                headers=headers,
                body=raw_body,
            )
        )

    def test_anonymous_and_invalid_tokens_rejected_across_all_room_endpoints(self) -> None:
        endpoints = [
            ("POST", f"/api/v1/projects/{self.proj_a1['id']}/rooms", {"name": "New", "room_type": "bedroom"}),
            ("GET", f"/api/v1/projects/{self.proj_a1['id']}/rooms", None),
            ("GET", f"/api/v1/projects/{self.proj_a1['id']}/rooms/{self.room_a1['id']}", None),
            ("PATCH", f"/api/v1/projects/{self.proj_a1['id']}/rooms/{self.room_a1['id']}", {"name": "X"}),
            ("DELETE", f"/api/v1/projects/{self.proj_a1['id']}/rooms/{self.room_a1['id']}", None),
        ]

        for method, path, body in endpoints:
            code_missing, _, _ = self._call(method, path, body=body)
            self.assertEqual(code_missing, 401, msg=f"Missing token failed on {method} {path}")

            code_bad, _, _ = self._call(method, path, token="not-a-jwt", body=body)
            self.assertEqual(code_bad, 401, msg=f"Bad JWT failed on {method} {path}")

            code_expired, _, _ = self._call(method, path, token=self.expired_token, body=body)
            self.assertEqual(code_expired, 401, msg=f"Expired JWT failed on {method} {path}")

            code_anon, _, _ = self._call(method, path, token=self.anon_token, body=body)
            self.assertEqual(code_anon, 401, msg=f"Anon token failed on {method} {path}")

            code_custom, _, _ = self._call(method, path, token=self.custom_role_token, body=body)
            self.assertEqual(code_custom, 403, msg=f"Non-authenticated role failed on {method} {path}")

    def test_cross_user_isolation_returns_404_across_all_endpoints(self) -> None:
        endpoints = [
            ("POST", f"/api/v1/projects/{self.proj_a1['id']}/rooms", {"name": "Hijack", "room_type": "bedroom"}),
            ("GET", f"/api/v1/projects/{self.proj_a1['id']}/rooms", None),
            ("GET", f"/api/v1/projects/{self.proj_a1['id']}/rooms/{self.room_a1['id']}", None),
            ("PATCH", f"/api/v1/projects/{self.proj_a1['id']}/rooms/{self.room_a1['id']}", {"name": "Hijack"}),
            ("DELETE", f"/api/v1/projects/{self.proj_a1['id']}/rooms/{self.room_a1['id']}", None),
        ]

        for method, path, body in endpoints:
            code, _, raw = self._call(method, path, token=self.token_b, body=body)
            self.assertEqual(code, 404, msg=f"Cross-user check failed on {method} {path}")
            self.assertEqual(json.loads(raw.decode("utf-8"))["error"]["code"], "project_not_found")
            self.assertNotIn("User A Living Room", raw.decode("utf-8"))

        # Original User A record must remain intact
        self.assertEqual(self.backend.rooms[self.room_a1["id"]]["name"], "User A Living Room")

    def test_cross_project_room_access_same_user_returns_404(self) -> None:
        # proj_a2 is owned by User A, but room_a1 belongs to proj_a1.
        for method, body in (
            ("GET", None),
            ("PATCH", {"name": "Cross Project Update"}),
            ("DELETE", None),
        ):
            code, _, raw = self._call(
                method,
                f"/api/v1/projects/{self.proj_a2['id']}/rooms/{self.room_a1['id']}",
                token=self.token_a,
                body=body,
            )
            self.assertEqual(code, 404, msg=f"Cross-project isolation failed for {method}")
            self.assertEqual(json.loads(raw.decode("utf-8"))["error"]["code"], "room_not_found")

        # Unknown project UUID or unknown room UUID also return 404
        missing_code_proj, _, _ = self._call(
            "GET",
            f"/api/v1/projects/{uuid.uuid4()}/rooms",
            token=self.token_a,
        )
        self.assertEqual(missing_code_proj, 404)

        missing_code_room, _, _ = self._call(
            "GET",
            f"/api/v1/projects/{self.proj_a1['id']}/rooms/{uuid.uuid4()}",
            token=self.token_a,
        )
        self.assertEqual(missing_code_room, 404)
