"""Protected FastAPI endpoints for Product, Variant, Category Media & Library (PART 13.6).

Static routes (`/reorder`) precede `/{image_id}`. Bounded multipart parsing caps
both per-file bytes (15 MB) and batch count (12 files product / 1 file category).
Rights approval stays disabled fail-closed until `catalogue.media.approve_rights` exists.
"""

from __future__ import annotations

from collections.abc import AsyncGenerator
from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Depends, Path, Query, Request, Response, status
from starlette.datastructures import UploadFile
from starlette.formparsers import MultiPartException, MultiPartParser

from app.core.config import Settings, get_settings
from app.core.errors import AppError, ErrorResponse, ImageTooLargeError, InvalidImageContentError
from app.dependencies.admin import require_permission
from app.integrations.supabase import create_storage_admin_supabase_client
from app.middleware.request_id import get_current_request_id
from app.schemas.admin import AdminContext
from app.schemas.catalogue import ImageRightsStatus, ImageRole
from app.schemas.media import (
    CATALOGUE_IMAGE_MAX_BYTES,
    PRODUCT_GALLERY_LIMIT,
    AdminProductImageResponse,
    CategoryImageResponse,
    MediaEntityType,
    MediaLibraryListResponse,
    ProductImageReorderRequest,
    ProductImageUpdateRequest,
    ProductImageUploadBatchResponse,
    ProductImageUploadItemResult,
)
from app.services.catalogue_images import (
    CatalogueImageService,
    CatalogueMediaBackend,
    SupabaseCatalogueMediaRepository,
    sanitize_display_filename,
)

router = APIRouter(prefix="/admin", tags=["admin-media"])

_MULTIPART_READ_CHUNK = 64 * 1024
_MULTIPART_OVERHEAD = 512 * 1024

_COMMON_ERRORS: dict[int | str, dict[str, Any]] = {
    status.HTTP_400_BAD_REQUEST: {"model": ErrorResponse},
    status.HTTP_401_UNAUTHORIZED: {"model": ErrorResponse},
    status.HTTP_403_FORBIDDEN: {"model": ErrorResponse},
    status.HTTP_404_NOT_FOUND: {"model": ErrorResponse},
    status.HTTP_409_CONFLICT: {"model": ErrorResponse},
    status.HTTP_413_CONTENT_TOO_LARGE: {"model": ErrorResponse},
    status.HTTP_415_UNSUPPORTED_MEDIA_TYPE: {"model": ErrorResponse},
    status.HTTP_422_UNPROCESSABLE_CONTENT: {"model": ErrorResponse},
    status.HTTP_503_SERVICE_UNAVAILABLE: {"model": ErrorResponse},
}


def _no_store(response: Response) -> None:
    response.headers["Cache-Control"] = "private, no-store"
    response.headers["Pragma"] = "no-cache"


async def get_catalogue_media_backend(request: Request) -> CatalogueMediaBackend:
    injected = getattr(request.app.state, "catalogue_media_backend", None)
    if injected is not None:
        return injected
    settings: Settings = getattr(request.app.state, "settings", None) or get_settings()
    if not settings.is_storage_admin_configured:
        raise AppError(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            code="CATALOGUE_MEDIA_UNAVAILABLE",
            message="Catalogue media storage connection is not configured.",
            headers={"Cache-Control": "private, no-store"},
        )
    http_client = getattr(request.app.state, "supabase_http_client", None)
    client = await create_storage_admin_supabase_client(settings, http_client=http_client)
    return SupabaseCatalogueMediaRepository(client)


async def _parse_bounded_multipart(
    request: Request,
    *,
    max_files: int,
    max_fields: int = 16,
) -> tuple[list[tuple[str, bytes]], dict[str, str]]:
    """Streams multipart uploads under strict byte, file-count, and field caps."""
    content_type = request.headers.get("content-type", "")
    if "multipart/form-data" not in content_type.lower():
        raise InvalidImageContentError(message="Request Content-Type must be multipart/form-data.")

    max_body = max_files * CATALOGUE_IMAGE_MAX_BYTES + _MULTIPART_OVERHEAD
    raw_len = request.headers.get("content-length")
    if raw_len is not None:
        try:
            if int(raw_len) > max_body:
                raise ImageTooLargeError(message="Multipart upload exceeds maximum allowed batch size.")
        except ValueError as exc:
            raise InvalidImageContentError(message="Invalid Content-Length header.") from exc

    async def _bounded_stream() -> AsyncGenerator[bytes, None]:
        received = 0
        async for chunk in request.stream():
            if not chunk:
                continue
            received += len(chunk)
            if received > max_body:
                raise ImageTooLargeError(message="Multipart upload exceeds maximum allowed batch size.")
            yield chunk

    parser = MultiPartParser(
        request.headers,
        _bounded_stream(),
        max_files=max_files,
        max_fields=max_fields,
        max_part_size=4096,
    )
    try:
        form = await parser.parse()
    except ImageTooLargeError:
        raise
    except MultiPartException as exc:
        raise InvalidImageContentError(message="Malformed multipart payload or too many files/fields.") from exc

    files: list[tuple[str, bytes]] = []
    fields: dict[str, str] = {}
    try:
        for key, value in form.multi_items():
            if isinstance(value, UploadFile):
                if key not in {"file", "files"}:
                    continue
                fname = sanitize_display_filename(value.filename)
                buf = bytearray()
                while True:
                    chunk = await value.read(_MULTIPART_READ_CHUNK)
                    if not chunk:
                        break
                    if len(buf) + len(chunk) > CATALOGUE_IMAGE_MAX_BYTES:
                        raise ImageTooLargeError(
                            message=f"File '{fname}' exceeds maximum allowed size of {CATALOGUE_IMAGE_MAX_BYTES} bytes."
                        )
                    buf.extend(chunk)
                files.append((fname, bytes(buf)))
            elif isinstance(value, str):
                fields[key] = value.strip()
        return files, fields
    finally:
        await form.close()


