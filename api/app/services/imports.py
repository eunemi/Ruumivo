"""Bulk Catalogue Import service, dependency-aware executor & CSV report builder (PART 13.11)."""

from __future__ import annotations

from collections.abc import Callable
import csv
from datetime import datetime, timezone
import hashlib
import io
import math
from typing import Any, Protocol
from uuid import UUID, uuid4

from fastapi import status

from app.core.errors import AppError
from app.schemas.imports import (
    ACTIVE_IMPORT_STATUSES,
    CATALOGUE_IMPORTS_BUCKET,
    DEFAULT_IMPORT_LIMITS,
    TEMPLATE_VERSION,
    VALIDATION_POLICY_VERSION,
    ImportErrorsResponse,
    ImportExecuteRequest,
    ImportJobListResponse,
    ImportJobResponse,
    ImportLimits,
    ImportMappingRequest,
    ImportMode,
    ImportPreviewResponse,
    ImportReportResponse,
    ImportRowPreviewItem,
    ImportType,
    neutralize_csv_formula_cell,
)
from app.services.import_parser import (
    ImportFileSecurityError,
    parse_import_upload,
)
from app.services.import_validator import (
    CatalogueImportValidationService,
    CatalogueReferenceSnapshot,
    auto_map_headers,
    compute_validation_snapshot_hash,
)

DEPENDENCY_ORDER: tuple[ImportType, ...] = (
    "products",
    "variants",
    "attributes",
    "offers",
    "price_availability",
)

RESOURCE_PERMISSION_BY_SHEET: dict[ImportType, str] = {
    "products": "catalogue.products.create",
    "variants": "catalogue.variants.manage",
    "attributes": "catalogue.attributes.manage",
    "offers": "catalogue.offers.manage",
    "price_availability": "catalogue.offers.manage",
}


class UncertainCommitError(RuntimeError):
    """Raised when DB commit outcome is ambiguous — halts blindly retrying mutations."""


def _err(status_code: int, code: str, message: str) -> AppError:
    return AppError(
        status_code=status_code,
        code=code,
        message=message,
        headers={"Cache-Control": "private, no-store"},
    )


def build_immutable_import_path(actor_user_id: UUID, import_id: UUID, ext: str) -> str:
    safe_ext = "xlsx" if ext.lower() == "xlsx" else "csv"
    return f"imports/{actor_user_id}/{import_id}.{safe_ext}"


def is_import_eligible_for_retention_purge(job: ImportJobResponse, *, now: datetime | None = None) -> bool:
    """Never purges active imports or unresolved `reconciliation_required` records."""
    if job.status in ACTIVE_IMPORT_STATUSES or job.status == "reconciliation_required":
        return False
    ts = now or datetime.now(timezone.utc)
    return ts >= job.retention_expires_at


def build_csv_error_report(report: ImportReportResponse) -> bytes:
    """Exports row-level errors as UTF-8 CSV with spreadsheet formula neutralization."""
    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator="\n")
    writer.writerow([
        "import_job_id",
        "source_filename",
        "sheet_name",
        "row_number",
        "validation_status",
        "execution_status",
        "error_codes",
        "error_messages",
    ])
    for row in report.errors:
        writer.writerow([
            neutralize_csv_formula_cell(report.import_job_id),
            neutralize_csv_formula_cell(report.source_filename),
            neutralize_csv_formula_cell(row.sheet_name),
            row.row_number,
            row.validation_status,
            row.execution_status,
            neutralize_csv_formula_cell("; ".join(row.error_codes)),
            neutralize_csv_formula_cell("; ".join(row.error_messages)),
        ])
    return buf.getvalue().encode("utf-8-sig")


class ImportExecutionHooks(Protocol):
    """Trusted mutation boundary reused by the worker and offline transactional tests."""

    def has_permissions(self, actor_user_id: UUID, permissions: list[str]) -> bool: ...
    def load_references(self) -> CatalogueReferenceSnapshot: ...
    def apply_row(
        self,
        *,
        actor_user_id: UUID,
        import_mode: ImportMode,
        row_type: ImportType,
        normalized_payload: dict[str, Any],
        resource_id: UUID | None,
    ) -> tuple[str, UUID]: ...  # ("created"|"updated", resource_id)
    def record_audit(self, actor_user_id: UUID, action: str, import_job_id: UUID, summary: dict[str, Any]) -> None: ...


