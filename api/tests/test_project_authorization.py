"""Cross-user project authorization, IDOR resistance, anonymous rejection, and isolation tests."""

import asyncio
import json
import unittest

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
from tests.project_fixtures import MockProjectsSupabaseBackend


class ProjectAuthorizationTests(unittest.TestCase):
    """Verifies strict caller isolation across User A, User B, and anonymous requests."""

    def setUp(self) -> None:
        self.keypair = EphemeralEcKeypair("authz-kid-1")
        self.backend = MockProjectsSupabaseBackend(self.keypair)
        self.token_a = self.keypair.issue_token(sub=USER_A_ID)
        self.token_b = self.keypair.issue_token(sub=USER_B_ID)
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
        self.app.state.jwt_verifier = SupabaseJwtVerifier(
            self.settings,
            http_client=self.mock_http,
        )

    def tearDown(self) -> None:
        asyncio.run(self.mock_http.aclose())

    def test_anonymous_visitors_rejected_on_all_project_endpoints(self) -> None:
        proj = self.backend.seed_project(user_id=USER_A_ID, title="Protected")
        pid = proj["id"]
        endpoints = [
            ("POST", "/api/v1/projects", {"title": "Anon"}),
            ("GET", "/api/v1/projects", None),
            ("GET", f"/api/v1/projects/{pid}", None),
            ("PATCH", f"/api/v1/projects/{pid}", {"title": "Tamper"}),
            ("POST", f"/api/v1/projects/{pid}/archive", None),
            ("POST", f"/api/v1/projects/{pid}/restore", None),
            ("DELETE", f"/api/v1/projects/{pid}", None),
        ]
        for method, path, body in endpoints:
            with self.subTest(method=method, path=path):
                raw = json.dumps(body).encode("utf-8") if body is not None else b""
                headers = [("Content-Type", "application/json")] if body is not None else []
                status_code, resp_headers, raw_body = asyncio.run(
                    invoke_asgi(self.app, method, path, headers=headers, body=raw)
                )
                self.assertEqual(status_code, 401)
                self.assertEqual(resp_headers.get("www-authenticate"), "Bearer")
                self.assertEqual(
                    json.loads(raw_body.decode("utf-8"))["error"]["code"],
                    "auth_required",
                )

    def test_user_b_cannot_read_modify_archive_restore_or_delete_user_a_projects(self) -> None:
        proj_a = self.backend.seed_project(
            user_id=USER_A_ID,
            title="User A Private Home",
            status="active",
        )
        proj_a_arch = self.backend.seed_project(
            user_id=USER_A_ID,
            title="User A Archived Home",
            status="archived",
        )
        proj_b = self.backend.seed_project(
            user_id=USER_B_ID,
            title="User B Own Home",
            status="draft",
        )

        # List pagination and totals include ONLY caller's own records
        st_b_list, _, raw_b_list = asyncio.run(
            invoke_asgi(
                self.app,
                "GET",
                "/api/v1/projects",
                headers=[("Authorization", f"Bearer {self.token_b}")],
            )
        )
        self.assertEqual(st_b_list, 200)
        b_list = json.loads(raw_b_list.decode("utf-8"))
        self.assertEqual([item["id"] for item in b_list["items"]], [proj_b["id"]])
        self.assertEqual(b_list["pagination"]["total"], 1)

        # User B receives 404 project_not_found (non-enumerating) across every single-project route
        forbidden_actions = [
            ("GET", f"/api/v1/projects/{proj_a['id']}", None),
            ("PATCH", f"/api/v1/projects/{proj_a['id']}", {"title": "Hijacked"}),
            ("POST", f"/api/v1/projects/{proj_a['id']}/archive", None),
            ("POST", f"/api/v1/projects/{proj_a_arch['id']}/restore", None),
            ("DELETE", f"/api/v1/projects/{proj_a['id']}", None),
        ]
        for method, path, body in forbidden_actions:
            with self.subTest(method=method, path=path):
                headers = [("Authorization", f"Bearer {self.token_b}")]
                raw = b""
                if body is not None:
                    headers.append(("Content-Type", "application/json"))
                    raw = json.dumps(body).encode("utf-8")
                st, _, err_raw = asyncio.run(
                    invoke_asgi(self.app, method, path, headers=headers, body=raw)
                )
                self.assertEqual(st, 404)
                self.assertEqual(
                    json.loads(err_raw.decode("utf-8"))["error"]["code"],
                    "project_not_found",
                )

        # Verify User A's records stayed intact
        self.assertEqual(self.backend.projects[proj_a["id"]]["title"], "User A Private Home")
        self.assertEqual(self.backend.projects[proj_a["id"]]["status"], "active")
        self.assertEqual(self.backend.projects[proj_a_arch["id"]]["status"], "archived")

        # User B cannot spoof user_id on POST or PATCH
        st_spoof, _, _ = asyncio.run(
            invoke_asgi(
                self.app,
                "POST",
                "/api/v1/projects",
                headers=[
                    ("Authorization", f"Bearer {self.token_b}"),
                    ("Content-Type", "application/json"),
                ],
                body=json.dumps({"title": "Spoofed", "user_id": USER_A_ID}).encode("utf-8"),
            )
        )
        self.assertEqual(st_spoof, 422)

    def test_concurrent_user_a_and_user_b_requests_stay_isolated(self) -> None:
        proj_a = self.backend.seed_project(user_id=USER_A_ID, title="A-Only Project")
        proj_b = self.backend.seed_project(user_id=USER_B_ID, title="B-Only Project")

        async def run_concurrent_reads():
            tasks = []
            for idx in range(16):
                if idx % 2 == 0:
                    tasks.append(
                        invoke_asgi(
                            self.app,
                            "GET",
                            f"/api/v1/projects/{proj_a['id']}",
                            headers=[("Authorization", f"Bearer {self.token_a}")],
                        )
                    )
                else:
                    tasks.append(
                        invoke_asgi(
                            self.app,
                            "GET",
                            f"/api/v1/projects/{proj_b['id']}",
                            headers=[("Authorization", f"Bearer {self.token_b}")],
                        )
                    )
            return await asyncio.gather(*tasks)

        results = asyncio.run(run_concurrent_reads())
        for idx, (st, _, raw) in enumerate(results):
            self.assertEqual(st, 200)
            body = json.loads(raw.decode("utf-8"))
            if idx % 2 == 0:
                self.assertEqual(body["user_id"], USER_A_ID)
                self.assertEqual(body["id"], proj_a["id"])
            else:
                self.assertEqual(body["user_id"], USER_B_ID)
                self.assertEqual(body["id"], proj_b["id"])


if __name__ == "__main__":
    unittest.main()