def _parse_optional_uuid(raw: str | None, *, field_name: str) -> UUID | None:
    if not raw:
        return None
    try:
        return UUID(raw)
    except ValueError as exc:
        raise AppError(
            status_code=status.HTTP_400_BAD_REQUEST,
            code="INVALID_IDENTIFIER",
            message=f"Invalid {field_name} UUID.",
            headers={"Cache-Control": "private, no-store"},
        ) from exc


# ---------------------------------------------------------------------------
# Product & Variant Media Endpoints
# ---------------------------------------------------------------------------
@router.get("/products/{product_id}/images", response_model=list[AdminProductImageResponse], responses=_COMMON_ERRORS)
async def list_product_images(
    product_id: Annotated[UUID, Path()],
    response: Response,
    _admin: Annotated[AdminContext, Depends(require_permission("catalogue.read"))],
    backend: Annotated[CatalogueMediaBackend, Depends(get_catalogue_media_backend)],
    variant_id: Annotated[UUID | None, Query()] = None,
) -> list[AdminProductImageResponse]:
    _no_store(response)
    return await backend.list_product_images(product_id, variant_id=variant_id)


@router.post(
    "/products/{product_id}/images",
    response_model=ProductImageUploadBatchResponse,
    status_code=status.HTTP_201_CREATED,
    responses=_COMMON_ERRORS,
)
async def upload_product_images(
    product_id: Annotated[UUID, Path()],
    request: Request,
    response: Response,
    admin: Annotated[AdminContext, Depends(require_permission("catalogue.media.manage"))],
    backend: Annotated[CatalogueMediaBackend, Depends(get_catalogue_media_backend)],
) -> ProductImageUploadBatchResponse:
    _no_store(response)
    files, fields = await _parse_bounded_multipart(request, max_files=PRODUCT_GALLERY_LIMIT)
    if not files:
        raise InvalidImageContentError(message="Provide at least one image in form field 'file' or 'files'.")

    variant_id = _parse_optional_uuid(fields.get("variant_id"), field_name="variant_id")
    image_role = fields.get("image_role") or "gallery"
    if image_role not in {"primary", "gallery", "detail", "lifestyle", "dimension_reference"}:
        raise AppError(
            status_code=status.HTTP_400_BAD_REQUEST,
            code="INVALID_IMAGE_ROLE",
            message="Unsupported image role.",
            headers={"Cache-Control": "private, no-store"},
        )
    base_alt = fields.get("alt_text") or ""
    source_ref = fields.get("source_reference") or None
    source_attr = fields.get("source_attribution") or None
    license_ref = fields.get("license_reference") or None
    usage_restr = fields.get("usage_restrictions") or None

    results: list[ProductImageUploadItemResult] = []
    succeeded = 0
    failed = 0
    for idx, (fname, raw_bytes) in enumerate(files):
        alt = base_alt if base_alt and len(files) == 1 else (f"{base_alt} ({idx + 1})" if base_alt else f"Product photo {fname}")
        alt = alt.strip()[:280]
        if len(alt) < 2:
            alt = "Furniture product image"
        try:
            processed = await CatalogueImageService.process_bytes(raw_bytes)
            saved = await backend.create_product_image(
                actor_user_id=admin.user.user_id,
                product_id=product_id,
                variant_id=variant_id,
                alt_text=alt,
                image_role=image_role if idx == 0 else ("gallery" if image_role == "primary" else image_role),
                processed=processed,
                source_reference=source_ref,
                source_attribution=source_attr,
                license_reference=license_ref,
                usage_restrictions=usage_restr,
                request_id=get_current_request_id(),
            )
            results.append(ProductImageUploadItemResult(filename=fname, status="succeeded", image=saved))
            succeeded += 1
        except AppError as exc:
            # Propagate authorization failures immediately so callers cannot probe records.
            if exc.status_code in {status.HTTP_401_UNAUTHORIZED, status.HTTP_403_FORBIDDEN, status.HTTP_404_NOT_FOUND}:
                raise
            results.append(
                ProductImageUploadItemResult(
                    filename=fname,
                    status="failed",
                    error_code=exc.code,
                    error_message=exc.message,
                )
            )
            failed += 1

    if succeeded == 0 and failed > 0:
        response.status_code = status.HTTP_422_UNPROCESSABLE_CONTENT
    elif succeeded > 0 and failed > 0:
        response.status_code = status.HTTP_207_MULTI_STATUS
    return ProductImageUploadBatchResponse(
        succeeded_count=succeeded,
        failed_count=failed,
        results=results,
    )


