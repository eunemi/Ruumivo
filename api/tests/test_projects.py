"""Unit tests for Project creation, retrieval, listing, search, pagination, and schemas."""

import asyncio
import io
import json
import logging
import unittest

import httpx

from app.core.config import get_settings
from app.core.logging import configure_logging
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


class ProjectApiCrudAndListTests(unittest.TestCase):
    """Covers POST /projects, GET /projects, GET /projects/{id}, search/sort/pagination, and errors."""

    def setUp(self) -> None:
        self.keypair = EphemeralEcKeypair("proj-kid-1")
        self.backend = MockProjectsSupabaseBackend(self.keypair)
        self.token_a = self.keypair.issue_token(sub=USER_A_ID)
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
        configure_logging(level=logging.INFO, app_env="testing")

    def _request(
        self,
        method: str,
        path: str,
        *,
        body: dict[str, object] | None = None,
        query: str = "",
        token: str | None = None,
    ) -> tuple[int, dict[str, str], bytes]:
        headers: list[tuple[str, str]] = [("Authorization", f"Bearer {token or self.token_a}")]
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
                query_string=query,
                body=raw_body,
            )
        )

    def test_create_project_returns_201_draft_owned_by_caller_without_sensitive_logs(self) -> None:
        log_buf = io.StringIO()
        configure_logging(level=logging.INFO, app_env="production", stream=log_buf)
        secret_desc = "Private ground-floor notes with ₹50,000 limit."

        status_code, headers, raw = self._request(
            "POST",
            "/api/v1/projects",
            body={
                "title": "  My Living Room Makeover  ",
                "description": secret_desc,
            },
        )
        self.assertEqual(status_code, 201)
        self.assertEqual(headers.get("cache-control"), "private, no-store")
        payload = json.loads(raw.decode("utf-8"))
        self.assertEqual(payload["user_id"], USER_A_ID)
        self.assertEqual(payload["title"], "My Living Room Makeover")
        self.assertEqual(payload["description"], secret_desc)
        self.assertEqual(payload["status"], "draft")
        self.assertIn("id", payload)
        self.assertIn("created_at", payload)
        self.assertIn("updated_at", payload)

        log_output = log_buf.getvalue()
        self.assertNotIn(secret_desc, log_output)
        self.assertNotIn("My Living Room Makeover", log_output)
        self.assertNotIn(self.token_a, log_output)
        self.assertIn(payload["id"], log_output)

    def test_create_project_rejects_invalid_titles_descriptions_and_unexpected_fields(self) -> None:
        invalid_payloads: list[dict[str, object]] = [
            {},
            {"title": ""},
            {"title": "    "},
            {"title": "A" * 121},
            {"title": "Bad\x00Title"},
            {"title": "Valid", "description": "D" * 2001},
            {"title": "Valid", "user_id": USER_B_ID},
            {"title": "Valid", "id": USER_B_ID},
            {"title": "Valid", "status": "active"},
            {"title": "Valid", "created_at": "2026-01-01T00:00:00Z"},
            {"title": "Valid", "is_admin": True},
        ]
        for bad_body in invalid_payloads:
            with self.subTest(body=bad_body):
                status_code, _, raw = self._request("POST", "/api/v1/projects", body=bad_body)
                self.assertEqual(status_code, 422)
                err = json.loads(raw.decode("utf-8"))["error"]
                self.assertEqual(err["code"], "validation_error")

    def test_get_project_details_validates_uuid_and_returns_404_when_missing(self) -> None:
        seeded = self.backend.seed_project(user_id=USER_A_ID, title="Studio Room", status="active")

        ok_status, ok_headers, ok_raw = self._request("GET", f"/api/v1/projects/{seeded['id']}")
        self.assertEqual(ok_status, 200)
        self.assertEqual(ok_headers.get("cache-control"), "private, no-store")
        ok_body = json.loads(ok_raw.decode("utf-8"))
        self.assertEqual(set(ok_body.keys()), {"id", "user_id", "title", "description", "status", "created_at", "updated_at"})
        self.assertEqual(ok_body["title"], "Studio Room")

        bad_uuid_status, _, _ = self._request("GET", "/api/v1/projects/not-a-uuid")
        self.assertEqual(bad_uuid_status, 422)

        missing_status, _, missing_raw = self._request(
            "GET",
            "/api/v1/projects/99999999-9999-4999-8999-999999999999",
        )
        self.assertEqual(missing_status, 404)
        self.assertEqual(json.loads(missing_raw.decode("utf-8"))["error"]["code"], "project_not_found")

    def test_list_projects_handles_empty_pagination_out_of_range_filters_search_and_sort(self) -> None:
        # Empty state
        empty_status, _, empty_raw = self._request("GET", "/api/v1/projects")
        self.assertEqual(empty_status, 200)
        empty_data = json.loads(empty_raw.decode("utf-8"))
        self.assertEqual(empty_data["items"], [])
        self.assertEqual(
            empty_data["pagination"],
            {
                "page": 1,
                "limit": 20,
                "total": 0,
                "total_pages": 0,
                "has_next": False,
                "has_previous": False,
            },
        )

        # Seed multiple caller projects with special wildcard characters in title
        self.backend.seed_project(user_id=USER_A_ID, title="Beta 100% Living", status="draft")
        self.backend.seed_project(user_id=USER_A_ID, title="Alpha Room_1", status="active")
        self.backend.seed_project(user_id=USER_A_ID, title="Gamma Study", status="archived")
        self.backend.seed_project(user_id=USER_A_ID, title="Delta Kitchen", status="active")

        # Default sort updated_at desc + pagination limit=2
        p1_status, _, p1_raw = self._request("GET", "/api/v1/projects", query="page=1&limit=2")
        self.assertEqual(p1_status, 200)
        p1 = json.loads(p1_raw.decode("utf-8"))
        self.assertEqual([i["title"] for i in p1["items"]], ["Delta Kitchen", "Gamma Study"])
        self.assertEqual(
            p1["pagination"],
            {
                "page": 1,
                "limit": 2,
                "total": 4,
                "total_pages": 2,
                "has_next": True,
                "has_previous": False,
            },
        )

        # Out-of-range page beyond available total_pages returns 200 empty items with real total
        oor_status, _, oor_raw = self._request("GET", "/api/v1/projects", query="page=5&limit=2")
        self.assertEqual(oor_status, 200)
        oor = json.loads(oor_raw.decode("utf-8"))
        self.assertEqual(oor["items"], [])
        self.assertEqual(oor["pagination"]["total"], 4)
        self.assertEqual(oor["pagination"]["total_pages"], 2)
        self.assertFalse(oor["pagination"]["has_next"])
        self.assertTrue(oor["pagination"]["has_previous"])

        # Status + sort_by=title asc
        act_status, _, act_raw = self._request(
            "GET",
            "/api/v1/projects",
            query="status=active&sort_by=title&sort_order=asc",
        )
        self.assertEqual(act_status, 200)
        act = json.loads(act_raw.decode("utf-8"))
        self.assertEqual([i["title"] for i in act["items"]], ["Alpha Room_1", "Delta Kitchen"])
        self.assertEqual(act["pagination"]["total"], 2)

        # Literal wildcard escaping: '100%' only matches 'Beta 100% Living', '_' only 'Alpha Room_1'
        pct_status, _, pct_raw = self._request("GET", "/api/v1/projects", query="search=100%25")
        self.assertEqual(pct_status, 200)
        pct_items = json.loads(pct_raw.decode("utf-8"))["items"]
        self.assertEqual([i["title"] for i in pct_items], ["Beta 100% Living"])

        und_status, _, und_raw = self._request("GET", "/api/v1/projects", query="search=Room_1")
        self.assertEqual(und_status, 200)
        und_items = json.loads(und_raw.decode("utf-8"))["items"]
        self.assertEqual([i["title"] for i in und_items], ["Alpha Room_1"])

        # Query validation failures
        for bad_q in ("page=0", "limit=101", "status=generating", "sort_by=user_id", "sort_order=random"):
            with self.subTest(query=bad_q):
                st, _, _ = self._request("GET", "/api/v1/projects", query=bad_q)
                self.assertEqual(st, 422)

    def test_database_unavailable_and_missing_delete_rpc_fail_safely(self) -> None:
        seeded = self.backend.seed_project(user_id=USER_A_ID, title="Transient DB Failure")
        self.backend.force_timeout = True
        st_503, _, raw_503 = self._request("GET", "/api/v1/projects")
        self.assertEqual(st_503, 503)
        self.assertEqual(
            json.loads(raw_503.decode("utf-8"))["error"]["code"],
            "database_service_unavailable",
        )
        self.backend.force_timeout = False

        self.backend.rpc_missing = True
        st_rpc, _, raw_rpc = self._request("DELETE", f"/api/v1/projects/{seeded['id']}")
        self.assertEqual(st_rpc, 409)
        self.assertEqual(
            json.loads(raw_rpc.decode("utf-8"))["error"]["code"],
            "project_state_conflict",
        )

    def test_openapi_documents_all_project_endpoints_and_bearer_security(self) -> None:
        schema = self.app.openapi()
        expected_operations = [
            ("/api/v1/projects", "post"),
            ("/api/v1/projects", "get"),
            ("/api/v1/projects/{project_id}", "get"),
            ("/api/v1/projects/{project_id}", "patch"),
            ("/api/v1/projects/{project_id}", "delete"),
            ("/api/v1/projects/{project_id}/archive", "post"),
            ("/api/v1/projects/{project_id}/restore", "post"),
        ]
        for path_key, method_key in expected_operations:
            with self.subTest(path=path_key, method=method_key):
                op = schema["paths"][path_key][method_key]
                self.assertEqual(op["security"], [{"SupabaseBearerAuth": []}])

        for schema_name in ("ProjectCreate", "ProjectUpdate", "ProjectResponse", "ProjectListResponse", "ProjectPagination"):
            self.assertIn(schema_name, schema["components"]["schemas"])


if __name__ == "__main__":
    unittest.main()
