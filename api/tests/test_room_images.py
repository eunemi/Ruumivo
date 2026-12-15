"""Unit tests for room image upload, replacement, signed preview retrieval, and deletion."""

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


class RoomImageEndpointsTests(unittest.TestCase):
    """Covers POST -> GET -> POST(replace) -> DELETE -> repeat DELETE lifecycle & config checks."""

    def setUp(self) -> None:
        self.keypair = EphemeralEcKeypair("room-img-kid")
        self.backend = MockRoomStorageSupabaseBackend(self.keypair)
        self.token_a = self.keypair.issue_token(sub=USER_A_ID)
        self.project = self.backend.seed_project(
            user_id=USER_A_ID,
            title="Modern Indian Flat",
            status="active",
        )
        self.room = self.backend.seed_room(
            project_id=self.project["id"],
            name="Primary Living",
            room_type="living_room",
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

    def _call(
        self,
        method: str,
        path: str,
        *,
        body: bytes = b"",
        content_type: str | None = None,
    ) -> tuple[int, dict[str, str], bytes]:
        headers: list[tuple[str, str]] = [("Authorization", f"Bearer {self.token_a}")]
        if content_type:
            headers.append(("Content-Type", content_type))
        return asyncio.run(invoke_asgi(self.app, method, path, headers=headers, body=body))

    def test_upload_get_replace_delete_and_idempotency_without_logging_urls_or_secrets(self) -> None:
        log_buf = io.StringIO()
        configure_logging(level=logging.INFO, app_env="production", stream=log_buf)
        base_url = f"/api/v1/projects/{self.project['id']}/rooms/{self.room['id']}/image"

        # 1. GET before upload -> 404 room_image_not_found
        code_missing, _, raw_missing = self._call("GET", base_url)
        self.assertEqual(code_missing, 404)
        self.assertEqual(json.loads(raw_missing.decode("utf-8"))["error"]["code"], "room_image_not_found")

        # 2. Initial upload -> 201 Created
        jpg1 = make_synthetic_image_bytes(fmt="JPEG", size=(800, 600))
        body1, ctype1 = build_multipart_body(content=jpg1)
        code1, headers1, raw1 = self._call("POST", base_url, body=body1, content_type=ctype1)
        self.assertEqual(code1, 201)
        self.assertEqual(headers1.get("cache-control"), "private, no-store")
        res1 = json.loads(raw1.decode("utf-8"))
        self.assertEqual(res1["room_id"], self.room["id"])
        self.assertEqual((res1["width"], res1["height"]), (800, 600))
        self.assertGreater(res1["size_bytes"], 100)
        first_key = self.backend.rooms[self.room["id"]]["original_image_path"]
        self.assertIn(first_key, self.backend.storage_objects)

        # 3. GET signed preview URL -> 200 OK (expires_in=300, private, no-store)
        code_get, headers_get, raw_get = self._call("GET", base_url)
        self.assertEqual(code_get, 200)
        self.assertEqual(headers_get.get("cache-control"), "private, no-store")
        self.assertEqual(headers_get.get("pragma"), "no-cache")
        get_data = json.loads(raw_get.decode("utf-8"))
        self.assertEqual(get_data["room_id"], self.room["id"])
        self.assertEqual(get_data["expires_in"], 300)
        signed_url = get_data["image_url"]
        self.assertIn("/object/sign/room-originals/", signed_url)
        self.assertIn(first_key, signed_url)

        # 4. Replacement upload -> 200 OK, new UUID key created, old key deleted AFTER commit
        png2 = make_synthetic_image_bytes(fmt="PNG", size=(500, 500))
        body2, ctype2 = build_multipart_body(content=png2, filename="v2.png", content_type="image/png")
        code2, _, raw2 = self._call("POST", base_url, body=body2, content_type=ctype2)
        self.assertEqual(code2, 200)
        res2 = json.loads(raw2.decode("utf-8"))
        self.assertEqual((res2["width"], res2["height"]), (500, 500))
        second_key = self.backend.rooms[self.room["id"]]["original_image_path"]
        self.assertNotEqual(second_key, first_key)
        self.assertNotIn(first_key, self.backend.storage_objects)
        self.assertIn(second_key, self.backend.storage_objects)

        # 5. Room deletion must block while image attached -> 409 room_has_dependencies
        code_room_del, _, raw_room_del = self._call(
            "DELETE",
            f"/api/v1/projects/{self.project['id']}/rooms/{self.room['id']}",
        )
        self.assertEqual(code_room_del, 409)
        self.assertEqual(json.loads(raw_room_del.decode("utf-8"))["error"]["code"], "room_has_dependencies")

        # 6. Delete room image -> 204 No Content & clears storage object + DB column
        code_del1, headers_del1, raw_del1 = self._call("DELETE", base_url)
        self.assertEqual(code_del1, 204)
        self.assertEqual(headers_del1.get("cache-control"), "private, no-store")
        self.assertEqual(raw_del1, b"")
        self.assertIsNone(self.backend.rooms[self.room["id"]]["original_image_path"])
        self.assertNotIn(second_key, self.backend.storage_objects)

        # 7. Repeated DELETE -> consistent 204 No Content
        code_del2, _, _ = self._call("DELETE", base_url)
        self.assertEqual(code_del2, 204)

        # 8. Room deletion now succeeds cleanly -> 204
        code_room_del_ok, _, _ = self._call(
            "DELETE",
            f"/api/v1/projects/{self.project['id']}/rooms/{self.room['id']}",
        )
        self.assertEqual(code_room_del_ok, 204)

        logs = log_buf.getvalue()
        self.assertNotIn(signed_url, logs)
        self.assertNotIn(TEST_SECRET_KEY, logs)
        self.assertNotIn(self.token_a, logs)

    def test_missing_storage_admin_key_fails_closed_on_image_routes_while_rooms_stay_up(self) -> None:
        settings_no_secret = get_settings(
            env_file=None,
            app_env="testing",
            supabase_url=TEST_SUPABASE_URL,
            supabase_publishable_key=TEST_PUBLISHABLE_KEY,
            supabase_secret_key=None,
        )
        app_no_secret = create_application(settings_no_secret)
        asyncio.run(app_no_secret.state.supabase_http_client.aclose())
        app_no_secret.state.supabase_http_client = self.mock_http
        app_no_secret.state.jwt_verifier = SupabaseJwtVerifier(
            settings_no_secret,
            http_client=self.mock_http,
        )

        # Normal Room GET stays 200
        status_room, _, _ = asyncio.run(
            invoke_asgi(
                app_no_secret,
                "GET",
                f"/api/v1/projects/{self.project['id']}/rooms/{self.room['id']}",
                headers=[("Authorization", f"Bearer {self.token_a}")],
            )
        )
        self.assertEqual(status_room, 200)

        # Storage endpoint fails closed cleanly with 503 storage_service_unavailable
        body, ctype = build_multipart_body(content=make_synthetic_image_bytes())
        status_img, _, raw_img = asyncio.run(
            invoke_asgi(
                app_no_secret,
                "POST",
                f"/api/v1/projects/{self.project['id']}/rooms/{self.room['id']}/image",
                headers=[
                    ("Authorization", f"Bearer {self.token_a}"),
                    ("Content-Type", ctype),
                ],
                body=body,
            )
        )
        self.assertEqual(status_img, 503)
        self.assertEqual(
            json.loads(raw_img.decode("utf-8"))["error"]["code"],
            "storage_service_unavailable",
        )
        # Safe config summary never exposes secrets
        self.assertFalse(settings_no_secret.safe_summary()["supabase_storage_admin_configured"])
        self.assertNotIn("supabase_secret_key", settings_no_secret.safe_summary())
