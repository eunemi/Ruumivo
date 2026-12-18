"""Private Supabase Storage gateway for generated interior design images (`generated-designs`)."""

from __future__ import annotations

import re
from uuid import UUID

import httpx
from storage3.exceptions import StorageApiError
from supabase import AsyncClient

from app.core.config import Settings
from app.core.errors import (
    GeneratedDesignNotFoundError,
    ImageUploadFailedError,
    StorageServiceUnavailableError,
)
from app.core.logging import get_logger
from app.integrations.supabase import create_storage_admin_supabase_client

_logger = get_logger("ruumivo.api.integrations.generated_design_storage")

_UUID_SEGMENT = r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}"
_CANONICAL_DESIGN_PATH_RE = re.compile(
    rf"^(?P<user_id>{_UUID_SEGMENT})/"
    rf"(?P<project_id>{_UUID_SEGMENT})/"
    rf"(?P<room_id>{_UUID_SEGMENT})/"
    rf"(?P<request_id>{_UUID_SEGMENT})/"
    rf"(?P<design_id>{_UUID_SEGMENT})\.(jpg|jpeg|png|webp)$",
    re.IGNORECASE,
)


def is_valid_generated_design_storage_path(
    object_path: str | None,
    *,
    user_id: UUID,
    project_id: UUID,
    room_id: UUID,
    generation_request_id: UUID,
    generated_design_id: UUID,
) -> bool:
    """Verifies exact canonical path matching `generated-designs` RLS & schema rules."""
    if not object_path or ".." in object_path or object_path.startswith("/"):
        return False
    match = _CANONICAL_DESIGN_PATH_RE.fullmatch(object_path)
    if match is None:
        return False
    return (
        match.group("user_id").lower() == str(user_id).lower()
        and match.group("project_id").lower() == str(project_id).lower()
        and match.group("room_id").lower() == str(room_id).lower()
        and match.group("request_id").lower() == str(generation_request_id).lower()
        and match.group("design_id").lower() == str(generated_design_id).lower()
    )


