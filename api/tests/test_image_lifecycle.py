"""Lifecycle failure compensation, concurrency race, and archived project tests for room images."""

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
from tests.storage_fixtures import (
    TEST_SECRET_KEY,
    MockRoomStorageSupabaseBackend,
    build_multipart_body,
    make_synthetic_image_bytes,
)


class RoomImageLifecycleAndConcurrencyTests(unittest.TestCase):
    """Covers archived locks, storage/DB failures, compensating cleanups, and concurrency races."""

    def setUp(self) -> None:
        self.keypair = EphemeralEcKeypair("img-life-kid")
        self.backend = MockRoomStorageSupabaseBackend(self.keypair)
        self.token_a = self.keypair.issue_token(sub=USER_A_ID)
        self.active_proj = self.backend.seed_project(
            user_id=USER_A_ID,
            title="Active Project",
            status="active",
        )
        self.archived_proj = self.backend.seed_project(
            user_id=USER_A_ID,
            title="Archived Project",
            status="archived",
        )
        self.room, self.initial_obj = self.backend.seed_room_with_image(
            user_id=USER_A_ID,
            project_id=self.active_proj["id"],
            name="Studio Room",
        )
        self.arch_room, self.arch_obj = self.backend.seed_room_with_image(
            user_id=USER_A_ID,
            project_id=self.archived_proj["id"],
            name="Frozen Room",
        )
        self.settings = get_settings(
            env_file=None,
            app_env="testing",
            supabase_url=TEST_SUPABASE_URL,
            supabase_publishable_key=TEST_PUBLISHABLE_KEY,
            supabase_secret_key=TEST_SECRET_KEY,
        )
        self.app = create_application(self.settings)
        self.mock_http = make_jwks_async_client(self.backend.handle_request)
        asyncio.run(self.app.state.supabase_http_client.aclose())
        self.app.state.supabase_http_client = self.mock_http
        self.app.state.jwt_verifier = SupabaseJwtVerifier(self.settings, http_client=self.mock_http)

    def tearDown(self) -> None:
        asyncio.run(self.mock_http.aclose())
        configure_logging(level=logging.INFO, app_env="testing")

    def _upload(self, project_id: str, room_id: str) -> tuple[int, dict[str, str], bytes]:
        body, ctype = build_multipart_body(content=make_synthetic_image_bytes(size=(500, 500)))
        return asyncio.run(
            invoke_asgi(
                self.app,
                "POST",
                f"/api/v1/projects/{project_id}/rooms/{room_id}/image",
                headers=[
                    ("Authorization", f"Bearer {self.token_a}"),
                    ("Content-Type", ctype),
                ],
                body=body,
            )
        )

    def _call(self, method: str, path: str) -> tuple[int, dict[str, str], bytes]:
        return asyncio.run(
            invoke_asgi(
                self.app,
                method,
                path,
                headers=[("Authorization", f"Bearer {self.token_a}")],
            )
        )

    def test_archived_project_allows_preview_get_but_blocks_upload_and_delete(self) -> None:
        arch_url = f"/api/v1/projects/{self.archived_proj['id']}/rooms/{self.arch_room['id']}/image"
        code_get, _, _ = self._call("GET", arch_url)
        self.assertEqual(code_get, 200)

        code_post, _, raw_post = self._upload(self.archived_proj["id"], self.arch_room["id"])
        self.assertEqual(code_post, 409)
        self.assertEqual(json.loads(raw_post.decode("utf-8"))["error"]["code"], "project_state_conflict")

        code_del, _, raw_del = self._call("DELETE", arch_url)
        self.assertEqual(code_del, 409)
        self.assertEqual(json.loads(raw_del.decode("utf-8"))["error"]["code"], "project_state_conflict")
        self.assertIn(self.arch_obj, self.backend.storage_objects)

    def test_storage_upload_failure_and_db_cas_failure_compensate_cleanly(self) -> None:
        # 1. Storage upload fails -> active initial image stays completely intact
        self.backend.force_storage_upload_fail = True
        code_up_fail, _, raw_up_fail = self._upload(self.active_proj["id"], self.room["id"])
        self.assertEqual(code_up_fail, 503)
        self.assertEqual(json.loads(raw_up_fail.decode("utf-8"))["error"]["code"], "image_upload_failed")
        self.assertEqual(self.backend.rooms[self.room["id"]]["original_image_path"], self.initial_obj)
        self.assertIn(self.initial_obj, self.backend.storage_objects)
        self.backend.force_storage_upload_fail = False

        # 2. DB CAS RPC fails AFTER Storage upload -> new orphan deleted automatically, initial image kept!
        before_count = len(self.backend.storage_objects)
        self.backend.force_cas_rpc_fail = True
        code_db_fail, _, _ = self._upload(self.active_proj["id"], self.room["id"])
        self.assertEqual(code_db_fail, 503)
        self.assertEqual(len(self.backend.storage_objects), before_count)
        self.assertEqual(self.backend.rooms[self.room["id"]]["original_image_path"], self.initial_obj)
        self.assertIn(self.initial_obj, self.backend.storage_objects)

    def test_old_photo_and_delete_cleanup_failures_log_without_corrupting_db(self) -> None:
        log_buf = io.StringIO()
        configure_logging(level=logging.INFO, app_env="production", stream=log_buf)

        # 1. Old image cleanup fails after replacement -> returns 200 & logs cleanup warning
        self.backend.force_storage_remove_fail = True
        code_rep, _, _ = self._upload(self.active_proj["id"], self.room["id"])
        self.assertEqual(code_rep, 200)
        new_active_key = self.backend.rooms[self.room["id"]]["original_image_path"]
        self.assertNotEqual(new_active_key, self.initial_obj)
        self.assertIn(self.initial_obj, self.backend.storage_objects)  # Left orphaned due to failed remove
        self.assertIn("Orphaned previous room image cleanup required", log_buf.getvalue())

        # 2. DELETE cleanup fails after DB clear -> returns 204 & logs cleanup warning cleanly
        code_del, _, _ = self._call(
            "DELETE",
            f"/api/v1/projects/{self.active_proj['id']}/rooms/{self.room['id']}/image",
        )
        self.assertEqual(code_del, 204)
        self.assertIsNone(self.backend.rooms[self.room["id"]]["original_image_path"])
        self.assertIn("Orphaned room image cleanup required", log_buf.getvalue())

    def test_missing_storage_object_on_get_returns_404_room_image_not_found(self) -> None:
        self.backend.storage_objects.pop(self.initial_obj, None)
        code, _, raw = self._call(
            "GET",
            f"/api/v1/projects/{self.active_proj['id']}/rooms/{self.room['id']}/image",
        )
        self.assertEqual(code, 404)
        self.assertEqual(json.loads(raw.decode("utf-8"))["error"]["code"], "room_image_not_found")

    def test_simultaneous_replacement_and_concurrent_removal_and_archival_races(self) -> None:
        # 1. Request B finishes its replacement right before Request A reaches DB CAS
        winner_key = f"{USER_A_ID}/{self.active_proj['id']}/{self.room['id']}/{uuid.uuid4()}.jpg"

        def simulate_concurrent_replace(op: str, _uid: str, _pid: str, rid: str, _arg: str) -> None:
            if op == "set_room_original_image_path" and rid == self.room["id"]:
                self.backend.rooms[rid]["original_image_path"] = winner_key
                self.backend.storage_objects[winner_key] = {"bytes": b"winner", "content_type": "image/jpeg"}

        self.backend.pre_cas_rpc_hook = simulate_concurrent_replace
        code_loser, _, raw_loser = self._upload(self.active_proj["id"], self.room["id"])
        self.assertEqual(code_loser, 409)
        self.assertEqual(json.loads(raw_loser.decode("utf-8"))["error"]["code"], "image_state_conflict")
        # Winner's active reference and object remain untouched; loser's upload was cleaned up!
        self.assertEqual(self.backend.rooms[self.room["id"]]["original_image_path"], winner_key)
        self.assertIn(winner_key, self.backend.storage_objects)
        self.assertEqual(len(self.backend.storage_objects), 3)  # initial + arch + winner (loser cleaned up)
        self.backend.pre_cas_rpc_hook = None

        # 2. Simultaneous replacement wins right before concurrent DELETE clears DB -> DELETE fails 409 and preserves winner
        def simulate_replace_before_delete(op: str, _uid: str, _pid: str, rid: str, _arg: str) -> None:
            if op == "clear_room_original_image_path" and rid == self.room["id"]:
                newer_key = f"{USER_A_ID}/{self.active_proj['id']}/{self.room['id']}/{uuid.uuid4()}.jpg"
                self.backend.rooms[rid]["original_image_path"] = newer_key
                self.backend.storage_objects[newer_key] = {"bytes": b"newer", "content_type": "image/jpeg"}

        self.backend.pre_cas_rpc_hook = simulate_replace_before_delete
        code_del_race, _, raw_del_race = self._call(
            "DELETE",
            f"/api/v1/projects/{self.active_proj['id']}/rooms/{self.room['id']}/image",
        )
        self.assertEqual(code_del_race, 409)
        self.assertEqual(json.loads(raw_del_race.decode("utf-8"))["error"]["code"], "image_state_conflict")
        newest = self.backend.rooms[self.room["id"]]["original_image_path"]
        self.assertIn(newest, self.backend.storage_objects)
        self.backend.pre_cas_rpc_hook = None

        # 3. Concurrent project archival right before CAS -> returns 409 & cleans up orphaned upload
        def simulate_concurrent_archive(op: str, _uid: str, pid: str, _rid: str, _arg: str) -> None:
            if op == "set_room_original_image_path":
                self.backend.projects[pid]["status"] = "archived"

        self.backend.pre_cas_rpc_hook = simulate_concurrent_archive
        before_objs = set(self.backend.storage_objects.keys())
        code_arch_race, _, raw_arch_race = self._upload(self.active_proj["id"], self.room["id"])
        self.assertEqual(code_arch_race, 409)
        self.assertEqual(
            json.loads(raw_arch_race.decode("utf-8"))["error"]["code"],
            "project_state_conflict",
        )
        self.assertEqual(set(self.backend.storage_objects.keys()), before_objs)
        self.backend.pre_cas_rpc_hook = None
        self.backend.projects[self.active_proj["id"]]["status"] = "active"

        # 4. Concurrent room deletion right before CAS -> returns 404 & cleans up orphaned upload
        def simulate_concurrent_room_delete(op: str, _uid: str, _pid: str, rid: str, _arg: str) -> None:
            if op == "set_room_original_image_path":
                self.backend.rooms.pop(rid, None)

        self.backend.pre_cas_rpc_hook = simulate_concurrent_room_delete
        before_objs = set(self.backend.storage_objects.keys())
        code_room_del_race, _, raw_room_del_race = self._upload(self.active_proj["id"], self.room["id"])
        self.assertEqual(code_room_del_race, 404)
        self.assertEqual(
            json.loads(raw_room_del_race.decode("utf-8"))["error"]["code"],
            "room_not_found",
        )
        self.assertEqual(set(self.backend.storage_objects.keys()), before_objs)
