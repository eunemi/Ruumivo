"""Authenticated, RLS-verified Room Photograph Upload, Preview & Removal endpoints."""

from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Depends, Path, Request, Response, status
from supabase import AsyncClient

from app.core.config import Settings, get_settings
from app.core.errors import ErrorResponse
from app.dependencies.auth import get_current_user
from app.dependencies.database import get_user_supabase_client
from app.integrations.storage import RoomImageStorageGateway
from app.repositories.projects import ProjectRepository
from app.repositories.rooms import RoomRepository
from app.schemas.auth import AuthenticatedUser
from app.schemas.room_images import RoomImageUploadResponse, RoomImageUrlResponse
from app.services.image_processing import process_uploaded_room_image
from app.services.room_images import RoomImageService

router = APIRouter(
    prefix="/projects/{project_id}/rooms/{room_id}/image",
    tags=["room-images"],
)

_IMAGE_READ_RESPONSES: dict[int | str, dict[str, Any]] = {
    status.HTTP_401_UNAUTHORIZED: {
        "model": ErrorResponse,
        "description": "Authentication credentials missing, expired, or invalid.",
    },
    status.HTTP_403_FORBIDDEN: {
        "model": ErrorResponse,
        "description": "Verified token does not hold an authenticated user role.",
    },
    status.HTTP_404_NOT_FOUND: {
        "model": ErrorResponse,
        "description": "Project, room, or room photograph was not found or is inaccessible.",
    },
    status.HTTP_422_UNPROCESSABLE_CONTENT: {
        "model": ErrorResponse,
        "description": "Invalid UUID parameters.",
    },
    status.HTTP_503_SERVICE_UNAVAILABLE: {
        "model": ErrorResponse,
        "description": "Authentication, database, or private storage service unavailable.",
    },
}

_IMAGE_MUTATION_RESPONSES: dict[int | str, dict[str, Any]] = {
    **_IMAGE_READ_RESPONSES,
    status.HTTP_409_CONFLICT: {
        "model": ErrorResponse,
        "description": "Archived project state conflict or concurrent image state change.",
    },
    status.HTTP_413_CONTENT_TOO_LARGE: {
        "model": ErrorResponse,
        "description": "Uploaded file exceeds permitted byte limit.",
    },
    status.HTTP_415_UNSUPPORTED_MEDIA_TYPE: {
        "model": ErrorResponse,
        "description": "Uploaded format is unsupported (only JPEG, PNG, and WebP allowed).",
    },
    status.HTTP_422_UNPROCESSABLE_CONTENT: {
        "model": ErrorResponse,
        "description": "Invalid UUIDs, corrupted image bytes, or out-of-bounds dimensions.",
    },
}

_UPLOAD_OPENAPI_BODY: dict[str, Any] = {
    "requestBody": {
        "required": True,
        "content": {
            "multipart/form-data": {
                "schema": {
                    "type": "object",
                    "required": ["file"],
                    "properties": {
                        "file": {
                            "type": "string",
                            "format": "binary",
                            "description": "Room photograph in JPEG, PNG, or WebP format (max 15 MB).",
                        }
                    },
                }
            }
        },
    }
}


def _apply_private_cache_headers(response: Response) -> None:
    response.headers["Cache-Control"] = "private, no-store"
    response.headers["Pragma"] = "no-cache"


def _get_room_image_service(
    request: Request,
    db_client: Annotated[AsyncClient, Depends(get_user_supabase_client)],
) -> RoomImageService:
    app_settings: Settings = getattr(request.app.state, "settings", None) or get_settings()
    http_client = getattr(request.app.state, "supabase_http_client", None)
    return RoomImageService(
        project_repository=ProjectRepository(db_client),
        room_repository=RoomRepository(db_client),
        storage_gateway=RoomImageStorageGateway(
            settings=app_settings,
            http_client=http_client,
        ),
        signed_url_ttl_seconds=app_settings.room_image_signed_url_ttl_seconds,
        bucket_name=app_settings.room_originals_bucket,
    )


