"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { Badge, Button, Card, Container, Section } from "@/components/ui";
import {
  computeActualProgressPercent,
  getImportStatusMeta,
  isActiveImportStatus,
  isTerminalImportStatus,
} from "@/lib/admin/imports-validation";
import { hasAdminPermission, type AdminMeResponse } from "@/types/admin";
import type {
  ImportJobResponse,
  ImportPreviewResponse,
} from "@/types/imports";

export interface ImportDetailWorkspaceProps {
  readonly admin: AdminMeResponse;
  readonly importId: string;
}

/**
 * Guided Steps 3–8 bulk import detail workspace with real bounded polling,
 * explicit confirmation snapshot binding, cooperative cancel & CSV error export.
 */
export function ImportDetailWorkspace({
  admin,
  importId,
}: ImportDetailWorkspaceProps) {
  const canExecute = hasAdminPermission(admin.permissions, "catalogue.import.execute");
  const [job, setJob] = useState<ImportJobResponse | null>(null);
  const [preview, setPreview] = useState<ImportPreviewResponse | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [confirmed, setConfirmed] = useState(false);
  const [allowPartial, setAllowPartial] = useState(false);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    let active = true;
    let timer: ReturnType<typeof setTimeout> | null = null;
    let delayMs = 2000;

    async function load() {
      try {
        const res = await fetch(`/api/admin/imports/${encodeURIComponent(importId)}`, {
          cache: "no-store",
        });
        if (!active) return;
        if (!res.ok) {
          setError(
            res.status === 503
              ? "Bulk import backend is not configured in this environment."
              : "Unable to load import job.",
          );
          return;
        }
        const data = (await res.json()) as ImportJobResponse;
        setJob(data);
        setError(null);

        if (data.validation_snapshot_hash) {
          const prevRes = await fetch(
            `/api/admin/imports/${encodeURIComponent(importId)}/preview?page=1&limit=25`,
            { cache: "no-store" },
          );
          if (active && prevRes.ok) {
            setPreview((await prevRes.json()) as ImportPreviewResponse);
          }
        }

        if (active && !isTerminalImportStatus(data.status) && isActiveImportStatus(data.status)) {
          delayMs = Math.min(delayMs * 1.5, 10000);
          timer = setTimeout(() => void load(), delayMs);
        }
      } catch {
        if (active) setError("Unable to reach the bulk import service.");
      }
    }

    void load();
    return () => {
      active = false;
      if (timer) clearTimeout(timer);
    };
  }, [importId]);

  const runAction = async (path: string, body?: Record<string, unknown>) => {
    setBusy(true);
    setError(null);
    try {
      const res = await fetch(`/api/admin/imports/${encodeURIComponent(importId)}/${path}`, {
        method: "POST",
        headers: body ? { "Content-Type": "application/json" } : undefined,
        body: body ? JSON.stringify(body) : undefined,
      });
      if (!res.ok) {
        const d = (await res.json().catch(() => null)) as { error?: { message?: string } } | null;
        setError(d?.error?.message ?? `Action '${path}' failed.`);
        return;
      }
      if (path === "validate") {
        setPreview((await res.json()) as ImportPreviewResponse);
      } else {
        setJob((await res.json()) as ImportJobResponse);
      }
    } catch {
      setError("Network error while running import action.");
    } finally {
      setBusy(false);
    }
  };

  const progress = job
    ? computeActualProgressPercent(job.processed_rows, job.total_rows)
    : 0;
  const meta = job ? getImportStatusMeta(job.status) : null;

  return (
    <Section spacing="md" background="default">
      <Container size="wide" className="space-y-6">
        <div className="flex flex-wrap items-center justify-between gap-4">
          <div className="space-y-1">
            <Link href="/admin/import" className="type-caption text-primary hover:underline">
              ← Back to Bulk Imports
            </Link>
            <h1 className="type-h1 text-foreground">
              {job ? job.source_filename : "Import Job"}
            </h1>
          </div>
          {meta ? <Badge variant={meta.variant}>{meta.label}</Badge> : null}
        </div>

        {error ? (
          <p role="alert" className="rounded-xl border border-error-border bg-error-surface px-4 py-3 text-sm text-error-foreground">
            {error}
          </p>
        ) : null}

        {job ? (
          <>
            <Card padding="md" className="grid grid-cols-2 gap-4 sm:grid-cols-4">
              <div>
                <p className="type-caption text-muted-foreground">Total Rows</p>
                <p className="type-h3 text-foreground">{job.total_rows}</p>
              </div>
              <div>
                <p className="type-caption text-muted-foreground">Valid / Invalid</p>
                <p className="type-h3 text-foreground">
                  {job.valid_rows} / {job.invalid_rows}
                </p>
              </div>
              <div>
                <p className="type-caption text-muted-foreground">Created / Updated</p>
                <p className="type-h3 text-foreground">
                  {job.created_count} / {job.updated_count}
                </p>
              </div>
              <div>
                <p className="type-caption text-muted-foreground">Execution Progress</p>
                <p className="type-h3 text-foreground">{progress}%</p>
              </div>
            </Card>

            <Card padding="md" className="space-y-4">
              <h2 className="type-h3 text-foreground">Steps 4–7 — Validate, Confirm & Execute</h2>
              <div className="flex flex-wrap items-center gap-3">
                <Button
                  variant="secondary"
                  size="md"
                  disabled={!canExecute || busy || job.status !== "uploaded"}
                  onClick={() => void runAction("validate")}
                >
                  Run Dry-Run Validation
                </Button>
                <Button
                  variant="outline"
                  size="md"
                  disabled={!canExecute || busy || isTerminalImportStatus(job.status)}
                  onClick={() => void runAction("cancel")}
                >
                  Cancel Import
                </Button>
                <a
                  href={`/api/admin/imports/${encodeURIComponent(importId)}/errors?format=csv`}
                  className="inline-flex min-h-11 items-center rounded-[4px] border border-border-strong px-4 text-sm font-medium text-foreground hover:bg-secondary"
                >
                  Download CSV Error Report
                </a>
              </div>

              {job.validation_snapshot_hash &&
              (job.status === "ready_for_import" || job.status === "validation_failed") ? (
                <div className="space-y-3 border-t border-border pt-4">
                  <label className="flex items-center gap-2 text-sm text-foreground">
                    <input
                      type="checkbox"
                      checked={allowPartial}
                      onChange={(e) => setAllowPartial(e.target.checked)}
                    />
                    <span>Allow partial import (valid rows only; skip invalid rows & failed dependents)</span>
                  </label>
                  <label className="flex items-center gap-2 text-sm text-foreground">
                    <input
                      type="checkbox"
                      checked={confirmed}
                      onChange={(e) => setConfirmed(e.target.checked)}
                    />
                    <span>
                      I confirm executing snapshot <code>{job.validation_snapshot_hash.slice(0, 12)}…</code>{" "}
                      (products remain in draft status).
                    </span>
                  </label>
                  <Button
                    variant="primary"
                    size="md"
                    disabled={
                      !canExecute ||
                      busy ||
                      !confirmed ||
                      (job.invalid_rows > 0 && !allowPartial)
                    }
                    onClick={() =>
                      void runAction("execute", {
                        validation_snapshot_hash: job.validation_snapshot_hash,
                        confirmed: true,
                        allow_partial_import: allowPartial,
                      })
                    }
                  >
                    Confirm & Execute Import
                  </Button>
                </div>
              ) : null}
            </Card>

            {preview && preview.rows.length > 0 ? (
              <Card padding="md" className="space-y-3">
                <h2 className="type-h3 text-foreground">Row Preview & Diagnostics</h2>
                <p className="type-caption text-muted-foreground">{preview.publication_impact}</p>
                <div className="overflow-x-auto">
                  <table className="w-full text-left text-xs">
                    <thead className="border-b border-border text-muted-foreground uppercase">
                      <tr>
                        <th className="py-2 pr-3">Sheet / Row</th>
                        <th className="py-2 pr-3">Validation</th>
                        <th className="py-2 pr-3">Action</th>
                        <th className="py-2 pr-3">Execution</th>
                        <th className="py-2">Errors</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-border">
                      {preview.rows.map((r) => (
                        <tr key={r.id}>
                          <td className="py-2 pr-3">
                            {r.sheet_name} #{r.row_number}
                          </td>
                          <td className="py-2 pr-3">{r.validation_status}</td>
                          <td className="py-2 pr-3">{r.proposed_action ?? "—"}</td>
                          <td className="py-2 pr-3">{r.execution_status}</td>
                          <td className="py-2 text-error-foreground">
                            {r.error_messages.join("; ") || "—"}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </Card>
            ) : null}
          </>
        ) : null}
      </Container>
    </Section>
  );
}
