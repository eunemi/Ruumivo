"""Unit tests for room image format validation, limits, EXIF stripping, and normalization."""

import asyncio
import io
import json
import unittest

from PIL import Image

from app.core.config import get_settings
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
    make_animated_webp_bytes,
    make_synthetic_image_bytes,
)


def _extract_stored_jpeg_from_multipart(raw_storage_payload: bytes) -> bytes:
    """Extracts uploaded JPEG bytes written by storage3 multipart request in mock tests."""
    # Mock storage stores raw multipart bytes OR raw file bytes depending on storage3 request transport.
    start = raw_storage_payload.find(b"\xff\xd8\xff")
    end = raw_storage_payload.rfind(b"\xff\xd9")
    if start != -1 and end != -1 and end > start:
        return raw_storage_payload[start : end + 2]
    return raw_storage_payload


class RoomImageValidationAndNormalizationTests(unittest.TestCase):
    """Covers supported/unsupported formats, EXIF removal, orientation, resize, and limits."""

    def setUp(self) -> None:
        self.keypair = EphemeralEcKeypair("img-val-kid")
        self.backend = MockRoomStorageSupabaseBackend(self.keypair)
        self.token_a = self.keypair.issue_token(sub=USER_A_ID)
        self.project = self.backend.seed_project(
            user_id=USER_A_ID,
            title="Image Validation Home",
            status="active",
        )
        self.room = self.backend.seed_room(
            project_id=self.project["id"],
            name="Living Room",
            room_type="living_room",
        )
        self.settings = get_settings(
            env_file=None,
            app_env="testing",
            supabase_url=TEST_SUPABASE_URL,
            supabase_publishable_key=TEST_PUBLISHABLE_KEY,
            supabase_secret_key=TEST_SECRET_KEY,
            room_image_max_bytes=2 * 1024 * 1024,
            room_image_min_dimension=256,
            room_image_max_dimension=4000,
            room_image_max_pixels=6_000_000,
            room_image_output_max_dimension=1024,
            room_image_jpeg_quality=90,
        )
        self.app = create_application(self.settings)
        self.mock_http = make_jwks_async_client(self.backend.handle_request)
        asyncio.run(self.app.state.supabase_http_client.aclose())
        self.app.state.supabase_http_client = self.mock_http
        self.app.state.jwt_verifier = SupabaseJwtVerifier(self.settings, http_client=self.mock_http)

    def tearDown(self) -> None:
        asyncio.run(self.mock_http.aclose())

    def _upload(
        self,
        *,
        content: bytes,
        filename: str = "room.jpg",
        content_type: str = "image/jpeg",
        omit_content_length: bool = False,
        field_name: str = "file",
    ) -> tuple[int, dict[str, str], bytes]:
        body, ctype = build_multipart_body(
            field_name=field_name,
            filename=filename,
            content=content,
            content_type=content_type,
        )
        headers: list[tuple[str, str]] = [
            ("Authorization", f"Bearer {self.token_a}"),
            ("Content-Type", ctype),
        ]
        if omit_content_length:
            # Force streaming without trusting pre-declared length header
            headers.append(("Transfer-Encoding", "chunked"))
        return asyncio.run(
            invoke_asgi(
                self.app,
                "POST",
                f"/api/v1/projects/{self.project['id']}/rooms/{self.room['id']}/image",
                headers=headers,
                body=body,
            )
        )

    def test_valid_jpeg_png_alpha_and_webp_succeed_and_strip_metadata(self) -> None:
        # 1. Portrait-rotated (EXIF Orientation=6) oversized JPEG with GPS + Camera + COM marker
        raw_jpeg = make_synthetic_image_bytes(
            fmt="JPEG",
            size=(2400, 1200),
            exif_orientation=6,
            with_gps=True,
            comment=b"secret-camera-serial-12345",
        )
        code, headers, raw = self._upload(
            content=raw_jpeg,
            filename="../../evil.png",  # Ignored client filename/extension
            content_type="image/png",   # Misleading client MIME
        )
        self.assertEqual(code, 201)
        self.assertEqual(headers.get("cache-control"), "private, no-store")
        data = json.loads(raw.decode("utf-8"))
        # 2400x1200 rotated 90° CW -> 1200x2400 -> scaled to max 1024 -> (512, 1024)
        self.assertEqual((data["width"], data["height"]), (512, 1024))
        self.assertEqual(data["content_type"], "image/jpeg")
        self.assertTrue(data["has_image"])

        stored_key = self.backend.rooms[self.room["id"]]["original_image_path"]
        self.assertTrue(stored_key.startswith(f"{USER_A_ID}/{self.project['id']}/{self.room['id']}/"))
        self.assertTrue(stored_key.endswith(".jpg"))
        self.assertNotIn("evil", stored_key)

        stored_jpeg = _extract_stored_jpeg_from_multipart(
            self.backend.storage_objects[stored_key]["bytes"]
        )
        self.assertNotIn(b"secret-camera-serial-12345", stored_jpeg)
        self.assertNotIn(b"TestCamera", stored_jpeg)
        with Image.open(io.BytesIO(stored_jpeg)) as out_im:
            self.assertEqual(out_im.format, "JPEG")
            self.assertEqual(out_im.mode, "RGB")
            self.assertEqual(out_im.size, (512, 1024))
            self.assertEqual(len(out_im.getexif()), 0)

        # 2. Transparent RGBA PNG replacement composites onto solid white and returns 200
        raw_png = make_synthetic_image_bytes(
            fmt="PNG",
            size=(600, 400),
            mode="RGBA",
            color=(0, 0, 0, 0),
        )
        code_png, _, raw_png_resp = self._upload(content=raw_png, filename="transparent.png", content_type="image/png")
        self.assertEqual(code_png, 200)
        self.assertEqual(json.loads(raw_png_resp.decode("utf-8"))["width"], 600)

        # Verify pixel at center composited cleanly to white (near 255, 255, 255 in JPEG)
        new_key = self.backend.rooms[self.room["id"]]["original_image_path"]
        stored_png_jpeg = _extract_stored_jpeg_from_multipart(
            self.backend.storage_objects[new_key]["bytes"]
        )
        with Image.open(io.BytesIO(stored_png_jpeg)) as white_im:
            r, g, b = white_im.getpixel((300, 200))
            self.assertGreater(r, 250)
            self.assertGreater(g, 250)
            self.assertGreater(b, 250)

        # 3. Single-frame WebP upload succeeds cleanly
        raw_webp = make_synthetic_image_bytes(fmt="WEBP", size=(800, 600))
        code_webp, _, raw_webp_resp = self._upload(
            content=raw_webp,
            filename="photo.webp",
            content_type="image/webp",
        )
        self.assertEqual(code_webp, 200)
        self.assertEqual(json.loads(raw_webp_resp.decode("utf-8"))["height"], 600)

    def test_unsupported_formats_rejected_with_415(self) -> None:
        unsupported_samples = [
            ("vector.svg", "image/svg+xml", b'<svg xmlns="http://www.w3.org/2000/svg"><script>alert(1)</script></svg>'),
            ("anim.gif", "image/gif", b"GIF89a\x01\x00\x01\x00\x00\xff\x00,\x00\x00\x00\x00\x01\x00\x01\x00\x00\x02\x02D\x01\x00;"),
            ("doc.pdf", "application/pdf", b"%PDF-1.7\n1 0 obj\n"),
            ("photo.bmp", "image/bmp", b"BM" + b"\x00" * 100),
            ("photo.tiff", "image/tiff", b"II*\x00" + b"\x00" * 100),
            ("iphone.heic", "image/heic", b"\x00\x00\x00\x18ftypheic\x00\x00\x00\x00heic"),
            ("animated.webp", "image/webp", make_animated_webp_bytes()),
        ]
        for fname, ctype, raw_bytes in unsupported_samples:
            code, _, raw = self._upload(content=raw_bytes, filename=fname, content_type=ctype)
            self.assertEqual(code, 415, msg=f"Expected 415 for {fname}")
            self.assertEqual(json.loads(raw.decode("utf-8"))["error"]["code"], "unsupported_image_format")

    def test_corrupted_truncated_empty_and_disguised_files_rejected_with_422(self) -> None:
        valid_jpg = make_synthetic_image_bytes(fmt="JPEG", size=(400, 400))
        truncated_jpg = valid_jpg[: len(valid_jpg) // 2]
        invalid_samples = [
            ("empty.jpg", "image/jpeg", b""),
            ("truncated.jpg", "image/jpeg", truncated_jpg),
            ("malware.jpg", "image/jpeg", b"\x7fELF\x02\x01\x01\x00" + b"\x00" * 128),
            ("random.png", "image/png", b"not-actually-an-image-just-garbage-bytes" * 10),
        ]
        for fname, ctype, raw_bytes in invalid_samples:
            code, _, raw = self._upload(content=raw_bytes, filename=fname, content_type=ctype)
            self.assertEqual(code, 422, msg=f"Expected 422 for {fname}")
            self.assertEqual(json.loads(raw.decode("utf-8"))["error"]["code"], "invalid_image_content")

        # Missing `file` multipart field rejected safely
        code_missing, _, raw_missing = self._upload(content=valid_jpg, field_name="other_field")
        self.assertEqual(code_missing, 422)
        self.assertEqual(json.loads(raw_missing.decode("utf-8"))["error"]["code"], "invalid_image_content")

    def test_oversized_streaming_and_dimension_pixel_bomb_limits_rejected(self) -> None:
        # Exceed configured max bytes (2 MB) both with and without Content-Length hint
        too_big = b"\xff\xd8\xff" + b"\x00" * (2 * 1024 * 1024 + 512)
        code_big, _, raw_big = self._upload(content=too_big, omit_content_length=True)
        self.assertEqual(code_big, 413)
        self.assertEqual(json.loads(raw_big.decode("utf-8"))["error"]["code"], "image_too_large")

        # Below min dimension (< 256 px)
        too_small = make_synthetic_image_bytes(fmt="PNG", size=(200, 400))
        code_small, _, raw_small = self._upload(content=too_small, content_type="image/png")
        self.assertEqual(code_small, 422)
        self.assertEqual(json.loads(raw_small.decode("utf-8"))["error"]["code"], "invalid_image_dimensions")

        # Above max single dimension (> 4000 px) without excessive total pixels (4200 * 300 = 1.26 MP)
        too_wide = make_synthetic_image_bytes(fmt="PNG", size=(4200, 300))
        code_wide, _, raw_wide = self._upload(content=too_wide, content_type="image/png")
        self.assertEqual(code_wide, 422)
        self.assertEqual(json.loads(raw_wide.decode("utf-8"))["error"]["code"], "invalid_image_dimensions")

        # Exceeds max_pixels (3000 * 3000 = 9 MP > 6 MP configured cap) cleanly before full decode
        too_dense = make_synthetic_image_bytes(fmt="PNG", size=(3000, 3000))
        code_dense, _, raw_dense = self._upload(content=too_dense, content_type="image/png")
        self.assertEqual(code_dense, 422)
        self.assertEqual(json.loads(raw_dense.decode("utf-8"))["error"]["code"], "invalid_image_dimensions")

        # Crafted 25000x25000 (625 MP) decompression-bomb PNG header rejected before decoding pixels
        import struct
        import zlib
        base_png = bytearray(make_synthetic_image_bytes(fmt="PNG", size=(300, 300)))
        ihdr_data = bytearray(base_png[16:29])
        ihdr_data[0:8] = struct.pack(">II", 25000, 25000)
        base_png[16:29] = ihdr_data
        crc = zlib.crc32(b"IHDR" + bytes(ihdr_data)) & 0xFFFFFFFF
        base_png[29:33] = struct.pack(">I", crc)
        code_bomb, _, raw_bomb = self._upload(content=bytes(base_png), content_type="image/png")
        self.assertEqual(code_bomb, 422)
        self.assertEqual(json.loads(raw_bomb.decode("utf-8"))["error"]["code"], "invalid_image_dimensions")

        # Validates storage secret config rejects public keys and orphan secret keys cleanly
        with self.assertRaises(ValueError):
            get_settings(
                env_file=None,
                app_env="testing",
                supabase_url=TEST_SUPABASE_URL,
                supabase_publishable_key=TEST_PUBLISHABLE_KEY,
                supabase_secret_key="sb_publishable_wrong_placement",
            )
        with self.assertRaises(ValueError):
            get_settings(
                env_file=None,
                app_env="testing",
                supabase_secret_key=TEST_SECRET_KEY,
            )
