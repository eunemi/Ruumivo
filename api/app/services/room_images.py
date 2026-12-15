"""Domain orchestration for secure room image upload, retrieval, replacement, and deletion."""

from __future__ import annotations

from uuid import UUID

from app.core.errors import (
    DatabaseServiceUnavailableError,
    ImageStateConflictError,
    ImageUploadFailedError,
    ProjectNotFoundError,
    ProjectStateConflictError,
    RoomImageNotFoundError,
    RoomNotFoundError,
)
from app.core.logging import get_logger
from app.integrations.storage import (
    RoomImageStorageGateway,
    build_room_image_path,
    is_valid_owned_room_image_path,
)
from app.repositories.projects import ProjectRepository
from app.repositories.rooms import RoomRepository
from app.schemas.projects import ProjectResponse
from app.schemas.room_images import RoomImageUploadResponse, RoomImageUrlResponse
from app.schemas.rooms import RoomResponse
from app.services.image_processing import ProcessedRoomImage

_logger = get_logger("ruumivo.api.services.room_images")


class RoomImageService:
    """Enforces RLS ownership, lifecycle locks, CAS swaps, signed URL TTL, and safe cleanup."""

    def __init__(
        self,
        *,
        project_repository: ProjectRepository,
        room_repository: RoomRepository,
        storage_gateway: RoomImageStorageGateway,
        signed_url_ttl_seconds: int,
        bucket_name: str,
    ) -> None:
        self._project_repo = project_repository
        self._room_repo = room_repository
        self._storage = storage_gateway
        self._signed_url_ttl = signed_url_ttl_seconds
        self._bucket = bucket_name

    async def _require_owned_project(
        self,
        *,
        user_id: UUID,
        project_id: UUID,
    ) -> ProjectResponse:
        project = await self._project_repo.get_project_by_id(
            user_id=user_id,
            project_id=project_id,
        )
        if project is None:
            raise ProjectNotFoundError()
        return project

    async def _require_owned_room(
        self,
        *,
        user_id: UUID,
        project_id: UUID,
        room_id: UUID,
        require_writable_project: bool,
    ) -> RoomResponse:
        project = await self._require_owned_project(user_id=user_id, project_id=project_id)
        if require_writable_project and project.status == "archived":
            raise ProjectStateConflictError(
                message="Archived projects are read-only. Restore the project before modifying room photos."
            )
        room = await self._room_repo.get_room_by_id(
            project_id=project_id,
            room_id=room_id,
        )
        if room is None:
            raise RoomNotFoundError()
        return room

    async def prepare_upload(
        self,
        *,
        user_id: UUID,
        project_id: UUID,
        room_id: UUID,
    ) -> RoomResponse:
        """Verifies caller ownership, writable project state, and storage readiness pre-stream."""
        room = await self._require_owned_room(
            user_id=user_id,
            project_id=project_id,
            room_id=room_id,
            require_writable_project=True,
        )
        self._storage.ensure_configured()
        return room

    async def _compensate_unreferenced_upload(
        self,
        *,
        user_id: UUID,
        project_id: UUID,
        room_id: UUID,
        object_path: str,
    ) -> None:
        removed = await self._storage.remove_room_image(
            user_id=user_id,
            project_id=project_id,
            room_id=room_id,
            object_path=object_path,
        )
        if not removed:
            _logger.warning(
                "Orphaned room image cleanup required (reason=db_commit_failed, bucket=%s, "
                "project_id=%s, room_id=%s, object_path=%s)",
                self._bucket,
                project_id,
                room_id,
                object_path,
            )

    async def complete_upload(
        self,
        *,
        user_id: UUID,
        project_id: UUID,
        room_id: UUID,
        expected_old_path: str | None,
        processed: ProcessedRoomImage,
    ) -> tuple[RoomImageUploadResponse, bool]:
        """Uploads normalized JPEG, commits CAS DB reference, and cleans up superseded objects."""
        self._storage.ensure_configured()
        new_path = build_room_image_path(
            user_id=user_id,
            project_id=project_id,
            room_id=room_id,
        )

        await self._storage.upload_room_jpeg(
            user_id=user_id,
            project_id=project_id,
            room_id=room_id,
            object_path=new_path,
            jpeg_bytes=processed.data,
        )

        try:
            cas_result = await self._storage.set_room_original_image_path(
                user_id=user_id,
                project_id=project_id,
                room_id=room_id,
                new_path=new_path,
                expected_old_path=expected_old_path,
            )
        except Exception:
            await self._compensate_unreferenced_upload(
                user_id=user_id,
                project_id=project_id,
                room_id=room_id,
                object_path=new_path,
            )
            raise

        if cas_result.outcome != "updated":
            await self._compensate_unreferenced_upload(
                user_id=user_id,
                project_id=project_id,
                room_id=room_id,
                object_path=new_path,
            )
            if cas_result.outcome == "conflict":
                raise ImageStateConflictError()
            if cas_result.outcome == "project_archived":
                raise ProjectStateConflictError(
                    message="Archived projects are read-only. Restore the project before modifying room photos."
                )
            if cas_result.outcome == "not_found":
                raise RoomNotFoundError()
            raise ImageUploadFailedError(message="Rejected invalid storage path assignment.")

        if cas_result.updated_at is None:
            raise DatabaseServiceUnavailableError()

        previous_path = cas_result.previous_path
        replaced = previous_path is not None
        if previous_path and previous_path != new_path:
            if is_valid_owned_room_image_path(
                previous_path,
                user_id=user_id,
                project_id=project_id,
                room_id=room_id,
            ):
                removed_old = await self._storage.remove_room_image(
                    user_id=user_id,
                    project_id=project_id,
                    room_id=room_id,
                    object_path=previous_path,
                )
                if not removed_old:
                    _logger.warning(
                        "Orphaned previous room image cleanup required (reason=replacement_cleanup_failed, "
                        "bucket=%s, project_id=%s, room_id=%s, object_path=%s)",
                        self._bucket,
                        project_id,
                        room_id,
                        previous_path,
                    )

        _logger.info(
            "Room photograph saved (project_id=%s, room_id=%s, replaced=%s, width=%d, height=%d, size_bytes=%d)",
            project_id,
            room_id,
            replaced,
            processed.width,
            processed.height,
            processed.size_bytes,
        )
        return (
            RoomImageUploadResponse(
                room_id=room_id,
                has_image=True,
                width=processed.width,
                height=processed.height,
                content_type="image/jpeg",
                size_bytes=processed.size_bytes,
                updated_at=cas_result.updated_at,
            ),
            replaced,
        )

    async def get_signed_image_url(
        self,
        *,
        user_id: UUID,
        project_id: UUID,
        room_id: UUID,
    ) -> RoomImageUrlResponse:
        """Returns a short-lived signed URL after verifying ownership and canonical path integrity."""
        room = await self._require_owned_room(
            user_id=user_id,
            project_id=project_id,
            room_id=room_id,
            require_writable_project=False,
        )
        self._storage.ensure_configured()

        object_path = room.original_image_path
        if not object_path:
            raise RoomImageNotFoundError()

        if not is_valid_owned_room_image_path(
            object_path,
            user_id=user_id,
            project_id=project_id,
            room_id=room_id,
        ):
            _logger.warning(
                "Blocked retrieval for non-canonical room object path (project_id=%s, room_id=%s)",
                project_id,
                room_id,
            )
            raise RoomImageNotFoundError()

        signed_url = await self._storage.create_signed_preview_url(
            user_id=user_id,
            project_id=project_id,
            room_id=room_id,
            object_path=object_path,
            expires_in=self._signed_url_ttl,
        )
        _logger.info(
            "Issued short-lived room image preview URL (project_id=%s, room_id=%s, expires_in=%d)",
            project_id,
            room_id,
            self._signed_url_ttl,
        )
        return RoomImageUrlResponse(
            room_id=room_id,
            image_url=signed_url,
            expires_in=self._signed_url_ttl,
        )

    async def delete_room_image(
        self,
        *,
        user_id: UUID,
        project_id: UUID,
        room_id: UUID,
    ) -> None:
        """Atomically clears DB reference first, then safely removes the verified storage object."""
        room = await self._require_owned_room(
            user_id=user_id,
            project_id=project_id,
            room_id=room_id,
            require_writable_project=True,
        )
        self._storage.ensure_configured()

        current_path = room.original_image_path
        if current_path is None:
            return None

        cas_result = await self._storage.clear_room_original_image_path(
            user_id=user_id,
            project_id=project_id,
            room_id=room_id,
            expected_path=current_path,
        )
        if cas_result.outcome == "already_empty":
            return None
        if cas_result.outcome == "conflict":
            raise ImageStateConflictError()
        if cas_result.outcome == "project_archived":
            raise ProjectStateConflictError(
                message="Archived projects are read-only. Restore the project before removing room photos."
            )
        if cas_result.outcome == "not_found":
            raise RoomNotFoundError()

        cleared_path = cas_result.cleared_path
        if cleared_path and is_valid_owned_room_image_path(
            cleared_path,
            user_id=user_id,
            project_id=project_id,
            room_id=room_id,
        ):
            removed = await self._storage.remove_room_image(
                user_id=user_id,
                project_id=project_id,
                room_id=room_id,
                object_path=cleared_path,
            )
            if not removed:
                _logger.warning(
                    "Orphaned room image cleanup required (reason=removal_cleanup_failed, "
                    "bucket=%s, project_id=%s, room_id=%s, object_path=%s)",
                    self._bucket,
                    project_id,
                    room_id,
                    cleared_path,
                )
        elif cleared_path:
            _logger.warning(
                "Skipped Storage deletion for legacy/non-canonical path after DB clear (project_id=%s, room_id=%s)",
                project_id,
                room_id,
            )

        _logger.info(
            "Removed room photograph reference (project_id=%s, room_id=%s)",
            project_id,
            room_id,
        )
        return None
