export type ImportType =
  | "products"
  | "variants"
  | "attributes"
  | "offers"
  | "price_availability"
  | "workbook";

export type ImportMode = "CREATE_ONLY" | "UPDATE_ONLY" | "UPSERT";

export type ImportStatus =
  | "uploaded"
  | "validating"
  | "validation_failed"
  | "ready_for_import"
  | "queued"
  | "processing"
  | "completed"
  | "partially_completed"
  | "failed"
  | "cancelled"
  | "reconciliation_required";

export interface TemplateFieldSpec {
  readonly name: string;
  readonly required: boolean;
  readonly data_type: string;
  readonly description: string;
  readonly allowed_values?: ReadonlyArray<string> | null;
  readonly relationship_key?: string | null;
  readonly example: string;
}

export interface ImportTemplateSummary {
  readonly template_type: ImportType;
  readonly title: string;
  readonly version: string;
  readonly description: string;
  readonly supported_formats: ReadonlyArray<"csv" | "xlsx">;
  readonly required_permissions: ReadonlyArray<string>;
  readonly fields: ReadonlyArray<TemplateFieldSpec>;
  readonly notes: ReadonlyArray<string>;
}

export interface ImportTemplateListResponse {
  readonly items: ReadonlyArray<ImportTemplateSummary>;
  readonly xlsx_engine_note: string;
}

export interface ImportRowPreviewItem {
  readonly id: string;
  readonly sheet_name: string;
  readonly row_number: number;
  readonly normalized_payload: Readonly<Record<string, unknown>>;
  readonly validation_status: "pending" | "valid" | "invalid";
  readonly execution_status:
    | "pending"
    | "succeeded"
    | "failed"
    | "skipped"
    | "reconciliation_required";
  readonly proposed_action?: "create" | "update" | "skip" | "conflict" | null;
  readonly error_codes: ReadonlyArray<string>;
  readonly error_messages: ReadonlyArray<string>;
  readonly warning_messages: ReadonlyArray<string>;
  readonly resource_id?: string | null;
  readonly processed_at?: string | null;
}

export interface ImportJobResponse {
  readonly id: string;
  readonly created_by: string;
  readonly import_type: ImportType;
  readonly import_mode: ImportMode;
  readonly template_version: string;
  readonly source_filename: string;
  readonly source_file_sha256: string;
  readonly source_mime_type: string;
  readonly source_size_bytes: number;
  readonly status: ImportStatus;
  readonly validation_version: string;
  readonly mapping_config: Readonly<Record<string, Readonly<Record<string, string>>>>;
  readonly detected_sheets: ReadonlyArray<string>;
  readonly detected_headers: Readonly<Record<string, ReadonlyArray<string>>>;
  readonly validation_snapshot_hash?: string | null;
  readonly validation_confirmed_at?: string | null;
  readonly allow_partial_import: boolean;
  readonly background_job_id?: string | null;
  readonly total_rows: number;
  readonly valid_rows: number;
  readonly invalid_rows: number;
  readonly warning_count: number;
  readonly processed_rows: number;
  readonly successful_rows: number;
  readonly failed_rows: number;
  readonly skipped_rows: number;
  readonly created_count: number;
  readonly updated_count: number;
  readonly cancellation_requested_at?: string | null;
  readonly error_summary?: string | null;
  readonly retention_expires_at: string;
  readonly created_at: string;
  readonly started_at?: string | null;
  readonly completed_at?: string | null;
  readonly updated_at: string;
}

export interface ImportJobListResponse {
  readonly items: ReadonlyArray<ImportJobResponse>;
  readonly total: number;
  readonly page: number;
  readonly limit: number;
  readonly total_pages: number;
}

export interface ImportPreviewResponse {
  readonly import_job_id: string;
  readonly status: ImportStatus;
  readonly validation_version: string;
  readonly validation_snapshot_hash?: string | null;
  readonly total_rows: number;
  readonly valid_rows: number;
  readonly invalid_rows: number;
  readonly warning_count: number;
  readonly proposed_creates: number;
  readonly proposed_updates: number;
  readonly conflicting_records: number;
  readonly unresolved_references: number;
  readonly publication_impact: string;
  readonly rows: ReadonlyArray<ImportRowPreviewItem>;
  readonly page: number;
  readonly limit: number;
  readonly total_pages: number;
}

export interface ImportReportResponse {
  readonly import_job_id: string;
  readonly source_filename: string;
  readonly import_type: ImportType;
  readonly import_mode: ImportMode;
  readonly template_version: string;
  readonly status: ImportStatus;
  readonly created_at: string;
  readonly started_at?: string | null;
  readonly completed_at?: string | null;
  readonly total_rows: number;
  readonly created_count: number;
  readonly updated_count: number;
  readonly skipped_rows: number;
  readonly failed_rows: number;
  readonly error_count: number;
  readonly errors: ReadonlyArray<ImportRowPreviewItem>;
}
