import type { ImportStatus } from "@/types/imports";

export const MAX_IMPORT_FILE_BYTES = 20 * 1024 * 1024; // 20 MB

const TERMINAL_STATUSES: ReadonlySet<ImportStatus> = new Set([
  "completed",
  "partially_completed",
  "failed",
  "cancelled",
  "reconciliation_required",
]);

const ACTIVE_STATUSES: ReadonlySet<ImportStatus> = new Set([
  "uploaded",
  "validating",
  "queued",
  "processing",
]);

export function validateImportUploadFile(file: {
  readonly name: string;
  readonly size: number;
}): string | null {
  if (!file.name || file.size <= 0) {
    return "Select a non-empty CSV or XLSX file.";
  }
  if (file.size > MAX_IMPORT_FILE_BYTES) {
    return "Import file exceeds the 20 MB upload limit.";
  }
  const lower = file.name.trim().toLowerCase();
  if (lower.endsWith(".xls") || lower.endsWith(".xlsm")) {
    return "Legacy .xls and macro-enabled .xlsm files are not allowed. Upload .csv or macro-free .xlsx.";
  }
  if (!lower.endsWith(".csv") && !lower.endsWith(".xlsx")) {
    return "Only .csv and macro-free .xlsx files are permitted.";
  }
  if (lower.includes("..") || lower.includes("/") || lower.includes("\\")) {
    return "Filename contains invalid path characters.";
  }
  return null;
}

export function isTerminalImportStatus(status: ImportStatus): boolean {
  return TERMINAL_STATUSES.has(status);
}

export function isActiveImportStatus(status: ImportStatus): boolean {
  return ACTIVE_STATUSES.has(status);
}

export function getImportStatusMeta(status: ImportStatus): {
  readonly label: string;
  readonly variant: "success" | "warning" | "error" | "neutral" | "primary";
} {
  switch (status) {
    case "completed":
      return { label: "Completed", variant: "success" };
    case "partially_completed":
      return { label: "Partially Completed", variant: "warning" };
    case "reconciliation_required":
      return { label: "Reconciliation Required", variant: "error" };
    case "failed":
      return { label: "Failed", variant: "error" };
    case "validation_failed":
      return { label: "Validation Failed", variant: "warning" };
    case "cancelled":
      return { label: "Cancelled", variant: "neutral" };
    case "ready_for_import":
      return { label: "Ready for Import", variant: "primary" };
    case "processing":
      return { label: "Processing", variant: "primary" };
    case "queued":
      return { label: "Queued", variant: "neutral" };
    case "validating":
      return { label: "Validating", variant: "neutral" };
    default:
      return { label: "Uploaded", variant: "neutral" };
  }
}

export function computeActualProgressPercent(
  processedRows: number,
  totalRows: number,
): number {
  if (totalRows <= 0 || processedRows <= 0) return 0;
  if (processedRows >= totalRows) return 100;
  return Math.floor((processedRows / totalRows) * 100);
}
