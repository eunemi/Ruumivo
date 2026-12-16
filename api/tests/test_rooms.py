"""Unit tests for Room CRUD, lifecycle rules, style checks, partial budgets, and safe delete."""

import asyncio
import io
import json
import logging
import unittest
import uuid

from app.core.config import get_settings
from app.core.logging import configure_logging
from app.core.security import SupabaseJwtVerifier
from app.main import create_application
from tests.asgi_helpers import invoke_asgi
from tests.jwt_fixtures import (
    TEST_PUBLISHABLE_KEY,
    TEST_SUPABASE_URL,
    USER_A_ID,
    EphemeralEcKeypair,
    make_jwks_async_client,
)
from tests.room_fixtures import (
    DEFAULT_ACTIVE_STYLE_ALT_ID,
    DEFAULT_ACTIVE_STYLE_ID,
    DEFAULT_INACTIVE_STYLE_ID,
    MockRoomsSupabaseBackend,
)


class RoomApiCrudAndBusinessRulesTests(unittest.TestCase):
    """Covers Room POST, GET list, GET detail, PATCH, DELETE, concurrency, and logging."""

    def setUp(self) -> None:
        self.keypair = EphemeralEcKeypair("room-crud-kid")
        self.backend = MockRoomsSupabaseBackend(self.keypair)
        self.token_a = self.keypair.issue_token(sub=USER_A_ID)
        self.draft_proj = self.backend.seed_project(
            user_id=USER_A_ID,
            title="Draft Apartment",
            status="draft",
        )
        self.active_proj = self.backend.seed_project(
            user_id=USER_A_ID,
            title="Active Villa",
            status="active",
        )
        self.archived_proj = self.backend.seed_project(
            user_id=USER_A_ID,
            title="Archived Condo",
            status="archived",
        )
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

    def test_create_room_in_draft_and_active_projects_with_privacy_safe_logs(self) -> None:
        log_buf = io.StringIO()
        configure_logging(level=logging.INFO, app_env="production", stream=log_buf)
        secret_name = "Private Kids Suite #402"
        secret_notes = "Client alarm code note & ₹75,000 limit."

        status_code, headers, raw = self._request(
            "POST",
            f"/api/v1/projects/{self.active_proj['id']}/rooms",
            body={
                "name": f"  {secret_name}  ",
                "room_type": "living_room",
                "preferred_style_id": DEFAULT_ACTIVE_STYLE_ID,
                "budget_min": 25000,
                "budget_max": 75000.5,
                "currency": "INR",
                "design_notes": secret_notes,
            },
        )
        self.assertEqual(status_code, 201)
        self.assertEqual(headers.get("cache-control"), "private, no-store")
        payload = json.loads(raw.decode("utf-8"))
        self.assertEqual(payload["project_id"], self.active_proj["id"])
        self.assertEqual(payload["name"], secret_name)
        self.assertEqual(payload["room_type"], "living_room")
        self.assertEqual(payload["preferred_style_id"], DEFAULT_ACTIVE_STYLE_ID)
        self.assertIsNone(payload["original_image_path"])
        self.assertEqual(payload["budget_min"], "25000.00")
        self.assertEqual(payload["budget_max"], "75000.50")
        self.assertEqual(payload["currency"], "INR")
        self.assertEqual(payload["design_notes"], secret_notes)

        status_draft, _, _ = self._request(
            "POST",
            f"/api/v1/projects/{self.draft_proj['id']}/rooms",
            body={"name": "Compact Entry", "room_type": "other"},
        )
        self.assertEqual(status_draft, 201)

        logs = log_buf.getvalue()
        self.assertNotIn(secret_name, logs)
        self.assertNotIn(secret_notes, logs)
        self.assertNotIn(self.token_a, logs)

    def test_create_room_rejects_inactive_and_unknown_styles_and_fk_race(self) -> None:
        for bad_style in (DEFAULT_INACTIVE_STYLE_ID, str(uuid.uuid4())):
            status_code, _, raw = self._request(
                "POST",
                f"/api/v1/projects/{self.active_proj['id']}/rooms",
                body={
                    "name": "Master Bedroom",
                    "room_type": "bedroom",
                    "preferred_style_id": bad_style,
                },
            )
            self.assertEqual(status_code, 422)
            self.assertEqual(json.loads(raw.decode("utf-8"))["error"]["code"], "invalid_interior_style")

        self.backend.force_fk_error_on_insert = True
        status_race, _, raw_race = self._request(
            "POST",
            f"/api/v1/projects/{self.active_proj['id']}/rooms",
            body={"name": "Race Room", "room_type": "kitchen"},
        )
        self.assertEqual(status_race, 422)
        self.assertEqual(json.loads(raw_race.decode("utf-8"))["error"]["code"], "invalid_interior_style")

    def test_archived_project_allows_reads_but_blocks_create_patch_delete(self) -> None:
        arch_room = self.backend.seed_room(
            project_id=self.archived_proj["id"],
            name="Archived Dining",
            room_type="dining_room",
        )

        list_status, _, list_raw = self._request(
            "GET",
            f"/api/v1/projects/{self.archived_proj['id']}/rooms",
        )
        self.assertEqual(list_status, 200)
        self.assertEqual(len(json.loads(list_raw.decode("utf-8"))["items"]), 1)

        detail_status, _, _ = self._request(
            "GET",
            f"/api/v1/projects/{self.archived_proj['id']}/rooms/{arch_room['id']}",
        )
        self.assertEqual(detail_status, 200)

        for method, path, body in (
            (
                "POST",
                f"/api/v1/projects/{self.archived_proj['id']}/rooms",
                {"name": "Blocked Add", "room_type": "balcony"},
            ),
            (
                "PATCH",
                f"/api/v1/projects/{self.archived_proj['id']}/rooms/{arch_room['id']}",
                {"name": "Blocked Edit"},
            ),
            (
                "DELETE",
                f"/api/v1/projects/{self.archived_proj['id']}/rooms/{arch_room['id']}",
                None,
            ),
        ):
            code, _, raw = self._request(method, path, body=body)
            self.assertEqual(code, 409)
            self.assertEqual(json.loads(raw.decode("utf-8"))["error"]["code"], "project_state_conflict")

    def test_concurrent_archival_trigger_returns_409_state_conflict(self) -> None:
        room = self.backend.seed_room(
            project_id=self.active_proj["id"],
            name="Studio",
            room_type="home_office",
        )

        def archive_mid_flight(op: str, _pid: str, _rid: str) -> None:
            if op in {"insert_room", "patch_room", "rpc_delete_room"}:
                self.backend.projects[self.active_proj["id"]]["status"] = "archived"

        self.backend.room_pre_mutation_hook = archive_mid_flight
        code_post, _, raw_post = self._request(
            "POST",
            f"/api/v1/projects/{self.active_proj['id']}/rooms",
            body={"name": "New Room", "room_type": "bedroom"},
        )
        self.assertEqual(code_post, 409)
        self.assertEqual(json.loads(raw_post.decode("utf-8"))["error"]["code"], "project_state_conflict")

        # Restore active for patch race test
        self.backend.projects[self.active_proj["id"]]["status"] = "active"
        code_patch, _, raw_patch = self._request(
            "PATCH",
            f"/api/v1/projects/{self.active_proj['id']}/rooms/{room['id']}",
            body={"name": "Edited Studio"},
        )
        self.assertEqual(code_patch, 409)
        self.assertEqual(json.loads(raw_patch.decode("utf-8"))["error"]["code"], "project_state_conflict")

        # Restore active for delete race test
        self.backend.projects[self.active_proj["id"]]["status"] = "active"
        code_del, _, raw_del = self._request(
            "DELETE",
            f"/api/v1/projects/{self.active_proj['id']}/rooms/{room['id']}",
        )
        self.assertEqual(code_del, 409)
        self.assertEqual(json.loads(raw_del.decode("utf-8"))["error"]["code"], "project_state_conflict")

    def test_list_rooms_supports_filter_sort_pagination_and_out_of_range_page(self) -> None:
        empty_status, _, empty_raw = self._request(
            "GET",
            f"/api/v1/projects/{self.draft_proj['id']}/rooms",
        )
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

        self.backend.seed_room(project_id=self.active_proj["id"], name="Charlie Lounge", room_type="living_room")
        self.backend.seed_room(project_id=self.active_proj["id"], name="Alpha Study", room_type="home_office")
        self.backend.seed_room(project_id=self.active_proj["id"], name="Bravo Suite", room_type="bedroom")
        # Room in another project owned by same user must never leak into active_proj listing.
        self.backend.seed_room(project_id=self.draft_proj["id"], name="Other Project Room", room_type="living_room")

        code_p1, _, raw_p1 = self._request(
            "GET",
            f"/api/v1/projects/{self.active_proj['id']}/rooms",
            query="sort_by=name&sort_order=asc&page=1&limit=2",
        )
        self.assertEqual(code_p1, 200)
        p1 = json.loads(raw_p1.decode("utf-8"))
        self.assertEqual([item["name"] for item in p1["items"]], ["Alpha Study", "Bravo Suite"])
        self.assertEqual(p1["pagination"]["total"], 3)
        self.assertEqual(p1["pagination"]["total_pages"], 2)
        self.assertTrue(p1["pagination"]["has_next"])
        self.assertFalse(p1["pagination"]["has_previous"])

        code_p2, _, raw_p2 = self._request(
            "GET",
            f"/api/v1/projects/{self.active_proj['id']}/rooms",
            query="sort_by=name&sort_order=asc&page=2&limit=2",
        )
        self.assertEqual(code_p2, 200)
        p2 = json.loads(raw_p2.decode("utf-8"))
        self.assertEqual([item["name"] for item in p2["items"]], ["Charlie Lounge"])
        self.assertFalse(p2["pagination"]["has_next"])
        self.assertTrue(p2["pagination"]["has_previous"])

        code_filter, _, raw_filter = self._request(
            "GET",
            f"/api/v1/projects/{self.active_proj['id']}/rooms",
            query="room_type=living_room",
        )
        self.assertEqual(code_filter, 200)
        filtered = json.loads(raw_filter.decode("utf-8"))
        self.assertEqual([item["name"] for item in filtered["items"]], ["Charlie Lounge"])

        # Out-of-range page (triggers PostgREST PGRST103 fallback count cleanly)
        code_p99, _, raw_p99 = self._request(
            "GET",
            f"/api/v1/projects/{self.active_proj['id']}/rooms",
            query="page=99&limit=2",
        )
        self.assertEqual(code_p99, 200)
        p99 = json.loads(raw_p99.decode("utf-8"))
        self.assertEqual(p99["items"], [])
        self.assertEqual(p99["pagination"]["total"], 3)

    def test_patch_room_partial_updates_budgets_clear_null_and_historical_style(self) -> None:
        room = self.backend.seed_room(
            project_id=self.active_proj["id"],
            name="Heritage Room",
            room_type="bedroom",
            preferred_style_id=DEFAULT_INACTIVE_STYLE_ID,
            budget_min="20000.00",
            budget_max="50000.00",
            currency="INR",
            design_notes="Initial notes",
        )

        # Updating only budget_min > persisted budget_max must fail 422
        code_bad_min, _, raw_bad_min = self._request(
            "PATCH",
            f"/api/v1/projects/{self.active_proj['id']}/rooms/{room['id']}",
            body={"budget_min": 60000},
        )
        self.assertEqual(code_bad_min, 422)
        self.assertEqual(json.loads(raw_bad_min.decode("utf-8"))["error"]["code"], "invalid_budget_range")

        # Updating only budget_max < persisted budget_min must fail 422
        code_bad_max, _, raw_bad_max = self._request(
            "PATCH",
            f"/api/v1/projects/{self.active_proj['id']}/rooms/{room['id']}",
            body={"budget_max": 10000},
        )
        self.assertEqual(code_bad_max, 422)
        self.assertEqual(json.loads(raw_bad_max.decode("utf-8"))["error"]["code"], "invalid_budget_range")

        # Preserving existing inactive historical style when patching name or keeping same ID
        code_preserve, _, raw_preserve = self._request(
            "PATCH",
            f"/api/v1/projects/{self.active_proj['id']}/rooms/{room['id']}",
            body={"name": "Renamed Heritage Room", "preferred_style_id": DEFAULT_INACTIVE_STYLE_ID},
        )
        self.assertEqual(code_preserve, 200)
        preserved = json.loads(raw_preserve.decode("utf-8"))
        self.assertEqual(preserved["preferred_style_id"], DEFAULT_INACTIVE_STYLE_ID)
        self.assertEqual(preserved["budget_min"], "20000.00")

        # Switching to an active style succeeds and clearing design_notes & budget_max with null works
        code_clear, _, raw_clear = self._request(
            "PATCH",
            f"/api/v1/projects/{self.active_proj['id']}/rooms/{room['id']}",
            body={
                "preferred_style_id": DEFAULT_ACTIVE_STYLE_ALT_ID,
                "budget_min": 55000,
                "budget_max": None,
                "design_notes": None,
                "currency": "USD",
            },
        )
        self.assertEqual(code_clear, 200)
        cleared = json.loads(raw_clear.decode("utf-8"))
        self.assertEqual(cleared["preferred_style_id"], DEFAULT_ACTIVE_STYLE_ALT_ID)
        self.assertEqual(cleared["budget_min"], "55000.00")
        self.assertIsNone(cleared["budget_max"])
        self.assertIsNone(cleared["design_notes"])
        self.assertEqual(cleared["currency"], "USD")

        # Attempting to switch BACK to an inactive style now fails 422
        code_switch_inactive, _, raw_switch = self._request(
            "PATCH",
            f"/api/v1/projects/{self.active_proj['id']}/rooms/{room['id']}",
            body={"preferred_style_id": DEFAULT_INACTIVE_STYLE_ID},
        )
        self.assertEqual(code_switch_inactive, 422)
        self.assertEqual(
            json.loads(raw_switch.decode("utf-8"))["error"]["code"],
            "invalid_interior_style",
        )

    def test_delete_room_safe_vs_uploaded_photo_vs_missing_rpc_and_timeout(self) -> None:
        empty_room = self.backend.seed_room(
            project_id=self.active_proj["id"],
            name="Removable Room",
            room_type="balcony",
        )
        photo_room = self.backend.seed_room(
            project_id=self.active_proj["id"],
            name="Photographed Room",
            room_type="living_room",
            original_image_path=f"{USER_A_ID}/{self.active_proj['id']}/original.jpg",
        )

        code_blocked, _, raw_blocked = self._request(
            "DELETE",
            f"/api/v1/projects/{self.active_proj['id']}/rooms/{photo_room['id']}",
        )
        self.assertEqual(code_blocked, 409)
        self.assertEqual(json.loads(raw_blocked.decode("utf-8"))["error"]["code"], "room_has_dependencies")
        self.assertIn(photo_room["id"], self.backend.rooms)

        # Simulate concurrent photo upload right before atomic delete RPC executes
        race_room = self.backend.seed_room(
            project_id=self.active_proj["id"],
            name="Concurrent Upload Room",
            room_type="kitchen",
        )

        def attach_photo(op: str, _pid: str, rid: str) -> None:
            if op == "rpc_delete_room" and rid == race_room["id"]:
                self.backend.rooms[rid]["original_image_path"] = "uploads/concurrent.png"

        self.backend.room_pre_mutation_hook = attach_photo
        code_race, _, raw_race = self._request(
            "DELETE",
            f"/api/v1/projects/{self.active_proj['id']}/rooms/{race_room['id']}",
        )
        self.assertEqual(code_race, 409)
        self.assertEqual(json.loads(raw_race.decode("utf-8"))["error"]["code"], "room_has_dependencies")
        self.assertIn(race_room["id"], self.backend.rooms)
        self.backend.room_pre_mutation_hook = None

        # Missing RPC never falls back to bare DELETE
        self.backend.rpc_missing = True
        code_no_rpc, _, raw_no_rpc = self._request(
            "DELETE",
            f"/api/v1/projects/{self.active_proj['id']}/rooms/{empty_room['id']}",
        )
        self.assertEqual(code_no_rpc, 503)
        self.assertEqual(
            json.loads(raw_no_rpc.decode("utf-8"))["error"]["code"],
            "database_service_unavailable",
        )
        self.assertIn(empty_room["id"], self.backend.rooms)
        self.backend.rpc_missing = False

        # Clean delete succeeds 204
        code_ok, headers_ok, raw_ok = self._request(
            "DELETE",
            f"/api/v1/projects/{self.active_proj['id']}/rooms/{empty_room['id']}",
        )
        self.assertEqual(code_ok, 204)
        self.assertEqual(headers_ok.get("cache-control"), "private, no-store")
        self.assertEqual(raw_ok, b"")
        self.assertNotIn(empty_room["id"], self.backend.rooms)

        # DB timeout degrades safely to 503 without stack leaks
        self.backend.force_timeout = True
        code_timeout, _, raw_timeout = self._request(
            "GET",
            f"/api/v1/projects/{self.active_proj['id']}/rooms",
        )
        self.assertEqual(code_timeout, 503)
        self.assertNotIn("traceback", raw_timeout.decode("utf-8").lower())

        # Audit regression: Room service & repository logs route through ruumivo.api with request_id
        self.backend.force_timeout = False
        with self.assertLogs("ruumivo.api", level=logging.INFO) as log_cap:
            code_log, _, _ = self._request(
                "POST",
                f"/api/v1/projects/{self.active_proj['id']}/rooms",
                body={"name": "Logger Check", "room_type": "balcony"},
            )
            self.assertEqual(code_log, 201)
        joined = "\n".join(log_cap.output)
        self.assertIn("Room creation succeeded", joined)
        self.assertNotIn("ruumivo.services.rooms", joined)