class GeneratedDesignStorageGateway:
    """Server-only `service_role` Storage client for private `generated-designs` objects."""

    def __init__(
        self,
        *,
        settings: Settings,
        admin_client: AsyncClient | None = None,
        http_client: httpx.AsyncClient | None = None,
    ) -> None:
        self._settings = settings
        self._admin_client = admin_client
        self._http_client = http_client

    async def _get_admin_client(self) -> AsyncClient:
        if self._admin_client is None:
            self._admin_client = await create_storage_admin_supabase_client(
                self._settings,
                http_client=self._http_client,
            )
        return self._admin_client

    async def close(self) -> None:
        if self._admin_client is not None:
            await self._admin_client.auth.close()

    async def upload_generated_design(
        self,
        *,
        user_id: UUID,
        project_id: UUID,
        room_id: UUID,
        generation_request_id: UUID,
        generated_design_id: UUID,
        object_path: str,
        image_bytes: bytes,
        content_type: str,
    ) -> None:
        """Uploads verified image bytes into private `generated-designs` with upsert disabled."""
        if not is_valid_generated_design_storage_path(
            object_path,
            user_id=user_id,
            project_id=project_id,
            room_id=room_id,
            generation_request_id=generation_request_id,
            generated_design_id=generated_design_id,
        ):
            raise ValueError("Refusing upload to non-canonical generated design object path.")

        client = await self._get_admin_client()
        bucket = self._settings.generated_designs_bucket
        try:
            await client.storage.from_(bucket).upload(
                object_path,
                image_bytes,
                file_options={
                    "content-type": content_type,
                    "cache-control": "private, max-age=3600",
                    "upsert": "false",
                },
            )
        except StorageApiError as exc:
            _logger.error(
                "Generated design upload failed (bucket=%s, design_id=%s, code=%s, status=%s)",
                bucket,
                generated_design_id,
                exc.code or "unknown",
                exc.status,
            )
            raise ImageUploadFailedError(
                message="Unable to store generated design image right now."
            ) from exc
        except (httpx.TimeoutException, httpx.RequestError) as exc:
            _logger.error(
                "Generated design upload transport error (bucket=%s, design_id=%s, error=%s)",
                bucket,
                generated_design_id,
                type(exc).__name__,
            )
            raise StorageServiceUnavailableError() from exc

    async def create_signed_download_url(
        self,
        *,
        user_id: UUID,
        project_id: UUID,
        room_id: UUID,
        generation_request_id: UUID,
        generated_design_id: UUID,
        object_path: str,
        expires_in_seconds: int | None = None,
    ) -> tuple[str, int]:
        """Generates short-lived signed retrieval URL after verification; never logs URL."""
        if not is_valid_generated_design_storage_path(
            object_path,
            user_id=user_id,
            project_id=project_id,
            room_id=room_id,
            generation_request_id=generation_request_id,
            generated_design_id=generated_design_id,
        ):
            raise GeneratedDesignNotFoundError()

        ttl = (
            expires_in_seconds
            if expires_in_seconds is not None
            else self._settings.generated_design_signed_url_ttl_seconds
        )
        ttl = max(30, min(ttl, 3600))

        client = await self._get_admin_client()
        bucket = self._settings.generated_designs_bucket
        try:
            signed_resp = await client.storage.from_(bucket).create_signed_url(
                object_path,
                ttl,
            )
        except StorageApiError as exc:
            status_str = str(exc.status or "")
            code_str = str(exc.code or "").lower()
            if status_str == "404" or "not_found" in code_str or "not found" in code_str:
                _logger.warning(
                    "Generated design object missing from Storage (design_id=%s)",
                    generated_design_id,
                )
                raise GeneratedDesignNotFoundError() from exc
            _logger.error(
                "Generated design signed URL generation failed (bucket=%s, code=%s, status=%s)",
                bucket,
                exc.code or "unknown",
                exc.status,
            )
            raise StorageServiceUnavailableError() from exc
        except (httpx.TimeoutException, httpx.RequestError) as exc:
            _logger.error(
                "Generated design signed URL transport error (bucket=%s, error=%s)",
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
            _logger.error(
                "Unexpected empty or malformed signed URL response (design_id=%s)",
                generated_design_id,
            )
            raise StorageServiceUnavailableError()
        return url_value, ttl

    async def object_exists(
        self,
        *,
        user_id: UUID,
        project_id: UUID,
        room_id: UUID,
        generation_request_id: UUID,
        generated_design_id: UUID,
        object_path: str,
    ) -> bool:
        """Checks Storage object existence safely without returning or logging any signed URL."""
        try:
            await self.create_signed_download_url(
                user_id=user_id,
                project_id=project_id,
                room_id=room_id,
                generation_request_id=generation_request_id,
                generated_design_id=generated_design_id,
                object_path=object_path,
                expires_in_seconds=30,
            )
            return True
        except GeneratedDesignNotFoundError:
            return False

    async def remove_generated_design(
        self,
        *,
        user_id: UUID,
        project_id: UUID,
        room_id: UUID,
        generation_request_id: UUID,
        generated_design_id: UUID,
        object_path: str,
    ) -> bool:
        """Deletes generated design object from private Storage; returns True when removed/absent."""
        if not is_valid_generated_design_storage_path(
            object_path,
            user_id=user_id,
            project_id=project_id,
            room_id=room_id,
            generation_request_id=generation_request_id,
            generated_design_id=generated_design_id,
        ):
            return False

        client = await self._get_admin_client()
        bucket = self._settings.generated_designs_bucket
        try:
            await client.storage.from_(bucket).remove([object_path])
            return True
        except StorageApiError as exc:
            status_str = str(exc.status or "")
            code_str = str(exc.code or "").lower()
            if status_str == "404" or "not_found" in code_str or "not found" in code_str:
                return True
            _logger.warning(
                "Generated design Storage delete failed (bucket=%s, design_id=%s, code=%s, status=%s)",
                bucket,
                generated_design_id,
                exc.code or "unknown",
                exc.status,
            )
            return False
        except (httpx.TimeoutException, httpx.RequestError) as exc:
            _logger.warning(
                "Generated design Storage delete transport error (bucket=%s, design_id=%s, error=%s)",
                bucket,
                generated_design_id,
                type(exc).__name__,
            )
            return False
