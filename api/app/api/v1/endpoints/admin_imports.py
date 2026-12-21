"""Protected FastAPI endpoints for Bulk Product Import & Validation (PART 13.11).

All endpoints require `admin.access`, `catalogue.read`, and `catalogue.import.execute`
(which carries `requires_mfa = true` in `PART 13.2` RBAC).
Async execution returns HTTP `202` only after durable job acceptance.
When no live Supabase/Storage/worker backend is wired, endpoints fail closed with `503`.
"""

from __future__ import annotations

from collections.abc import AsyncGenerator
from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Depends, Path, Query, Request, Response, status
from starlette.formparsers import MultiPartParser

from app.core.errors import AppError, ErrorResponse
from app.dependencies.admin import require_permission
from app.middleware.request_id import get_current_request_id
from app.schemas.admin import AdminContext
from app.schemas.imports import (
    DEFAULT_IMPORT_LIMITS,
    ImportErrorsResponse,
    ImportExecuteRequest,
    ImportJobListResponse,
    ImportJobResponse,
    ImportMappingRequest,
    ImportMode,
    ImportPreviewResponse,
    ImportReportResponse,
    ImportTemplateListResponse,
    ImportType,
)
from app.services.import_parser import (
    TEMPLATE_SPECS,
    ImportFileSecurityError,
    generate_csv_template,
    generate_xlsx_template,
)
from app.services.imports import CatalogueImportBackend, build_csv_error_report

router = APIRouter(prefix="/admin/imports", tags=["admin-imports"])

_ERRORS: dict[int | str, dict[str, Any]] = {
    status.HTTP_400_BAD_REQUEST: {"model": ErrorResponse},
    status.HTTP_401_UNAUTHORIZED: {"model": ErrorResponse},
    status.HTTP_403_FORBIDDEN: {"model": ErrorResponse},
    status.HTTP_404_NOT_FOUND: {"model": ErrorResponse},
    status.HTTP_409_CONFLICT: {"model": ErrorResponse},
    status.HTTP_503_SERVICE_UNAVAILABLE: {"model": ErrorResponse},
}


def _no_store(response: Response) -> None:
    response.headers["Cache-Control"] = "private, no-store"
    response.headers["Pragma"] = "no-cache"


async def get_import_backend(request: Request) -> CatalogueImportBackend:
    injected = getattr(request.app.state, "catalogue_import_backend", None)
    if injected is not None:
        return injected
    # Fail closed when live PostgreSQL + catalogue-imports bucket + worker executor are unconfigured.
    raise AppError(
        status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        code="IMPORT_BACKEND_NOT_CONFIGURED",
        message="Bulk catalogue import execution is disabled until PostgreSQL, private catalogue-imports Storage, and worker execution are configured.",
        headers={"Cache-Control": "private, no-store"},
    )


@router.get("/templates", response_model=ImportTemplateListResponse, responses=_ERRORS)
async def list_import_templates(
    response: Response,
    _admin: Annotated[AdminContext, Depends(require_permission("catalogue.read"))],
) -> ImportTemplateListResponse:
    _no_store(response)
    return ImportTemplateListResponse(
        items=list(TEMPLATE_SPECS.values()),
        xlsx_engine_note=(
            "Uses hardened stdlib OOXML generator/parser (macro/formula/external-link/zip-bomb protected). "
            "openpyxl is not installed or approved yet."
        ),
    )


@router.get("/templates/{template_type}", responses=_ERRORS)
async def download_import_template(
    template_type: Annotated[ImportType, Path()],
    _admin: Annotated[AdminContext, Depends(require_permission("catalogue.read"))],
    file_format: Annotated[str, Query(alias="format", pattern=r"^(csv|xlsx)$")] = "csv",
) -> Response:
    if file_format == "xlsx" or template_type == "workbook":
        data = generate_xlsx_template(template_type)
        return Response(
            content=data,
            media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            headers={
                "Content-Disposition": f'attachment; filename="ruumivo-{template_type}-template-v1.0.0.xlsx"',
                "Cache-Control": "private, no-store",
            },
        )
    data = generate_csv_template(template_type)
    return Response(
        content=data,
        media_type="text/csv; charset=utf-8",
        headers={
            "Content-Disposition": f'attachment; filename="ruumivo-{template_type}-template-v1.0.0.csv"',
            "Cache-Control": "private, no-store",
        },
    )


