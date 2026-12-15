"""Security tests for authentication, cross-user isolation, and trust boundaries on room images."""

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
from tests.storage_fixtures import (
    TEST_SECRET_KEY,
    MockRoomStorageSupabaseBackend,
    build_multipart_body,
    make_synthetic_image_bytes,
)


class RoomStorageAuthorizationTests(unittest.TestCase):
    """Verifies 401/403 auth, User A/B isolation, cross-project mismatch, and path hygiene."""

    def setUp(self) -> None:
        self.keypair = EphemeralEcKeypair("img-auth-kid")
        self.backend = MockRoomStorageSupabaseBackend(self.keypair)
        self.token_a = self.keypair.issue_token(sub=USER_A_ID)
        self.token_b = self.keypair.issue_token(sub=USER_B_ID)
        self.anon_token = self.keypair.issue_token(sub=USER_A_ID, role="anon")
        self.expired_token = self.keypair.issue_token(sub=USER_A_ID, exp_offset=-120)

        self.proj_a1 = self.backend.seed_project(user_id=USER_A_ID, title="A1", status="active")
        self.proj_a2 = self.backend.seed_project(user_id=USER_A_ID, title="A2", status="active")
        self.room_a1, self.obj_a1 = self.backend.seed_room_with_image(
            user_id=USER_A_ID,
            project_id=self.proj_a1["id"],
            name="A1 Master Suite",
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

    def test_anonymous_expired_and_bad_tokens_rejected_on_all_image_endpoints(self) -> None:
        base_url = f"/api/v1/projects/{self.proj_a1['id']}/rooms/{self.room_a1['id']}/image"
        body, ctype = build_multipart_body(content=make_synthetic_image_bytes())

        for method, req_body, hdr_ctype in (
            ("POST", body, ctype),
            ("GET", b"", None),
            ("DELETE", b"", None),
        ):
            for bad_tok in (None, "bad-jwt", self.expired_token, self.anon_token):
                headers: list[tuple[str, str]] = []
                if bad_tok is not None:
                    headers.append(("Authorization", f"Bearer {bad_tok}"))
                if hdr_ctype:
                    headers.append(("Content-Type", hdr_ctype))
                code, _, _ = asyncio.run(
                    invoke_asgi(self.app, method, base_url, headers=headers, body=req_body)
                )
                self.assertEqual(code, 401, msg=f"Auth check failed on {method}")

        self.assertEqual(self.backend.rooms[self.room_a1["id"]]["original_image_path"], self.obj_a1)

    def test_user_b_and_cross_project_room_manipulation_return_404(self) -> None:
        base_a1 = f"/api/v1/projects/{self.proj_a1['id']}/rooms/{self.room_a1['id']}/image"
        body, ctype = build_multipart_body(content=make_synthetic_image_bytes())

        for method, req_body, hdr_ctype in (
            ("POST", body, ctype),
            ("GET", b"", None),
            ("DELETE", b"", None),
        ):
            headers_b: list[tuple[str, str]] = [("Authorization", f"Bearer {self.token_b}")]
            if hdr_ctype:
                headers_b.append(("Content-Type", hdr_ctype))
            code_b, _, raw_b = asyncio.run(
                invoke_asgi(self.app, method, base_a1, headers=headers_b, body=req_body)
            )
            self.assertEqual(code_b, 404)
            self.assertEqual(json.loads(raw_b.decode("utf-8"))["error"]["code"], "project_not_found")
            self.assertNotIn(self.obj_a1, raw_b.decode("utf-8"))

            # User A supplying own proj_a2 with room belonging to proj_a1 must receive 404 room_not_found
            cross_url = f"/api/v1/projects/{self.proj_a2['id']}/rooms/{self.room_a1['id']}/image"
            headers_a: list[tuple[str, str]] = [("Authorization", f"Bearer {self.token_a}")]
            if hdr_ctype:
                headers_a.append(("Content-Type", hdr_ctype))
            code_cross, _, raw_cross = asyncio.run(
                invoke_asgi(self.app, method, cross_url, headers=headers_a, body=req_body)
            )
            self.assertEqual(code_cross, 404)
            self.assertEqual(json.loads(raw_cross.decode("utf-8"))["error"]["code"], "room_not_found")

        # Original User A image object and DB reference must remain untouched
        self.assertEqual(self.backend.rooms[self.room_a1["id"]]["original_image_path"], self.obj_a1)
        self.assertIn(self.obj_a1, self.backend.storage_objects)

    def test_ordinary_room_patch_and_direct_storage_cannot_bypass_fast_api_validation(self) -> None:
        # 1. Ordinary PATCH /rooms rejecting client original_image_path with 422 extra_forbidden
        patch_code, _, patch_raw = asyncio.run(
            invoke_asgi(
                self.app,
                "PATCH",
                f"/api/v1/projects/{self.proj_a1['id']}/rooms/{self.room_a1['id']}",
                headers=[
                    ("Authorization", f"Bearer {self.token_a}"),
                    ("Content-Type", "application/json"),
                ],
                body=json.dumps({"original_image_path": "tampered/path.jpg"}).encode("utf-8"),
            )
        )
        self.assertEqual(patch_code, 422)
        self.assertEqual(json.loads(patch_raw.decode("utf-8"))["error"]["code"], "validation_error")

        # 2. Direct user PostgREST PATCH or Storage POST/DELETE without secret key rejected cleanly
        resp_direct_storage = asyncio.run(
            self.backend.handle_request(
                self.mock_http.build_request(
                    "POST",
                    f"{TEST_SUPABASE_URL}/storage/v1/object/room-originals/{USER_A_ID}/{self.proj_a1['id']}/{self.room_a1['id']}/{uuid.uuid4()}.jpg",
                    headers={
                        "apikey": TEST_PUBLISHABLE_KEY,
                        "Authorization": f"Bearer {self.token_a}",
                    },
                    content=b"<svg/>",
                )
            )
        )
        self.assertEqual(resp_direct_storage.status_code, 403)

        # 3. Non-canonical/spoofed object path stored in DB is refused cleanly by GET /image
        spoof_room = self.backend.seed_room(
            project_id=self.proj_a1["id"],
            name="Tampered Path Room",
            original_image_path=f"{USER_B_ID}/other/room/{uuid.uuid4()}.jpg",
        )
        get_spoof_code, _, get_spoof_raw = asyncio.run(
            invoke_asgi(
                self.app,
                "GET",
                f"/api/v1/projects/{self.proj_a1['id']}/rooms/{spoof_room['id']}/image",
                headers=[("Authorization", f"Bearer {self.token_a}")],
            )
        )
        self.assertEqual(get_spoof_code, 404)
        self.assertEqual(
            json.loads(get_spoof_raw.decode("utf-8"))["error"]["code"],
            "room_image_not_found",
        )
