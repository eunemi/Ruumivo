"""Unit tests for project partial updates, lifecycle transitions, and safe deletion."""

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


class ProjectLifecycleTests(unittest.TestCase):
    """Covers PATCH updates, state transition matrix, archive/restore, concurrency, and delete."""

    def setUp(self) -> None:
        self.keypair = EphemeralEcKeypair("life-kid-1")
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

    def _call(
        self,
        method: str,
        path: str,
        *,
        body: dict[str, object] | None = None,
    ) -> tuple[int, dict[str, str], bytes]:
        headers: list[tuple[str, str]] = [("Authorization", f"Bearer {self.token_a}")]
        raw = b""
        if body is not None:
            headers.append(("Content-Type", "application/json"))
            raw = json.dumps(body).encode("utf-8")
        return asyncio.run(invoke_asgi(self.app, method, path, headers=headers, body=raw))

    def test_partial_patch_distinguishes_omitted_vs_null_description_and_validates_transitions(self) -> None:
        proj = self.backend.seed_project(
            user_id=USER_A_ID,
            title="Initial Title",
            description="Initial Description",
            status="draft",
        )
        pid = proj["id"]

        # Update title only -> preserves existing description
        st1, _, raw1 = self._call("PATCH", f"/api/v1/projects/{pid}", body={"title": "Updated Title"})
        self.assertEqual(st1, 200)
        b1 = json.loads(raw1.decode("utf-8"))
        self.assertEqual(b1["title"], "Updated Title")
        self.assertEqual(b1["description"], "Initial Description")
        self.assertEqual(b1["status"], "draft")

        # Explicit null clears description while transitioning draft -> active
        st2, _, raw2 = self._call(
            "PATCH",
            f"/api/v1/projects/{pid}",
            body={"description": None, "status": "active"},
        )
        self.assertEqual(st2, 200)
        b2 = json.loads(raw2.decode("utf-8"))
        self.assertIsNone(b2["description"])
        self.assertEqual(b2["status"], "active")

        # Unsupported active -> draft transition fails with 409 conflict
        st3, _, raw3 = self._call("PATCH", f"/api/v1/projects/{pid}", body={"status": "draft"})
        self.assertEqual(st3, 409)
        self.assertEqual(json.loads(raw3.decode("utf-8"))["error"]["code"], "project_state_conflict")

    def test_patch_rejects_empty_null_title_invalid_status_user_id_and_archived_edits(self) -> None:
        draft_proj = self.backend.seed_project(user_id=USER_A_ID, title="Draft", status="draft")
        archived_proj = self.backend.seed_project(user_id=USER_A_ID, title="Archived", status="archived")

        for bad_body in (
            {},
            {"title": None},
            {"status": None},
            {"status": "generating"},
            {"title": "Updated", "user_id": USER_B_ID},
            {"title": "Updated", "created_at": "2026-01-01T00:00:00Z"},
        ):
            with self.subTest(body=bad_body):
                st, _, _ = self._call("PATCH", f"/api/v1/projects/{draft_proj['id']}", body=bad_body)
                self.assertEqual(st, 422)

        # Archived project is strictly read-only for ordinary PATCH edits (even status='active')
        for archived_edit in ({"title": "Hack"}, {"description": "Edit"}, {"status": "active"}):
            with self.subTest(archived_edit=archived_edit):
                st, _, raw = self._call(
                    "PATCH",
                    f"/api/v1/projects/{archived_proj['id']}",
                    body=archived_edit,
                )
                self.assertEqual(st, 409)
                self.assertEqual(
                    json.loads(raw.decode("utf-8"))["error"]["code"],
                    "project_state_conflict",
                )

    def test_archive_is_idempotent_and_restore_transitions_archived_to_active(self) -> None:
        proj = self.backend.seed_project(user_id=USER_A_ID, title="Japandi Bedroom", status="draft")
        pid = proj["id"]
        self.backend.projects_with_rooms.add(pid)

        # Cannot restore non-archived draft/active projects
        st_res_draft, _, raw_res_draft = self._call("POST", f"/api/v1/projects/{pid}/restore")
        self.assertEqual(st_res_draft, 409)
        self.assertEqual(
            json.loads(raw_res_draft.decode("utf-8"))["error"]["code"],
            "project_state_conflict",
        )

        # Archive draft -> archived, preserving dependent room marker
        st_arch1, _, raw_arch1 = self._call("POST", f"/api/v1/projects/{pid}/archive")
        self.assertEqual(st_arch1, 200)
        self.assertEqual(json.loads(raw_arch1.decode("utf-8"))["status"], "archived")
        self.assertIn(pid, self.backend.projects_with_rooms)

        # Repeated archive on already archived project succeeds idempotently
        st_arch2, _, raw_arch2 = self._call("POST", f"/api/v1/projects/{pid}/archive")
        self.assertEqual(st_arch2, 200)
        self.assertEqual(json.loads(raw_arch2.decode("utf-8"))["status"], "archived")

        # Restore archived -> active
        st_restored, _, raw_restored = self._call("POST", f"/api/v1/projects/{pid}/restore")
        self.assertEqual(st_restored, 200)
        self.assertEqual(json.loads(raw_restored.decode("utf-8"))["status"], "active")
        self.assertIn(pid, self.backend.projects_with_rooms)

        # Restore again now that project is active -> 409 conflict
        st_restored_again, _, _ = self._call("POST", f"/api/v1/projects/{pid}/restore")
        self.assertEqual(st_restored_again, 409)

    def test_delete_empty_project_succeeds_and_blocks_projects_with_dependencies(self) -> None:
        empty_proj = self.backend.seed_project(user_id=USER_A_ID, title="Empty Project", status="draft")
        busy_proj = self.backend.seed_project(user_id=USER_A_ID, title="Has Rooms", status="active")
        self.backend.projects_with_rooms.add(busy_proj["id"])

        # Busy project deletion returns 409 project_has_dependencies recommending archive
        st_busy, _, raw_busy = self._call("DELETE", f"/api/v1/projects/{busy_proj['id']}")
        self.assertEqual(st_busy, 409)
        err_busy = json.loads(raw_busy.decode("utf-8"))["error"]
        self.assertEqual(err_busy["code"], "project_has_dependencies")
        self.assertIn("Archive", err_busy["message"])
        self.assertIn(busy_proj["id"], self.backend.projects)

        # Empty project deletes cleanly with 204 and zero body
        st_del, hdr_del, raw_del = self._call("DELETE", f"/api/v1/projects/{empty_proj['id']}")
        self.assertEqual(st_del, 204)
        self.assertEqual(raw_del, b"")
        self.assertEqual(hdr_del.get("cache-control"), "private, no-store")

        st_after, _, _ = self._call("GET", f"/api/v1/projects/{empty_proj['id']}")
        self.assertEqual(st_after, 404)

    def test_concurrent_state_change_and_concurrent_room_insert_prevent_unsafe_writes(self) -> None:
        proj = self.backend.seed_project(user_id=USER_A_ID, title="Concurrent Target", status="draft")
        pid = proj["id"]

        # Simulate another worker archiving the project right before conditional PATCH runs
        def archive_concurrently(op: str, _target: str) -> None:
            if op == "patch":
                self.backend.projects[pid]["status"] = "archived"

        self.backend.pre_mutation_hook = archive_concurrently
        st_conflict, _, raw_conflict = self._call(
            "PATCH",
            f"/api/v1/projects/{pid}",
            body={"status": "active"},
        )
        self.backend.pre_mutation_hook = None
        self.assertEqual(st_conflict, 409)
        self.assertEqual(
            json.loads(raw_conflict.decode("utf-8"))["error"]["code"],
            "project_state_conflict",
        )

        # Simulate room created right before/under delete lock -> atomic RPC returns has_dependencies
        proj2 = self.backend.seed_project(user_id=USER_A_ID, title="Race Project", status="active")
        pid2 = proj2["id"]

        def insert_room_inside_tx(op: str, target_pid: str) -> None:
            if op == "rpc_delete" and target_pid == pid2:
                self.backend.projects_with_rooms.add(pid2)

        self.backend.pre_mutation_hook = insert_room_inside_tx
        st_race, _, raw_race = self._call("DELETE", f"/api/v1/projects/{pid2}")
        self.backend.pre_mutation_hook = None
        self.assertEqual(st_race, 409)
        self.assertEqual(
            json.loads(raw_race.decode("utf-8"))["error"]["code"],
            "project_has_dependencies",
        )
        self.assertIn(pid2, self.backend.projects)


if __name__ == "__main__":
    unittest.main()