async def _parse_import_multipart(request: Request) -> tuple[list[tuple[str, bytes]], dict[str, str]]:
    content_type = request.headers.get("content-type", "")
    if "multipart/form-data" not in content_type.lower():
        raise AppError(status_code=400, code="INVALID_CONTENT_TYPE", message="Content-Type must be multipart/form-data.", headers={"Cache-Control": "private, no-store"})
    max_body = DEFAULT_IMPORT_LIMITS.max_upload_bytes + 512 * 1024
    raw_len = request.headers.get("content-length")
    if raw_len is not None:
        try:
            if int(raw_len) > max_body:
                raise AppError(status_code=413, code="IMPORT_FILE_TOO_LARGE", message="Import upload exceeds 20 MB limit.", headers={"Cache-Control": "private, no-store"})
        except ValueError as exc:
            raise AppError(status_code=400, code="INVALID_CONTENT_LENGTH", message="Invalid Content-Length header.", headers={"Cache-Control": "private, no-store"}) from exc

    async def _stream() -> AsyncGenerator[bytes, None]:
        received = 0
        async for chunk in request.stream():
            if not chunk:
                continue
            received += len(chunk)
            if received > max_body:
                raise AppError(status_code=413, code="IMPORT_FILE_TOO_LARGE", message="Import upload exceeds 20 MB limit.", headers={"Cache-Control": "private, no-store"})
            yield chunk

    form = await MultiPartParser(request.headers, _stream(), max_files=1, max_fields=4).parse()
    files: list[tuple[str, bytes]] = []
    fields: dict[str, str] = {}
    try:
        for key, value in form.multi_items():
            if hasattr(value, "read"):
                data = await value.read()
                if len(data) > DEFAULT_IMPORT_LIMITS.max_upload_bytes:
                    raise AppError(status_code=413, code="IMPORT_FILE_TOO_LARGE", message="Import file exceeds 20 MB limit.", headers={"Cache-Control": "private, no-store"})
                files.append((str(getattr(value, "filename", "upload.csv") or "upload.csv"), data))
            else:
                fields[str(key)] = str(value)
    finally:
        await form.close()
    return files, fields


@router.post("", response_model=ImportJobResponse, status_code=status.HTTP_201_CREATED, responses=_ERRORS)
async def upload_import_file(
    request: Request,
    response: Response,
    admin: Annotated[AdminContext, Depends(require_permission("catalogue.import.execute"))],
    backend: Annotated[CatalogueImportBackend, Depends(get_import_backend)],
) -> ImportJobResponse:
    _no_store(response)
    files, fields = await _parse_import_multipart(request)
    if not files:
        raise AppError(
            status_code=status.HTTP_400_BAD_REQUEST,
            code="IMPORT_FILE_REQUIRED",
            message="Provide a CSV or XLSX file in form field 'file'.",
            headers={"Cache-Control": "private, no-store"},
        )
    raw_type = (fields.get("import_type") or "products").strip()
    raw_mode = (fields.get("import_mode") or "CREATE_ONLY").strip().upper()
    if raw_type not in TEMPLATE_SPECS:
        raise AppError(status_code=400, code="INVALID_IMPORT_TYPE", message="Unsupported import_type.", headers={"Cache-Control": "private, no-store"})
    if raw_mode not in ("CREATE_ONLY", "UPDATE_ONLY", "UPSERT"):
        raise AppError(status_code=400, code="INVALID_IMPORT_MODE", message="Unsupported import_mode.", headers={"Cache-Control": "private, no-store"})

    filename = files[0][0] or "upload.csv"
    raw_bytes = files[0][1]
    mime_type = (
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        if filename.lower().endswith(".xlsx")
        else "text/csv"
    )
    try:
        return await backend.create_import(
            actor_user_id=admin.user.user_id,
            import_type=raw_type,  # type: ignore[arg-type]
            import_mode=raw_mode,  # type: ignore[arg-type]
            filename=filename,
            mime_type=mime_type,
            raw_bytes=raw_bytes,
            request_id=get_current_request_id(),
        )
    except ImportFileSecurityError as exc:
        raise AppError(
            status_code=status.HTTP_400_BAD_REQUEST,
            code="INVALID_IMPORT_FILE",
            message=str(exc),
            headers={"Cache-Control": "private, no-store"},
        ) from exc


@router.get("", response_model=ImportJobListResponse, responses=_ERRORS)
async def list_imports(
    response: Response,
    _admin: Annotated[AdminContext, Depends(require_permission("catalogue.read"))],
    backend: Annotated[CatalogueImportBackend, Depends(get_import_backend)],
    page: Annotated[int, Query(ge=1)] = 1,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
) -> ImportJobListResponse:
    _no_store(response)
    return await backend.list_imports(page=page, limit=limit)


@router.get("/{import_id}", response_model=ImportJobResponse, responses=_ERRORS)
async def get_import(
    import_id: Annotated[UUID, Path()],
    response: Response,
    _admin: Annotated[AdminContext, Depends(require_permission("catalogue.read"))],
    backend: Annotated[CatalogueImportBackend, Depends(get_import_backend)],
) -> ImportJobResponse:
    _no_store(response)
    return await backend.get_import(import_id)


