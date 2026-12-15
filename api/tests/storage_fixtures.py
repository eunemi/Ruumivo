"""Test-only stateful mock for private room-originals Storage, trust boundaries, and CAS RPCs."""

from datetime import UTC, datetime, timedelta
import io
import json
import re
from typing import Any
import uuid

import httpx
from PIL import Image

from tests.jwt_fixtures import TEST_PUBLISHABLE_KEY, TEST_SUPABASE_URL
from tests.room_fixtures import MockRoomsSupabaseBackend

TEST_SECRET_KEY = "sb_secret_test_storage_admin_key_value"

_UUID_LOWER_RE = r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}"
_CANONICAL_PATH_RE = re.compile(
    rf"^(?P<user_id>{_UUID_LOWER_RE})/(?P<project_id>{_UUID_LOWER_RE})/"
    rf"(?P<room_id>{_UUID_LOWER_RE})/(?P<file_id>{_UUID_LOWER_RE})\.jpg$",
    flags=re.IGNORECASE,
)


def make_synthetic_image_bytes(
    *,
    fmt: str = "JPEG",
    size: tuple[int, int] = (640, 480),
    mode: str = "RGB",
    color: tuple[int, ...] = (196, 152, 118),
    exif_orientation: int | None = None,
    with_gps: bool = False,
    comment: bytes | None = None,
) -> bytes:
    """Creates deterministic synthetic images in memory without real customer photos."""
    img = Image.new(mode, size, color)
    buf = io.BytesIO()
    save_kwargs: dict[str, Any] = {"format": fmt}

    if fmt == "JPEG":
        exif = Image.Exif()
        if exif_orientation is not None:
            exif[0x0112] = exif_orientation
        if with_gps:
            exif[0x010F] = "TestCamera"
            exif[0x8825] = {
                1: "N",
                2: (28.0, 36.0, 0.0),
                3: "E",
                4: (77.0, 12.0, 0.0),
            }
        if len(exif) > 0:
            save_kwargs["exif"] = exif.tobytes()
        if comment is not None:
            save_kwargs["comment"] = comment

    try:
        img.save(buf, **save_kwargs)
    finally:
        img.close()
    return buf.getvalue()


def make_animated_webp_bytes(size: tuple[int, int] = (320, 320)) -> bytes:
    """Creates a multi-frame animated WebP image for rejection tests."""
    frame1 = Image.new("RGB", size, (120, 140, 160))
    frame2 = Image.new("RGB", size, (160, 140, 120))
    buf = io.BytesIO()
    try:
        frame1.save(
            buf,
            format="WEBP",
            save_all=True,
            append_images=[frame2],
            duration=100,
            loop=0,
        )
    finally:
        frame1.close()
        frame2.close()
    return buf.getvalue()


def build_multipart_body(
    *,
    field_name: str = "file",
    filename: str = "room.jpg",
    content: bytes = b"",
    content_type: str = "image/jpeg",
    extra_fields: dict[str, str] | None = None,
) -> tuple[bytes, str]:
    """Encodes a standard multipart/form-data request payload with boundary."""
    boundary = f"ruumivoBoundary{uuid.uuid4().hex}"
    chunks: list[bytes] = []
    if extra_fields:
        for k, v in extra_fields.items():
            chunks.append(
                (
                    f"--{boundary}\r\n"
                    f'Content-Disposition: form-data; name="{k}"\r\n\r\n'
                    f"{v}\r\n"
                ).encode("utf-8")
            )
    if field_name:
        chunks.append(
            (
                f"--{boundary}\r\n"
                f'Content-Disposition: form-data; name="{field_name}"; filename="{filename}"\r\n'
                f"Content-Type: {content_type}\r\n\r\n"
            ).encode("utf-8")
            + content
            + b"\r\n"
        )
    chunks.append(f"--{boundary}--\r\n".encode("utf-8"))
    return b"".join(chunks), f"multipart/form-data; boundary={boundary}"