@router.post("/products/{product_id}/images/reorder", responses=_COMMON_ERRORS)
async def reorder_product_images(
    product_id: Annotated[UUID, Path()],
    payload: ProductImageReorderRequest,
    response: Response,
    admin: Annotated[AdminContext, Depends(require_permission("catalogue.media.manage"))],
    backend: Annotated[CatalogueMediaBackend, Depends(get_catalogue_media_backend)],
) -> dict[str, Any]:
    _no_store(response)
    count = await backend.reorder_product_images(
        actor_user_id=admin.user.user_id,
        product_id=product_id,
        payload=payload,
        request_id=get_current_request_id(),
    )
    return {"product_id": str(product_id), "reordered_count": count}


@router.get("/products/{product_id}/images/{image_id}", response_model=AdminProductImageResponse, responses=_COMMON_ERRORS)
async def get_product_image(
    product_id: Annotated[UUID, Path()],
    image_id: Annotated[UUID, Path()],
    response: Response,
    _admin: Annotated[AdminContext, Depends(require_permission("catalogue.read"))],
    backend: Annotated[CatalogueMediaBackend, Depends(get_catalogue_media_backend)],
) -> AdminProductImageResponse:
    _no_store(response)
    return await backend.get_product_image(product_id, image_id)


@router.patch("/products/{product_id}/images/{image_id}", response_model=AdminProductImageResponse, responses=_COMMON_ERRORS)
async def update_product_image(
    product_id: Annotated[UUID, Path()],
    image_id: Annotated[UUID, Path()],
    payload: ProductImageUpdateRequest,
    response: Response,
    admin: Annotated[AdminContext, Depends(require_permission("catalogue.media.manage"))],
    backend: Annotated[CatalogueMediaBackend, Depends(get_catalogue_media_backend)],
) -> AdminProductImageResponse:
    _no_store(response)
    return await backend.update_product_image(
        actor_user_id=admin.user.user_id,
        product_id=product_id,
        image_id=image_id,
        payload=payload,
        request_id=get_current_request_id(),
    )


@router.delete("/products/{product_id}/images/{image_id}", status_code=status.HTTP_204_NO_CONTENT, responses=_COMMON_ERRORS)
async def delete_product_image(
    product_id: Annotated[UUID, Path()],
    image_id: Annotated[UUID, Path()],
    response: Response,
    admin: Annotated[AdminContext, Depends(require_permission("catalogue.media.manage"))],
    backend: Annotated[CatalogueMediaBackend, Depends(get_catalogue_media_backend)],
) -> None:
    _no_store(response)
    await backend.delete_product_image(
        actor_user_id=admin.user.user_id,
        product_id=product_id,
        image_id=image_id,
        request_id=get_current_request_id(),
    )


@router.post("/products/{product_id}/images/{image_id}/replace", response_model=AdminProductImageResponse, responses=_COMMON_ERRORS)
async def replace_product_image(
    product_id: Annotated[UUID, Path()],
    image_id: Annotated[UUID, Path()],
    request: Request,
    response: Response,
    admin: Annotated[AdminContext, Depends(require_permission("catalogue.media.manage"))],
    backend: Annotated[CatalogueMediaBackend, Depends(get_catalogue_media_backend)],
) -> AdminProductImageResponse:
    _no_store(response)
    files, fields = await _parse_bounded_multipart(request, max_files=1, max_fields=4)
    if not files:
        raise InvalidImageContentError(message="Provide a replacement image in form field 'file'.")
    processed = await CatalogueImageService.process_bytes(files[0][1])
    return await backend.replace_product_image(
        actor_user_id=admin.user.user_id,
        product_id=product_id,
        image_id=image_id,
        expected_updated_at=fields.get("expected_updated_at") or None,
        processed=processed,
        request_id=get_current_request_id(),
    )