@router.post(
    "",
    response_model=RoomImageUploadResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Upload or replace a room photograph",
    description=(
        "Validates ownership and non-archived project state, streams multipart `file` under strict "
        "size bounds, decodes JPEG/PNG/WebP safely, strips EXIF/GPS/comments, normalizes orientation "
        "and dimensions (max 2048 px JPEG quality 90), uploads to private storage under "
        "`{user_id}/{project_id}/{room_id}/{uuid}.jpg`, atomically swaps `original_image_path`, and "
        "cleans up superseded objects. Returns `201` on initial upload or `200` on replacement."
    ),
    openapi_extra=_UPLOAD_OPENAPI_BODY,
    responses={
        status.HTTP_200_OK: {
            "model": RoomImageUploadResponse,
            "description": "Existing room photograph replaced cleanly.",
        },
        status.HTTP_201_CREATED: {
            "model": RoomImageUploadResponse,
            "description": "Initial room photograph uploaded and linked cleanly.",
        },
        **_IMAGE_MUTATION_RESPONSES,
    },
)
async def upload_room_image(
    project_id: Annotated[UUID, Path(description="Parent project UUID.")],
    room_id: Annotated[UUID, Path(description="Target room UUID.")],
    request: Request,
    response: Response,
    current_user: Annotated[AuthenticatedUser, Depends(get_current_user)],
    service: Annotated[RoomImageService, Depends(_get_room_image_service)],
) -> RoomImageUploadResponse:
    """Uploads or atomically replaces an owned room's normalized photograph."""
    _apply_private_cache_headers(response)
    settings: Settings = getattr(request.app.state, "settings", None) or get_settings()

    existing_room = await service.prepare_upload(
        user_id=current_user.user_id,
        project_id=project_id,
        room_id=room_id,
    )
    processed = await process_uploaded_room_image(request, settings=settings)
    result, replaced = await service.complete_upload(
        user_id=current_user.user_id,
        project_id=project_id,
        room_id=room_id,
        expected_old_path=existing_room.original_image_path,
        processed=processed,
    )
    response.status_code = status.HTTP_200_OK if replaced else status.HTTP_201_CREATED
    return result


@router.get(
    "",
    response_model=RoomImageUrlResponse,
    status_code=status.HTTP_200_OK,
    summary="Retrieve short-lived room photograph preview URL",
    description=(
        "Verifies caller ownership (draft, active, and archived read access) and issues a private "
        "short-lived signed Storage URL (`expires_in` default `300s`). Returns 404 if missing or inaccessible."
    ),
    responses=_IMAGE_READ_RESPONSES,
)
async def get_room_image(
    project_id: Annotated[UUID, Path(description="Parent project UUID.")],
    room_id: Annotated[UUID, Path(description="Target room UUID.")],
    response: Response,
    current_user: Annotated[AuthenticatedUser, Depends(get_current_user)],
    service: Annotated[RoomImageService, Depends(_get_room_image_service)],
) -> RoomImageUrlResponse:
    """Generates a short-lived signed preview URL for the caller's authorized room photograph."""
    _apply_private_cache_headers(response)
    return await service.get_signed_image_url(
        user_id=current_user.user_id,
        project_id=project_id,
        room_id=room_id,
    )


@router.delete(
    "",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Remove a room photograph",
    description=(
        "Enforces ownership and non-archived project state, atomically clears `original_image_path` "
        "when matching expected state, and deletes the underlying private Storage object cleanly. "
        "Idempotent across repeated DELETE requests."
    ),
    responses=_IMAGE_READ_RESPONSES | {
        status.HTTP_409_CONFLICT: _IMAGE_MUTATION_RESPONSES[status.HTTP_409_CONFLICT],
    },
)
async def delete_room_image(
    project_id: Annotated[UUID, Path(description="Parent project UUID.")],
    room_id: Annotated[UUID, Path(description="Target room UUID.")],
    current_user: Annotated[AuthenticatedUser, Depends(get_current_user)],
    service: Annotated[RoomImageService, Depends(_get_room_image_service)],
) -> Response:
    """Removes the room photograph reference and cleans up private storage cleanly."""
    await service.delete_room_image(
        user_id=current_user.user_id,
        project_id=project_id,
        room_id=room_id,
    )
    return Response(
        status_code=status.HTTP_204_NO_CONTENT,
        headers={
            "Cache-Control": "private, no-store",
            "Pragma": "no-cache",
        },
    )