def execute_validated_import_batches(
    *,
    job_id: UUID,
    actor_user_id: UUID,
    import_mode: ImportMode,
    source_file_sha256: str,
    mapping_config: dict[str, dict[str, str]],
    confirmed_snapshot_hash: str,
    allow_partial_import: bool,
    rows: list[ImportRowPreviewItem],
    row_sheet_types: dict[UUID, ImportType],
    hooks: ImportExecutionHooks,
    is_cancel_requested: Callable[[], bool] = lambda: False,
    limits: ImportLimits = DEFAULT_IMPORT_LIMITS,
) -> dict[str, Any]:
    """Dependency-aware, permission-revalidated, cooperatively cancellable batch executor.

    - Rejects execution if snapshot hash does not match current inputs.
    - Rejects execution when validation errors remain unless `allow_partial_import=True`.
    - Forces newly imported products to remain `draft` (never auto-publishes).
    - Skips dependent variant/attribute/offer rows when their parent product/SKU failed.
    - Stops cleanly with `reconciliation_required` on uncertain commit outcomes (no blind retry).
    - Revalidates actor permissions before every batch; halts immediately if revoked.
    """
    current_hash = compute_validation_snapshot_hash(
        source_file_sha256=source_file_sha256,
        mapping_config=mapping_config,
        import_mode=import_mode,
    )
    if current_hash != confirmed_snapshot_hash:
        raise _err(
            status.HTTP_409_CONFLICT,
            "STALE_VALIDATION_SNAPSHOT",
            "Validation preview is stale because source file, mapping, mode, or policy changed.",
        )

    invalid_rows = [r for r in rows if r.validation_status == "invalid"]
    if invalid_rows and not allow_partial_import:
        raise _err(
            status.HTTP_409_CONFLICT,
            "VALIDATION_ERRORS_PRESENT",
            "Resolve all validation errors before executing, or explicitly opt into partial import.",
        )

    failed_products: set[str] = set()
    failed_skus: set[str] = set()
    processed = 0
    succeeded = 0
    failed = 0
    skipped = 0
    created = 0
    updated = 0
    reconciliation_needed = False
    cancelled = False
    outcomes: list[dict[str, Any]] = []

    ordered = sorted(
        rows,
        key=lambda r: (
            DEPENDENCY_ORDER.index(row_sheet_types.get(r.id, "products"))
            if row_sheet_types.get(r.id, "products") in DEPENDENCY_ORDER
            else 99,
            r.sheet_name,
            r.row_number,
        ),
    )

    for start in range(0, len(ordered), max(1, limits.batch_size)):
        if is_cancel_requested():
            cancelled = True
            break

        batch = ordered[start : start + max(1, limits.batch_size)]
        needed_perms = ["admin.access", "catalogue.read", "catalogue.import.execute"]
        for r in batch:
            st = row_sheet_types.get(r.id, "products")
            rp = RESOURCE_PERMISSION_BY_SHEET.get(st)
            if rp and rp not in needed_perms:
                needed_perms.append(rp)
        if not hooks.has_permissions(actor_user_id, needed_perms):
            hooks.record_audit(
                actor_user_id,
                "catalogue.import.permission_revoked",
                job_id,
                {"processed": processed, "required": needed_perms},
            )
            failed += len(batch)
            processed += len(batch)
            for r in batch:
                outcomes.append({"row_id": str(r.id), "execution_status": "failed", "error_code": "PERMISSION_REVOKED"})
            break

        for row in batch:
            if is_cancel_requested():
                cancelled = True
                break
            r_type = row_sheet_types.get(row.id, "products")
            payload = dict(row.normalized_payload)
            if r_type == "products":
                # Hard security invariant: imported products are ALWAYS draft.
                payload["publication_status"] = "draft"

            if row.validation_status != "valid":
                skipped += 1
                processed += 1
                if r_type == "products" and payload.get("slug"):
                    failed_products.add(str(payload["slug"]))
                elif r_type == "variants" and payload.get("sku"):
                    failed_skus.add(str(payload["sku"]))
                outcomes.append({"row_id": str(row.id), "execution_status": "skipped", "error_code": "INVALID_ROW"})
                continue

            # Dependency check: never mutate child records whose parent failed.
            if r_type == "variants" and str(payload.get("product_slug") or "") in failed_products:
                skipped += 1
                processed += 1
                if payload.get("sku"):
                    failed_skus.add(str(payload["sku"]))
                outcomes.append({"row_id": str(row.id), "execution_status": "skipped", "error_code": "PARENT_PRODUCT_FAILED"})
                continue
            if r_type == "attributes":
                if str(payload.get("product_slug") or "") in failed_products or (
                    payload.get("target_scope") == "variant" and str(payload.get("variant_sku") or "") in failed_skus
                ):
                    skipped += 1
                    processed += 1
                    outcomes.append({"row_id": str(row.id), "execution_status": "skipped", "error_code": "PARENT_FAILED"})
                    continue
            if r_type == "offers" and str(payload.get("variant_sku") or "") in failed_skus:
                skipped += 1
                processed += 1
                outcomes.append({"row_id": str(row.id), "execution_status": "skipped", "error_code": "PARENT_VARIANT_FAILED"})
                continue

            try:
                action, res_id = hooks.apply_row(
                    actor_user_id=actor_user_id,
                    import_mode=import_mode,
                    row_type=r_type,
                    normalized_payload=payload,
                    resource_id=row.resource_id,
                )
                processed += 1
                succeeded += 1
                if action == "created":
                    created += 1
                else:
                    updated += 1
                outcomes.append({"row_id": str(row.id), "execution_status": "succeeded", "resource_id": str(res_id)})
            except UncertainCommitError:
                processed += 1
                reconciliation_needed = True
                outcomes.append({"row_id": str(row.id), "execution_status": "reconciliation_required", "error_code": "UNCERTAIN_COMMIT"})
                hooks.record_audit(
                    actor_user_id,
                    "catalogue.import.reconciliation_required",
                    job_id,
                    {"row_id": str(row.id), "processed": processed},
                )
                break
            except Exception as exc:
                processed += 1
                failed += 1
                if r_type == "products" and payload.get("slug"):
                    failed_products.add(str(payload["slug"]))
                elif r_type == "variants" and payload.get("sku"):
                    failed_skus.add(str(payload["sku"]))
                outcomes.append({"row_id": str(row.id), "execution_status": "failed", "error_code": type(exc).__name__})

        if reconciliation_needed or cancelled:
            break

    if reconciliation_needed:
        final_status = "reconciliation_required"
    elif cancelled:
        final_status = "cancelled"
    elif failed == 0 and skipped == 0:
        final_status = "completed"
    elif succeeded > 0:
        final_status = "partially_completed"
    else:
        final_status = "failed"

    hooks.record_audit(
        actor_user_id,
        f"catalogue.import.{final_status}",
        job_id,
        {
            "processed": processed,
            "succeeded": succeeded,
            "failed": failed,
            "skipped": skipped,
            "created": created,
            "updated": updated,
        },
    )
    return {
        "status": final_status,
        "processed_rows": processed,
        "successful_rows": succeeded,
        "failed_rows": failed,
        "skipped_rows": skipped,
        "created_count": created,
        "updated_count": updated,
        "outcomes": outcomes,
    }