@router.post("/products/{product_id}/images/{image_id}/primary", response_model=AdminProductImageResponse, responses=_COMMON_ERRORS)
async def set_primary_product_image(
    product_id: Annotated[UUID, Path()],
    image_id: Annotated[UUID, Path()],
    response: Response,
    admin: Annotated[AdminContext, Depends(require_permission("catalogue.media.manage"))],
    backend: Annotated[CatalogueMediaBackend, Depends(get_catalogue_media_backend)],
) -> AdminProductImageResponse:
    _no_store(response)
    return await backend.set_primary_product_image(
        actor_user_id=admin.user.user_id,
        product_id=product_id,
        image_id=image_id,
        request_id=get_current_request_id(),
    )


# ---------------------------------------------------------------------------
# Category Image Endpoints (independent `catalogue.categories.update` permission)
# ---------------------------------------------------------------------------
@router.get("/categories/{category_id}/image", response_model=CategoryImageResponse, responses=_COMMON_ERRORS)
async def get_category_image(
    category_id: Annotated[UUID, Path()],
    response: Response,
    _admin: Annotated[AdminContext, Depends(require_permission("catalogue.read"))],
    backend: Annotated[CatalogueMediaBackend, Depends(get_catalogue_media_backend)],
) -> CategoryImageResponse:
    _no_store(response)
    return await backend.get_category_image(category_id)


@router.post("/categories/{category_id}/image", response_model=CategoryImageResponse, responses=_COMMON_ERRORS)
async def upload_category_image(
    category_id: Annotated[UUID, Path()],
    request: Request,
    response: Response,
    admin: Annotated[AdminContext, Depends(require_permission("catalogue.categories.update"))],
    backend: Annotated[CatalogueMediaBackend, Depends(get_catalogue_media_backend)],
) -> CategoryImageResponse:
    _no_store(response)
    files, fields = await _parse_bounded_multipart(request, max_files=1, max_fields=8)
    if not files:
        raise InvalidImageContentError(message="Provide a category image in form field 'file'.")
    alt_text = (fields.get("alt_text") or "").strip()
    if len(alt_text) < 2 or len(alt_text) > 280:
        raise AppError(
            status_code=status.HTTP_400_BAD_REQUEST,
            code="INVALID_ALT_TEXT",
            message="Category image alternative text must be 2–280 characters.",
            headers={"Cache-Control": "private, no-store"},
        )
    processed = await CatalogueImageService.process_bytes(files[0][1])
    return await backend.set_category_image(
        actor_user_id=admin.user.user_id,
        category_id=category_id,
        alt_text=alt_text,
        processed=processed,
        source_reference=fields.get("source_reference") or None,
        source_attribution=fields.get("source_attribution") or None,
        license_reference=fields.get("license_reference") or None,
        usage_restrictions=fields.get("usage_restrictions") or None,
        request_id=get_current_request_id(),
    )


@router.delete("/categories/{category_id}/image", status_code=status.HTTP_204_NO_CONTENT, responses=_COMMON_ERRORS)
async def delete_category_image(
    category_id: Annotated[UUID, Path()],
    response: Response,
    admin: Annotated[AdminContext, Depends(require_permission("catalogue.categories.update"))],
    backend: Annotated[CatalogueMediaBackend, Depends(get_catalogue_media_backend)],
) -> None:
    _no_store(response)
    await backend.clear_category_image(
        actor_user_id=admin.user.user_id,
        category_id=category_id,
        request_id=get_current_request_id(),
    )


# ---------------------------------------------------------------------------
# Authorized Media Library (`/api/v1/admin/media`) — DB records only, never raw bucket
# ---------------------------------------------------------------------------
@router.get("/media", response_model=MediaLibraryListResponse, responses=_COMMON_ERRORS)
async def list_admin_media_library(
    response: Response,
    _admin: Annotated[AdminContext, Depends(require_permission("catalogue.read"))],
    backend: Annotated[CatalogueMediaBackend, Depends(get_catalogue_media_backend)],
    page: Annotated[int, Query(ge=1)] = 1,
    limit: Annotated[int, Query(ge=1, le=100)] = 24,
    search: Annotated[str | None, Query(max_length=160)] = None,
    entity_type: Annotated[MediaEntityType | None, Query()] = None,
    image_role: Annotated[ImageRole | None, Query()] = None,
    rights_status: Annotated[ImageRightsStatus | None, Query()] = None,
    media_status: Annotated[str | None, Query(max_length=32)] = None,
) -> MediaLibraryListResponse:
    _no_store(response)
    return await backend.list_media_library(
        page=page,
        limit=limit,
        search=search,
        entity_type=entity_type,
        image_role=image_role,
        rights_status=rights_status,
        media_status=media_status,
    )
