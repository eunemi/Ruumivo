"""Typed Pydantic v2 contracts & configurable limits for Bulk Catalogue Import (PART 13.11)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

ImportType = Literal[
    "products",
    "variants",
    "attributes",
    "offers",
    "price_availability",
    "workbook",
]
ImportMode = Literal["CREATE_ONLY", "UPDATE_ONLY", "UPSERT"]
ImportStatus = Literal[
    "uploaded",
    "validating",
    "validation_failed",
    "ready_for_import",
    "queued",
    "processing",
    "completed",
    "partially_completed",
    "failed",
    "cancelled",
    "reconciliation_required",
]
RowValidationStatus = Literal["pending", "valid", "invalid"]
RowExecutionStatus = Literal[
    "pending",
    "succeeded",
    "failed",
    "skipped",
    "reconciliation_required",
]
ProposedAction = Literal["create", "update", "skip", "conflict"]

ACTIVE_IMPORT_STATUSES: frozenset[str] = frozenset(
    {"uploaded", "validating", "queued", "processing"}
)
TERMINAL_IMPORT_STATUSES: frozenset[str] = frozenset(
    {"completed", "partially_completed", "failed", "cancelled", "reconciliation_required"}
)

CATALOGUE_IMPORTS_BUCKET = "catalogue-imports"
TEMPLATE_VERSION = "v1.0.0"
VALIDATION_POLICY_VERSION = "imp-val-v1.0.0"
DEFAULT_RETENTION_DAYS = 7

_FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")


@dataclass(frozen=True, slots=True)
class ImportLimits:
    """Configurable server-side safety bounds for bulk file ingestion."""

    max_upload_bytes: int = 20 * 1024 * 1024  # 20 MB
    max_total_rows: int = 10_000
    max_columns_per_sheet: int = 100
    max_worksheets: int = 10
    batch_size: int = 100
    max_concurrent_per_admin: int = 1
    max_cell_chars: int = 4000
    max_zip_uncompressed_bytes: int = 50 * 1024 * 1024  # 50 MB
    max_zip_ratio: int = 25
    retention_days: int = DEFAULT_RETENTION_DAYS


DEFAULT_IMPORT_LIMITS = ImportLimits()


def neutralize_csv_formula_cell(value: Any) -> str:
    """Neutralizes spreadsheet formula injection in exported CSV error reports."""
    if value is None:
        return ""
    text = str(value)
    if text and text[0] in _FORMULA_PREFIXES:
        return f"'{text}"
    return text


def is_formula_injection_value(raw: str) -> bool:
    """Detects untrusted leading formula triggers in imported string cells."""
    return bool(raw) and raw[0] in _FORMULA_PREFIXES


class TemplateFieldSpec(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    name: str
    required: bool
    data_type: str
    description: str
    allowed_values: list[str] | None = None
    relationship_key: str | None = None
    example: str


class ImportTemplateSummary(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    template_type: ImportType
    title: str
    version: str = TEMPLATE_VERSION
    description: str
    supported_formats: list[Literal["csv", "xlsx"]]
    required_permissions: list[str]
    fields: list[TemplateFieldSpec]
    notes: list[str] = Field(default_factory=list)


class ImportTemplateListResponse(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    items: list[ImportTemplateSummary]
    xlsx_engine_note: str


class ImportMappingRequest(BaseModel):
    """Explicit manual mapping of source headings to allowlisted destination fields."""

    model_config = ConfigDict(extra="forbid")

    mappings: dict[str, dict[str, str]]  # sheet_name -> {source_column -> destination_field}

    @field_validator("mappings")
    @classmethod
    def _v_non_empty(cls, v: dict[str, dict[str, str]]) -> dict[str, dict[str, str]]:
        if len(v) > DEFAULT_IMPORT_LIMITS.max_worksheets:
            raise ValueError("Too many worksheets in mapping configuration.")
        for sheet, cols in v.items():
            if len(cols) > DEFAULT_IMPORT_LIMITS.max_columns_per_sheet:
                raise ValueError(f"Too many mapped columns in sheet '{sheet}'.")
            dests = [d.strip() for d in cols.values() if d.strip()]
            if len(dests) != len(set(dests)):
                raise ValueError(f"Duplicate destination field mapping detected in sheet '{sheet}'.")
        return v


class ImportExecuteRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    validation_snapshot_hash: str = Field(min_length=64, max_length=64, pattern=r"^[0-9a-f]{64}$")
    confirmed: bool = False
    allow_partial_import: bool = False
    idempotency_key: str | None = Field(default=None, min_length=8, max_length=128)


class ImportRowPreviewItem(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    id: UUID
    sheet_name: str
    row_number: int
    normalized_payload: dict[str, Any]
    validation_status: RowValidationStatus
    execution_status: RowExecutionStatus
    proposed_action: ProposedAction | None = None
    error_codes: list[str] = Field(default_factory=list)
    error_messages: list[str] = Field(default_factory=list)
    warning_messages: list[str] = Field(default_factory=list)
    resource_id: UUID | None = None
    processed_at: datetime | None = None


class ImportJobResponse(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    id: UUID
    created_by: UUID
    import_type: ImportType
    import_mode: ImportMode
    template_version: str
    source_filename: str
    source_file_sha256: str
    source_mime_type: str
    source_size_bytes: int
    status: ImportStatus
    validation_version: str
    mapping_config: dict[str, dict[str, str]]
    detected_sheets: list[str] = Field(default_factory=list)
    detected_headers: dict[str, list[str]] = Field(default_factory=dict)
    validation_snapshot_hash: str | None = None
    validation_confirmed_at: datetime | None = None
    allow_partial_import: bool = False
    background_job_id: UUID | None = None
    total_rows: int = 0
    valid_rows: int = 0
    invalid_rows: int = 0
    warning_count: int = 0
    processed_rows: int = 0
    successful_rows: int = 0
    failed_rows: int = 0
    skipped_rows: int = 0
    created_count: int = 0
    updated_count: int = 0
    cancellation_requested_at: datetime | None = None
    error_summary: str | None = None
    retention_expires_at: datetime
    created_at: datetime
    started_at: datetime | None = None
    completed_at: datetime | None = None
    updated_at: datetime


class ImportJobListResponse(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    items: list[ImportJobResponse]
    total: int = Field(ge=0)
    page: int = Field(ge=1)
    limit: int = Field(ge=1, le=100)
    total_pages: int = Field(ge=0)


class ImportPreviewResponse(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    import_job_id: UUID
    status: ImportStatus
    validation_version: str
    validation_snapshot_hash: str | None = None
    total_rows: int
    valid_rows: int
    invalid_rows: int
    warning_count: int
    proposed_creates: int
    proposed_updates: int
    conflicting_records: int
    unresolved_references: int
    publication_impact: str = "Newly imported products always remain in draft status."
    rows: list[ImportRowPreviewItem]
    page: int = Field(ge=1)
    limit: int = Field(ge=1, le=100)
    total_pages: int = Field(ge=0)


class ImportErrorsResponse(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    import_job_id: UUID
    items: list[ImportRowPreviewItem]
    total: int = Field(ge=0)
    page: int = Field(ge=1)
    limit: int = Field(ge=1, le=100)


class ImportReportResponse(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    import_job_id: UUID
    source_filename: str
    import_type: ImportType
    import_mode: ImportMode
    template_version: str
    status: ImportStatus
    created_at: datetime
    started_at: datetime | None = None
    completed_at: datetime | None = None
    total_rows: int
    created_count: int
    updated_count: int
    skipped_rows: int
    failed_rows: int
    error_count: int
    errors: list[ImportRowPreviewItem]
