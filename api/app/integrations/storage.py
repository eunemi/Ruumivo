"""Trusted Supabase Storage and atomic CAS RPC gateway for private room photographs."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
import re
from typing import Any, Literal
from uuid import UUID, uuid4

import httpx
from postgrest.exceptions import APIError as PostgrestAPIError
from storage3.exceptions import StorageApiError
from supabase import AsyncClient

from app.core.config import Settings
from app.core.errors import (
    DatabaseServiceUnavailableError,
    ImageUploadFailedError,
    RoomImageNotFoundError,
    StorageServiceUnavailableError,
)
from app.core.logging import get_logger
from app.integrations.supabase import create_storage_admin_supabase_client

_logger = get_logger("ruumivo.api.integrations.storage")

_UUID_LOWER_RE = r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}"
_CANONICAL_ROOM_IMAGE_RE = re.compile(
    rf"^(?P<user_id>{_UUID_LOWER_RE})/(?P<project_id>{_UUID_LOWER_RE})/"
    rf"(?P<room_id>{_UUID_LOWER_RE})/(?P<file_id>{_UUID_LOWER_RE})\.jpg$",
    flags=re.IGNORECASE,
)

SetImageOutcome = Literal[
    "updated",
    "conflict",
    "project_archived",
    "not_found",
    "invalid_path",
    "invalid_argument",
]
ClearImageOutcome = Literal[
    "cleared",
    "already_empty",
    "conflict",
    "project_archived",
    "not_found",
]


@dataclass(frozen=True, slots=True)
class SetRoomImageResult:
    """Result returned by atomic set_room_original_image_path RPC."""

    outcome: SetImageOutcome
    previous_path: str | None
    updated_at: datetime | None


@dataclass(frozen=True, slots=True)
class ClearRoomImageResult:
    """Result returned by atomic clear_room_original_image_path RPC."""

    outcome: ClearImageOutcome
    cleared_path: str | None


def build_room_image_path(*, user_id: UUID, project_id: UUID, room_id: UUID) -> str:
    """Generates a collision-resistant server-controlled private Storage key."""
    return f"{user_id}/{project_id}/{room_id}/{uuid4()}.jpg"


def is_valid_owned_room_image_path(
    object_path: str | None,
    *,
    user_id: UUID,
    project_id: UUID,
    room_id: UUID,
) -> bool:
    """Verifies object_path matches the exact user/project/room UUID hierarchy and .jpg filename."""
    if not object_path or ".." in object_path or object_path.startswith("/"):
        return False
    match = _CANONICAL_ROOM_IMAGE_RE.fullmatch(object_path)
    if match is None:
        return False
    return (
        UUID(match.group("user_id")) == user_id
        and UUID(match.group("project_id")) == project_id
        and UUID(match.group("room_id")) == room_id
    )


class RoomImageStorageGateway:
    """Encapsulates private bucket operations and CAS image path RPCs using server credentials."""

    def __init__(
        self,
        *,
        settings: Settings,
        http_client: httpx.AsyncClient | None = None,
    ) -> None:
        self._settings = settings
        self._http_client = http_client
        self._admin_client: AsyncClient | None = None

    def ensure_configured(self) -> None:
        """Fails closed cleanly when server-side storage credentials are absent."""
        if not self._settings.is_storage_admin_configured:
            raise StorageServiceUnavailableError(
                message="Room photograph storage service is not configured."
            )

    async def _get_admin_client(self) -> AsyncClient:
        if self._admin_client is None:
            self._admin_client = await create_storage_admin_supabase_client(
                self._settings,
                http_client=self._http_client,
            )
        return self._admin_client

    async def upload_room_jpeg(
        self,
        *,
        user_id: UUID,
        project_id: UUID,
        room_id: UUID,
        object_path: str,
        jpeg_bytes: bytes,
    ) -> None:
        """Uploads normalized JPEG bytes cleanly into the private room-originals bucket."""
        if not is_valid_owned_room_image_path(
            object_path,
            user_id=user_id,
            project_id=project_id,
            room_id=room_id,
        ):
            raise ImageUploadFailedError(message="Rejected invalid storage object path.")

        client = await self._get_admin_client()
        bucket = self._settings.room_originals_bucket
        ttl = str(self._settings.room_image_signed_url_ttl_seconds)
        try:
            await client.storage.from_(bucket).upload(
                object_path,
                jpeg_bytes,
                file_options={
                    "content-type": "image/jpeg",
                    "cache-control": ttl,
                    "upsert": "false",
                },
            )
        except StorageApiError as exc:
            _logger.error(
                "Room image upload failed in Storage (bucket=%s, code=%s, status=%s)",
                bucket,
                exc.code or "unknown",
                exc.status,
            )
            raise ImageUploadFailedError() from exc
        except (httpx.TimeoutException, httpx.RequestError) as exc:
            _logger.error(
                "Room image upload transport error (bucket=%s, error=%s)",
                bucket,
                type(exc).__name__,
            )
            raise StorageServiceUnavailableError() from exc

    async def create_signed_preview_url(
        self,
        *,
        user_id: UUID,
        project_id: UUID,
        room_id: UUID,
        object_path: str,
        expires_in: int,
    ) -> str:
        """Generates a short-lived signed URL for an authorized room object without logging URLs."""
        if not is_valid_owned_room_image_path(
            object_path,
            user_id=user_id,
            project_id=project_id,
            room_id=room_id,
        ):
            raise RoomImageNotFoundError()

        client = await self._get_admin_client()
        bucket = self._settings.room_originals_bucket
        try:
            signed_resp = await client.storage.from_(bucket).create_signed_url(
                object_path,
                expires_in,
            )
        except StorageApiError as exc:
            status_str = str(exc.status or "")
            code_str = str(exc.code or "").lower()
            if status_str == "404" or "not_found" in code_str or "not found" in code_str:
                _logger.warning(
                    "Referenced room image object missing from Storage (room_id=%s)",
                    room_id,
                )
                raise RoomImageNotFoundError() from exc
            _logger.error(
                "Room signed URL generation failed (bucket=%s, code=%s, status=%s)",
                bucket,
                exc.code or "unknown",
                exc.status,
            )
            raise StorageServiceUnavailableError() from exc
        except (httpx.TimeoutException, httpx.RequestError) as exc:
            _logger.error(
                "Room signed URL transport error (bucket=%s, error=%s)",
                bucket,
                type(exc).__name__,
            )
            raise StorageServiceUnavailableError() from exc

        url_value = (
            signed_resp.get("signedUrl") or signed_resp.get("signedURL")
            if isinstance(signed_resp, dict)
            else None
        )
        if not isinstance(url_value, str) or not url_value.startswith(("http://", "https://")):
            _logger.error("Unexpected empty or malformed signed URL response (room_id=%s)", room_id)
            raise StorageServiceUnavailableError()
        return url_value

    async def remove_room_image(
        self,
        *,
        user_id: UUID,
        project_id: UUID,
        room_id: UUID,
        object_path: str,
    ) -> bool:
        """Deletes a single verified object key from Storage; returns False if cleanup fails."""
        if not is_valid_owned_room_image_path(
            object_path,
            user_id=user_id,
            project_id=project_id,
            room_id=room_id,
        ):
            return False

        client = await self._get_admin_client()
        bucket = self._settings.room_originals_bucket
        try:
            await client.storage.from_(bucket).remove([object_path])
            return True
        except StorageApiError as exc:
            _logger.warning(
                "Room image Storage delete failed (bucket=%s, code=%s, status=%s)",
                bucket,
                exc.code or "unknown",
                exc.status,
            )
            return False
        except (httpx.TimeoutException, httpx.RequestError) as exc:
            _logger.warning(
                "Room image Storage delete transport error (bucket=%s, error=%s)",
                bucket,
                type(exc).__name__,
            )
            return False

    async def set_room_original_image_path(
        self,
        *,
        user_id: UUID,
        project_id: UUID,
        room_id: UUID,
        new_path: str,
        expected_old_path: str | None,
    ) -> SetRoomImageResult:
        """Executes atomic CAS update of rooms.original_image_path via trusted RPC."""
        client = await self._get_admin_client()
        try:
            response = await client.rpc(
                "set_room_original_image_path",
                {
                    "p_user_id": str(user_id),
                    "p_project_id": str(project_id),
                    "p_room_id": str(room_id),
                    "p_new_path": new_path,
                    "p_expected_old_path": expected_old_path,
                },
            ).execute()
        except PostgrestAPIError as exc:
            _logger.error(
                "CAS set_room_original_image_path failed (code=%s)",
                exc.code or "unknown",
            )
            raise DatabaseServiceUnavailableError() from exc
        except (httpx.TimeoutException, httpx.RequestError) as exc:
            _logger.error(
                "CAS set_room_original_image_path transport error (%s)",
                type(exc).__name__,
            )
            raise DatabaseServiceUnavailableError() from exc

        data: Any = response.data if response is not None else None
        if not isinstance(data, dict):
            _logger.error("Unexpected payload from set_room_original_image_path RPC")
            raise DatabaseServiceUnavailableError()

        outcome = data.get("outcome")
        if outcome not in {
            "updated",
            "conflict",
            "project_archived",
            "not_found",
            "invalid_path",
            "invalid_argument",
        }:
            _logger.error("Unrecognized outcome from set_room_original_image_path RPC")
            raise DatabaseServiceUnavailableError()

        raw_prev = data.get("previous_path")
        prev_path = str(raw_prev) if isinstance(raw_prev, str) and raw_prev else None
        raw_ts = data.get("updated_at")
        parsed_ts = datetime.fromisoformat(raw_ts) if isinstance(raw_ts, str) else None
        return SetRoomImageResult(
            outcome=outcome,
            previous_path=prev_path,
            updated_at=parsed_ts,
        )

    async def clear_room_original_image_path(
        self,
        *,
        user_id: UUID,
        project_id: UUID,
        room_id: UUID,
        expected_path: str | None,
    ) -> ClearRoomImageResult:
        """Executes atomic CAS clear of rooms.original_image_path via trusted RPC."""
        client = await self._get_admin_client()
        try:
            response = await client.rpc(
                "clear_room_original_image_path",
                {
                    "p_user_id": str(user_id),
                    "p_project_id": str(project_id),
                    "p_room_id": str(room_id),
                    "p_expected_path": expected_path,
                },
            ).execute()
        except PostgrestAPIError as exc:
            _logger.error(
                "CAS clear_room_original_image_path failed (code=%s)",
                exc.code or "unknown",
            )
            raise DatabaseServiceUnavailableError() from exc
        except (httpx.TimeoutException, httpx.RequestError) as exc:
            _logger.error(
                "CAS clear_room_original_image_path transport error (%s)",
                type(exc).__name__,
            )
            raise DatabaseServiceUnavailableError() from exc

        data: Any = response.data if response is not None else None
        if not isinstance(data, dict):
            _logger.error("Unexpected payload from clear_room_original_image_path RPC")
            raise DatabaseServiceUnavailableError()

        outcome = data.get("outcome")
        if outcome not in {
            "cleared",
            "already_empty",
            "conflict",
            "project_archived",
            "not_found",
        }:
            _logger.error("Unrecognized outcome from clear_room_original_image_path RPC")
            raise DatabaseServiceUnavailableError()

        raw_cleared = data.get("cleared_path")
        cleared_path = str(raw_cleared) if isinstance(raw_cleared, str) and raw_cleared else None
        return ClearRoomImageResult(outcome=outcome, cleared_path=cleared_path)

    async def read_room_image_bytes(
        self,
        *,
        user_id: UUID,
        project_id: UUID,
        room_id: UUID,
        object_path: str,
    ) -> bytes:
        """Downloads verified private room photograph bytes directly from `room-originals`."""
        if not is_valid_owned_room_image_path(
            object_path,
            user_id=user_id,
            project_id=project_id,
            room_id=room_id,
        ):
            raise RoomImageNotFoundError()

        client = await self._get_admin_client()
        bucket = self._settings.room_originals_bucket
        try:
            payload = await client.storage.from_(bucket).download(object_path)
        except StorageApiError as exc:
            status_str = str(exc.status or "")
            code_str = str(exc.code or "").lower()
            if status_str == "404" or "not_found" in code_str or "not found" in code_str:
                raise RoomImageNotFoundError() from exc
            _logger.error(
                "Room image download failed (bucket=%s, code=%s, status=%s)",
                bucket,
                exc.code or "unknown",
                exc.status,
            )
            raise StorageServiceUnavailableError() from exc
        except (httpx.TimeoutException, httpx.RequestError) as exc:
            _logger.error(
                "Room image download transport error (bucket=%s, error=%s)",
                bucket,
                type(exc).__name__,
            )
            raise StorageServiceUnavailableError() from exc

        if not isinstance(payload, (bytes, bytearray)) or not payload:
            raise RoomImageNotFoundError()
        data = bytes(payload)
        if len(data) > self._settings.room_image_max_bytes:
            raise StorageServiceUnavailableError(
                message="Stored room photograph exceeds configured read limit."
            )
        return data