@router.put("/{import_id}/mapping", response_model=ImportJobResponse, responses=_ERRORS)
async def update_import_mapping(
    import_id: Annotated[UUID, Path()],
    payload: ImportMappingRequest,
    response: Response,
    admin: Annotated[AdminContext, Depends(require_permission("catalogue.import.execute"))],
    backend: Annotated[CatalogueImportBackend, Depends(get_import_backend)],
) -> ImportJobResponse:
    _no_store(response)
    try:
        return await backend.update_mapping(
            actor_user_id=admin.user.user_id,
            import_id=import_id,
            payload=payload,
            request_id=get_current_request_id(),
        )
    except ValueError as exc:
        raise AppError(status_code=400, code="INVALID_MAPPING", message=str(exc), headers={"Cache-Control": "private, no-store"}) from exc


@router.post("/{import_id}/validate", response_model=ImportPreviewResponse, status_code=status.HTTP_202_ACCEPTED, responses=_ERRORS)
async def validate_import(
    import_id: Annotated[UUID, Path()],
    response: Response,
    admin: Annotated[AdminContext, Depends(require_permission("catalogue.import.execute"))],
    backend: Annotated[CatalogueImportBackend, Depends(get_import_backend)],
) -> ImportPreviewResponse:
    _no_store(response)
    return await backend.validate_import(
        actor_user_id=admin.user.user_id,
        import_id=import_id,
        request_id=get_current_request_id(),
    )


@router.get("/{import_id}/preview", response_model=ImportPreviewResponse, responses=_ERRORS)
async def get_import_preview(
    import_id: Annotated[UUID, Path()],
    response: Response,
    _admin: Annotated[AdminContext, Depends(require_permission("catalogue.read"))],
    backend: Annotated[CatalogueImportBackend, Depends(get_import_backend)],
    page: Annotated[int, Query(ge=1)] = 1,
    limit: Annotated[int, Query(ge=1, le=100)] = 25,
) -> ImportPreviewResponse:
    _no_store(response)
    return await backend.get_preview(import_id, page=page, limit=limit)


@router.post("/{import_id}/execute", response_model=ImportJobResponse, status_code=status.HTTP_202_ACCEPTED, responses=_ERRORS)
async def execute_import(
    import_id: Annotated[UUID, Path()],
    payload: ImportExecuteRequest,
    response: Response,
    admin: Annotated[AdminContext, Depends(require_permission("catalogue.import.execute"))],
    backend: Annotated[CatalogueImportBackend, Depends(get_import_backend)],
) -> ImportJobResponse:
    _no_store(response)
    if not payload.confirmed:
        raise AppError(
            status_code=status.HTTP_400_BAD_REQUEST,
            code="EXECUTION_CONFIRMATION_REQUIRED",
            message="Explicit administrator confirmation is required before executing a bulk import.",
            headers={"Cache-Control": "private, no-store"},
        )
    return await backend.execute_import(
        actor_user_id=admin.user.user_id,
        import_id=import_id,
        payload=payload,
        request_id=get_current_request_id(),
    )


@router.post("/{import_id}/cancel", response_model=ImportJobResponse, responses=_ERRORS)
async def cancel_import(
    import_id: Annotated[UUID, Path()],
    response: Response,
    admin: Annotated[AdminContext, Depends(require_permission("catalogue.import.execute"))],
    backend: Annotated[CatalogueImportBackend, Depends(get_import_backend)],
) -> ImportJobResponse:
    _no_store(response)
    return await backend.cancel_import(
        actor_user_id=admin.user.user_id,
        import_id=import_id,
        request_id=get_current_request_id(),
    )


@router.get("/{import_id}/errors", responses=_ERRORS)
async def get_import_errors(
    import_id: Annotated[UUID, Path()],
    response: Response,
    _admin: Annotated[AdminContext, Depends(require_permission("catalogue.read"))],
    backend: Annotated[CatalogueImportBackend, Depends(get_import_backend)],
    page: Annotated[int, Query(ge=1)] = 1,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    file_format: Annotated[str, Query(alias="format", pattern=r"^(json|csv)$")] = "json",
) -> Any:
    _no_store(response)
    if file_format == "csv":
        report = await backend.get_report(import_id)
        csv_bytes = build_csv_error_report(report)
        return Response(
            content=csv_bytes,
            media_type="text/csv; charset=utf-8",
            headers={
                "Content-Disposition": f'attachment; filename="ruumivo-import-errors-{import_id}.csv"',
                "Cache-Control": "private, no-store",
            },
        )
    return await backend.get_errors(import_id, page=page, limit=limit)


@router.get("/{import_id}/report", response_model=ImportReportResponse, responses=_ERRORS)
async def get_import_report(
    import_id: Annotated[UUID, Path()],
    response: Response,
    _admin: Annotated[AdminContext, Depends(require_permission("catalogue.read"))],
    backend: Annotated[CatalogueImportBackend, Depends(get_import_backend)],
) -> ImportReportResponse:
    _no_store(response)
    return await backend.get_report(import_id)