class MockRoomStorageSupabaseBackend(MockRoomsSupabaseBackend):
    """Simulates private room-originals bucket, trusted CAS RPCs, and failure/race hooks."""

    def __init__(self, keypair: Any) -> None:
        super().__init__(keypair)
        self.storage_objects: dict[str, dict[str, Any]] = {}
        self.storage_max_bytes = 15 * 1024 * 1024
        self.force_storage_upload_fail = False
        self.force_storage_sign_fail = False
        self.force_storage_remove_fail = False
        self.force_cas_rpc_fail = False
        self.pre_cas_rpc_hook: Any = None
        self.pre_storage_upload_hook: Any = None
        self.removed_paths_log: list[str] = []

    def _is_admin_secret_request(self, request: httpx.Request) -> bool:
        return (
            request.headers.get("apikey") == TEST_SECRET_KEY
            and request.headers.get("authorization") == f"Bearer {TEST_SECRET_KEY}"
        )

    def seed_room_with_image(
        self,
        *,
        user_id: str,
        project_id: str,
        name: str = "Living Room",
        room_type: str = "living_room",
        seed_storage_object: bool = True,
        object_path: str | None = None,
    ) -> tuple[dict[str, Any], str]:
        rid = str(uuid.uuid4())
        obj_path = object_path or f"{user_id}/{project_id}/{rid}/{uuid.uuid4()}.jpg"
        room = self.seed_room(
            room_id=rid,
            project_id=project_id,
            name=name,
            room_type=room_type,
            original_image_path=obj_path,
        )
        if seed_storage_object:
            self.storage_objects[obj_path] = {
                "bytes": make_synthetic_image_bytes(size=(800, 600)),
                "content_type": "image/jpeg",
                "user_id": user_id,
            }
        return room, obj_path

    async def handle_request(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path.endswith("/.well-known/jwks.json"):
            return httpx.Response(200, json={"keys": [self.keypair.to_jwk()]})

        if self.force_timeout:
            raise httpx.ReadTimeout("Simulated DB timeout", request=request)

        if path.startswith("/storage/v1/object/"):
            return await self._handle_storage_request(request, path)

        if path.endswith("/rest/v1/rpc/set_room_original_image_path"):
            return await self._handle_set_image_rpc(request)

        if path.endswith("/rest/v1/rpc/clear_room_original_image_path"):
            return await self._handle_clear_image_rpc(request)

        if path.endswith("/rest/v1/rooms") and request.method.upper() in ("POST", "PATCH"):
            raw = json.loads(request.content.decode("utf-8")) if request.content else {}
            if "original_image_path" in raw and not self._is_admin_secret_request(request):
                return httpx.Response(
                    403,
                    json={
                        "code": "42501",
                        "message": "original_image_path cannot be modified directly via client API.",
                    },
                )

        return await super().handle_request(request)

    async def _handle_storage_request(
        self,
        request: httpx.Request,
        path: str,
    ) -> httpx.Response:
        if not self._is_admin_secret_request(request):
            return httpx.Response(
                403,
                json={
                    "statusCode": "403",
                    "error": "Unauthorized",
                    "message": "new row violates row-level security policy",
                },
            )

        sign_prefix = "/storage/v1/object/sign/room-originals/"
        obj_prefix = "/storage/v1/object/room-originals/"
        delete_bucket_path = "/storage/v1/object/room-originals"

        if request.method.upper() == "POST" and path.startswith(sign_prefix):
            object_path = path[len(sign_prefix) :]
            if self.force_storage_sign_fail:
                return httpx.Response(
                    500,
                    json={"statusCode": "500", "error": "InternalError", "message": "sign error"},
                )
            if object_path not in self.storage_objects:
                return httpx.Response(
                    404,
                    json={"statusCode": "404", "error": "not_found", "message": "Object not found"},
                )
            body = json.loads(request.content.decode("utf-8")) if request.content else {}
            expires = str(body.get("expiresIn", "300"))
            signed_rel = f"/object/sign/room-originals/{object_path}?token=mock_{expires}_{uuid.uuid4().hex}"
            return httpx.Response(200, json={"signedURL": signed_rel})

        if request.method.upper() == "POST" and path.startswith(obj_prefix):
            object_path = path[len(obj_prefix) :]
            if self.pre_storage_upload_hook is not None:
                self.pre_storage_upload_hook(object_path)
            if self.force_storage_upload_fail:
                return httpx.Response(
                    500,
                    json={"statusCode": "500", "error": "UploadError", "message": "storage write failed"},
                )
            if object_path in self.storage_objects and request.headers.get("x-upsert") != "true":
                return httpx.Response(
                    409,
                    json={"statusCode": "409", "error": "Duplicate", "message": "The resource already exists"},
                )
            raw_body = request.content or b""
            if len(raw_body) > self.storage_max_bytes + 4096:
                return httpx.Response(
                    413,
                    json={"statusCode": "413", "error": "PayloadTooLarge", "message": "Max object size exceeded"},
                )
            self.storage_objects[object_path] = {
                "bytes": raw_body,
                "content_type": "image/jpeg",
            }
            return httpx.Response(200, json={"Key": f"room-originals/{object_path}"})

        if request.method.upper() == "DELETE" and path == delete_bucket_path:
            if self.force_storage_remove_fail:
                return httpx.Response(
                    500,
                    json={"statusCode": "500", "error": "DeleteError", "message": "remove failed"},
                )
            body = json.loads(request.content.decode("utf-8")) if request.content else {}
            removed_items: list[dict[str, Any]] = []
            for p in body.get("prefixes", []):
                self.removed_paths_log.append(p)
                if p in self.storage_objects:
                    self.storage_objects.pop(p, None)
                    removed_items.append({"name": p})
            return httpx.Response(200, json=removed_items)

        return httpx.Response(404, json={"statusCode": "404", "error": "NotFound", "message": "Unknown route"})

    async def _handle_set_image_rpc(self, request: httpx.Request) -> httpx.Response:
        if not self._is_admin_secret_request(request):
            return httpx.Response(403, json={"code": "42501", "message": "permission denied for function"})
        if self.rpc_missing:
            return httpx.Response(404, json={"code": "PGRST202", "message": "Function not found"})

        body = json.loads(request.content.decode("utf-8")) if request.content else {}
        uid = body.get("p_user_id")
        pid = body.get("p_project_id")
        rid = body.get("p_room_id")
        new_path = body.get("p_new_path")
        expected_old = body.get("p_expected_old_path")

        if self.pre_cas_rpc_hook is not None:
            self.pre_cas_rpc_hook("set_room_original_image_path", uid, pid, rid, new_path)

        if self.force_cas_rpc_fail:
            return httpx.Response(500, json={"code": "XX000", "message": "Forced CAS DB error"})

        if not (isinstance(uid, str) and isinstance(pid, str) and isinstance(rid, str) and isinstance(new_path, str)):
            return httpx.Response(200, json={"outcome": "invalid_argument", "previous_path": None, "updated_at": None})

        expected_prefix = f"{uid}/{pid}/{rid}/"
        if not new_path.startswith(expected_prefix) or ".." in new_path or not _CANONICAL_PATH_RE.fullmatch(new_path):
            return httpx.Response(200, json={"outcome": "invalid_path", "previous_path": None, "updated_at": None})

        proj = self.projects.get(pid)
        if proj is None or proj["user_id"] != uid:
            return httpx.Response(200, json={"outcome": "not_found", "previous_path": None, "updated_at": None})
        if proj["status"] == "archived":
            return httpx.Response(200, json={"outcome": "project_archived", "previous_path": None, "updated_at": None})

        room = self.rooms.get(rid)
        if room is None or room["project_id"] != pid:
            return httpx.Response(200, json={"outcome": "not_found", "previous_path": None, "updated_at": None})

        current = room["original_image_path"]
        if current != expected_old:
            return httpx.Response(200, json={"outcome": "conflict", "previous_path": current, "updated_at": None})

        ts = self._next_timestamp()
        room["original_image_path"] = new_path
        room["updated_at"] = ts
        return httpx.Response(
            200,
            json={"outcome": "updated", "previous_path": current, "updated_at": ts},
        )

    async def _handle_clear_image_rpc(self, request: httpx.Request) -> httpx.Response:
        if not self._is_admin_secret_request(request):
            return httpx.Response(403, json={"code": "42501", "message": "permission denied for function"})
        if self.rpc_missing:
            return httpx.Response(404, json={"code": "PGRST202", "message": "Function not found"})

        body = json.loads(request.content.decode("utf-8")) if request.content else {}
        uid = body.get("p_user_id")
        pid = body.get("p_project_id")
        rid = body.get("p_room_id")
        expected = body.get("p_expected_path")

        if self.pre_cas_rpc_hook is not None:
            self.pre_cas_rpc_hook("clear_room_original_image_path", uid, pid, rid, expected)

        if self.force_cas_rpc_fail:
            return httpx.Response(500, json={"code": "XX000", "message": "Forced CAS clear DB error"})

        proj = self.projects.get(pid)
        if proj is None or proj["user_id"] != uid:
            return httpx.Response(200, json={"outcome": "not_found", "cleared_path": None, "updated_at": None})
        if proj["status"] == "archived":
            return httpx.Response(200, json={"outcome": "project_archived", "cleared_path": None, "updated_at": None})

        room = self.rooms.get(rid)
        if room is None or room["project_id"] != pid:
            return httpx.Response(200, json={"outcome": "not_found", "cleared_path": None, "updated_at": None})

        current = room["original_image_path"]
        if current is None:
            return httpx.Response(200, json={"outcome": "already_empty", "cleared_path": None, "updated_at": None})
        if expected is not None and current != expected:
            return httpx.Response(200, json={"outcome": "conflict", "cleared_path": None, "updated_at": None})

        ts = self._next_timestamp()
        room["original_image_path"] = None
        room["updated_at"] = ts
        return httpx.Response(
            200,
            json={"outcome": "cleared", "cleared_path": current, "updated_at": ts},
        )