class CatalogueImportBackend(Protocol):
    async def create_import(
        self,
        *,
        actor_user_id: UUID,
        import_type: ImportType,
        import_mode: ImportMode,
        filename: str,
        mime_type: str,
        raw_bytes: bytes,
        request_id: str | None,
    ) -> ImportJobResponse: ...
    async def list_imports(self, *, page: int, limit: int) -> ImportJobListResponse: ...
    async def get_import(self, import_id: UUID) -> ImportJobResponse: ...
    async def update_mapping(
        self, *, actor_user_id: UUID, import_id: UUID, payload: ImportMappingRequest, request_id: str | None
    ) -> ImportJobResponse: ...
    async def validate_import(
        self, *, actor_user_id: UUID, import_id: UUID, request_id: str | None
    ) -> ImportPreviewResponse: ...
    async def get_preview(
        self, import_id: UUID, *, page: int, limit: int
    ) -> ImportPreviewResponse: ...
    async def execute_import(
        self, *, actor_user_id: UUID, import_id: UUID, payload: ImportExecuteRequest, request_id: str | None
    ) -> ImportJobResponse: ...
    async def cancel_import(
        self, *, actor_user_id: UUID, import_id: UUID, request_id: str | None
    ) -> ImportJobResponse: ...
    async def get_errors(
        self, import_id: UUID, *, page: int, limit: int
    ) -> ImportErrorsResponse: ...
    async def get_report(self, import_id: UUID) -> ImportReportResponse: ...


def compute_sha256_hex(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def build_default_mapping(import_type: ImportType, filename: str, raw_bytes: bytes) -> tuple[list[str], dict[str, list[str]], dict[str, dict[str, str]]]:
    parsed = parse_import_upload(filename, raw_bytes)
    sheets = [ws.sheet_name for ws in parsed.sheets]
    headers = {ws.sheet_name: list(ws.headers) for ws in parsed.sheets}
    mapping = {
        ws.sheet_name: auto_map_headers(import_type, ws.sheet_name, ws.headers)
        for ws in parsed.sheets
    }
    return sheets, headers, mapping
