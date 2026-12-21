"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { Badge, Button, Card, Container, Section } from "@/components/ui";
import {
  getImportStatusMeta,
  validateImportUploadFile,
} from "@/lib/admin/imports-validation";
import { hasAdminPermission, type AdminMeResponse } from "@/types/admin";
import type {
  ImportJobListResponse,
  ImportMode,
  ImportTemplateListResponse,
  ImportType,
} from "@/types/imports";

export interface ImportListWorkspaceProps {
  readonly admin: AdminMeResponse;
}

const IMPORT_TYPES: ReadonlyArray<{ readonly value: ImportType; readonly label: string }> = [
  { value: "products", label: "Products (Draft Only)" },
  { value: "variants", label: "Product Variants" },
  { value: "attributes", label: "Attributes" },
  { value: "offers", label: "Retailer Offers" },
  { value: "price_availability", label: "Price & Availability Updates" },
  { value: "workbook", label: "Combined Multi-Sheet Workbook (.xlsx)" },
];

const IMPORT_MODES: ReadonlyArray<{ readonly value: ImportMode; readonly label: string }> = [
  { value: "CREATE_ONLY", label: "CREATE_ONLY — reject existing identifiers" },
  { value: "UPDATE_ONLY", label: "UPDATE_ONLY — reject unmatched records" },
  { value: "UPSERT", label: "UPSERT — create or update via unique keys" },
];

export function ImportListWorkspace({ admin }: ImportListWorkspaceProps) {
  const router = useRouter();
  const canExecute = hasAdminPermission(admin.permissions, "catalogue.import.execute");

  const [templates, setTemplates] = useState<ImportTemplateListResponse | null>(null);
  const [history, setHistory] = useState<ImportJobListResponse | null>(null);
  const [historyError, setHistoryError] = useState<string | null>(null);
  const [importType, setImportType] = useState<ImportType>("products");
  const [importMode, setImportMode] = useState<ImportMode>("CREATE_ONLY");
  const [file, setFile] = useState<File | null>(null);
  const [dragActive, setDragActive] = useState(false);
  const [uploadError, setUploadError] = useState<string | null>(null);
  const [uploading, setUploading] = useState(false);

  useEffect(() => {
    let active = true;
    void (async () => {
      try {
        const [tplRes, listRes] = await Promise.all([
          fetch("/api/admin/imports/templates", { cache: "no-store" }),
          fetch("/api/admin/imports?page=1&limit=20", { cache: "no-store" }),
        ]);
        if (!active) return;
        if (tplRes.ok) {
          setTemplates((await tplRes.json()) as ImportTemplateListResponse);
        }
        if (listRes.ok) {
          setHistory((await listRes.json()) as ImportJobListResponse);
          setHistoryError(null);
        } else {
          setHistoryError(
            listRes.status === 503
              ? "Bulk import backend is disabled until PostgreSQL, private catalogue-imports Storage, and worker execution are configured."
              : "Unable to load import history right now.",
          );
        }
      } catch {
        if (active) {
          setHistoryError("Unable to reach the bulk import API right now.");
        }
      }
    })();
    return () => {
      active = false;
    };
  }, []);

  const pickFile = (candidate: File | null) => {
    if (!candidate) {
      setFile(null);
      return;
    }
    const err = validateImportUploadFile(candidate);
    if (err) {
      setFile(null);
      setUploadError(err);
      return;
    }
    setUploadError(null);
    setFile(candidate);
  };

  const handleUpload = async (event: React.FormEvent) => {
    event.preventDefault();
    if (!file || !canExecute) return;
    setUploading(true);
    setUploadError(null);
    try {
      const form = new FormData();
      form.append("file", file);
      form.append("import_type", importType);
      form.append("import_mode", importMode);
      const res = await fetch("/api/admin/imports", {
        method: "POST",
        body: form,
      });
      if (!res.ok) {
        const data = (await res.json().catch(() => null)) as { error?: { message?: string } } | null;
        setUploadError(data?.error?.message ?? "Unable to upload import file.");
        return;
      }
      const created = (await res.json()) as { id: string };
      router.push(`/admin/import/${encodeURIComponent(created.id)}`);
    } catch {
      setUploadError("Network error while uploading import file.");
    } finally {
      setUploading(false);
    }
  };

  return (
    <Section spacing="md" background="default">
      <Container size="wide" className="space-y-8">
        <div className="space-y-2">
          <p className="type-label text-primary">Ruumivo Admin · Bulk Ingestion</p>
          <h1 className="type-h1 text-foreground">Bulk Product Import & Validation</h1>
          <p className="type-body max-w-3xl text-muted-foreground">
            Upload validated CSV or macro-free XLSX files. Newly imported products
            always start in draft status. Maximum upload: 20 MB · 10,000 rows · 100 columns/sheet.
          </p>
        </div>

        {/* Step 1 — Templates */}
        <Card padding="md" className="space-y-4">
          <div className="space-y-1">
            <h2 className="type-h3 text-foreground">Step 1 — Select Template & Download</h2>
            <p className="type-body-sm text-muted-foreground">
              {templates?.xlsx_engine_note ??
                "Download versioned v1.0.0 templates with synthetic example rows."}
            </p>
          </div>
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-3">
            {IMPORT_TYPES.map((t) => (
              <div
                key={t.value}
                className="flex flex-col justify-between gap-3 rounded-lg border border-border bg-background/70 p-4"
              >
                <p className="font-sans text-sm font-semibold text-foreground">{t.label}</p>
                <div className="flex flex-wrap gap-2">
                  {t.value !== "workbook" ? (
                    <a
                      href={`/api/admin/imports/templates/${encodeURIComponent(t.value)}?format=csv`}
                      className="rounded-[4px] border border-border-strong px-3 py-1.5 text-xs font-medium text-foreground hover:bg-secondary"
                    >
                      CSV Template
                    </a>
                  ) : null}
                  <a
                    href={`/api/admin/imports/templates/${encodeURIComponent(t.value)}?format=xlsx`}
                    className="rounded-[4px] border border-border-strong px-3 py-1.5 text-xs font-medium text-foreground hover:bg-secondary"
                  >
                    XLSX Template
                  </a>
                </div>
              </div>
            ))}
          </div>
        </Card>

        {/* Step 2 — Upload */}
        <Card padding="md" className="space-y-5">
          <div className="space-y-1">
            <h2 className="type-h3 text-foreground">Step 2 — Upload CSV or XLSX File</h2>
            {!canExecute ? (
              <p className="type-body-sm text-warning-foreground">
                Read-only view: <code>catalogue.import.execute</code> (MFA step-up) is required to upload and run imports.
              </p>
            ) : null}
          </div>

          <form onSubmit={handleUpload} className="space-y-4">
            <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
              <label className="flex flex-col gap-1 text-xs font-medium text-muted-foreground">
                <span>Import Type</span>
                <select
                  value={importType}
                  onChange={(e) => setImportType(e.target.value as ImportType)}
                  disabled={!canExecute}
                  className="min-h-10 rounded-[4px] border border-border-strong/70 bg-surface px-3 text-sm text-foreground"
                >
                  {IMPORT_TYPES.map((t) => (
                    <option key={t.value} value={t.value}>
                      {t.label}
                    </option>
                  ))}
                </select>
              </label>

              <label className="flex flex-col gap-1 text-xs font-medium text-muted-foreground">
                <span>Import Mode</span>
                <select
                  value={importMode}
                  onChange={(e) => setImportMode(e.target.value as ImportMode)}
                  disabled={!canExecute}
                  className="min-h-10 rounded-[4px] border border-border-strong/70 bg-surface px-3 text-sm text-foreground"
                >
                  {IMPORT_MODES.map((m) => (
                    <option key={m.value} value={m.value}>
                      {m.label}
                    </option>
                  ))}
                </select>
              </label>
            </div>

            <div
              onDragOver={(e) => {
                e.preventDefault();
                setDragActive(true);
              }}
              onDragLeave={() => setDragActive(false)}
              onDrop={(e) => {
                e.preventDefault();
                setDragActive(false);
                if (canExecute) pickFile(e.dataTransfer.files?.[0] ?? null);
              }}
              className={`rounded-xl border-2 border-dashed p-8 text-center transition-colors ${
                dragActive ? "border-primary bg-secondary/50" : "border-border-strong/60 bg-background/50"
              }`}
            >
              <label className="flex cursor-pointer flex-col items-center gap-2">
                <span className="font-sans text-sm font-medium text-foreground">
                  {file ? file.name : "Drag & drop CSV or macro-free XLSX here, or click to browse"}
                </span>
                <span className="type-caption text-muted-foreground">
                  {file
                    ? `${(file.size / 1024).toFixed(1)} KB selected`
                    : "Rejects .xls, .xlsm, macros, formulas, external links, and files over 20 MB"}
                </span>
                <input
                  type="file"
                  accept=".csv,.xlsx,text/csv,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
                  disabled={!canExecute}
                  onChange={(e) => pickFile(e.target.files?.[0] ?? null)}
                  className="sr-only"
                />
              </label>
            </div>

            {uploadError ? (
              <p role="alert" className="rounded-lg border border-error-border bg-error-surface px-4 py-2.5 text-sm text-error-foreground">
                {uploadError}
              </p>
            ) : null}

            <Button
              type="submit"
              variant="primary"
              size="md"
              disabled={!canExecute || !file || uploading}
              className="rounded-[4px]"
            >
              {uploading ? "Uploading…" : "Upload & Configure Mapping"}
            </Button>
          </form>
        </Card>

        {/* Import History */}
        <Card padding="md" className="space-y-4">
          <h2 className="type-h3 text-foreground">Import History</h2>
          {historyError ? (
            <p role="status" className="rounded-lg border border-border bg-secondary/45 px-4 py-3 text-sm text-muted-foreground">
              {historyError}
            </p>
          ) : !history || history.items.length === 0 ? (
            <p className="type-body-sm text-muted-foreground">
              No bulk import jobs have been uploaded yet.
            </p>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-left text-sm">
                <thead className="border-b border-border text-xs text-muted-foreground uppercase">
                  <tr>
                    <th className="py-2 pr-4">File</th>
                    <th className="py-2 pr-4">Type / Mode</th>
                    <th className="py-2 pr-4">Status</th>
                    <th className="py-2 pr-4">Rows</th>
                    <th className="py-2">Action</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-border">
                  {history.items.map((job) => {
                    const meta = getImportStatusMeta(job.status);
                    return (
                      <tr key={job.id}>
                        <td className="py-3 pr-4 font-medium text-foreground">{job.source_filename}</td>
                        <td className="py-3 pr-4 text-muted-foreground">
                          {job.import_type} · {job.import_mode}
                        </td>
                        <td className="py-3 pr-4">
                          <Badge variant={meta.variant}>{meta.label}</Badge>
                        </td>
                        <td className="py-3 pr-4 text-muted-foreground">
                          {job.processed_rows}/{job.total_rows}
                        </td>
                        <td className="py-3">
                          <Link
                            href={`/admin/import/${encodeURIComponent(job.id)}`}
                            className="font-medium text-primary hover:underline"
                          >
                            Open
                          </Link>
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}
        </Card>
      </Container>
    </Section>
  );
}
