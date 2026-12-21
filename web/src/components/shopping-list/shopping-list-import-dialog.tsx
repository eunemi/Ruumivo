"use client";

import { useEffect, useState } from "react";
import { FormError } from "@/components/auth/form-error";
import { Button, Input, buttonVariants } from "@/components/ui";
import type { ShoppingListImportPreviewResponse, ShoppingListImportPreviewRow } from "@/types/shopping-list";

export interface ShoppingListImportDialogProps {
  readonly open: boolean;
  readonly listId: string;
  readonly version: number;
  readonly submitting: boolean;
  readonly onImported: () => void;
  readonly onClose: () => void;
}

export function ShoppingListImportDialog({
  open,
  listId,
  version,
  submitting,
  onImported,
  onClose,
}: ShoppingListImportDialogProps) {
  const [sourceKind, setSourceKind] = useState<"wishlist" | "budget_plan">("wishlist");
  const [sourceId, setSourceId] = useState("");
  const [rows, setRows] = useState<ReadonlyArray<ShoppingListImportPreviewRow>>([]);
  const [selected, setSelected] = useState<Set<string>>(new Set());
  const [busy, setBusy] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose, open]);

  if (!open) return null;

  const handlePreview = async () => {
    setBusy(true);
    setErrorMsg(null);
    try {
      const body =
        sourceKind === "wishlist"
          ? { source_kind: "wishlist", wishlist_id: sourceId.trim() }
          : { source_kind: "budget_plan", budget_plan_id: sourceId.trim() };
      const res = await fetch(`/api/shopping-lists/${encodeURIComponent(listId)}/import/preview`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        cache: "no-store",
        body: JSON.stringify(body),
      });
      const data = (await res.json().catch(() => null)) as unknown;
      if (!res.ok) {
        setErrorMsg("Could not load import preview. Verify the source UUID and ownership.");
        return;
      }
      const parsed = data as ShoppingListImportPreviewResponse;
      setRows(parsed.rows);
      setSelected(new Set(parsed.rows.filter((r) => r.eligible).map((r) => r.source_id)));
    } finally {
      setBusy(false);
    }
  };

  const handleConfirm = async () => {
    const chosen = rows.filter((r) => r.eligible && selected.has(r.source_id));
    if (chosen.length === 0) return;
    setBusy(true);
    setErrorMsg(null);
    try {
      const res = await fetch(`/api/shopping-lists/${encodeURIComponent(listId)}/import/confirm`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        cache: "no-store",
        body: JSON.stringify({
          expected_version: version,
          confirm_import: true,
          items: chosen.map((r) => ({
            source_kind: r.source_kind,
            source_id: r.source_id,
            product_id: r.product_id,
            variant_id: r.variant_id,
            retailer_offer_id: r.retailer_offer_id,
            budget_item_id: r.budget_item_id,
            item_name: r.item_name,
            quantity: r.quantity,
          })),
        }),
      });
      if (!res.ok) {
        setErrorMsg("Could not confirm import. Reload and retry.");
        return;
      }
      onImported();
      onClose();
    } finally {
      setBusy(false);
    }
  };

  const toggle = (sid: string) => {
    setSelected((prev) => {
      const next = new Set(prev);
      if (next.has(sid)) next.delete(sid);
      else next.add(sid);
      return next;
    });
  };

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-foreground/60 p-4 backdrop-blur-[2px]"
      onClick={(e) => {
        if (e.target === e.currentTarget) onClose();
      }}
    >
      <div
        role="dialog"
        aria-modal="true"
        aria-labelledby="sl-import-title"
        className="max-h-[85vh] w-full max-w-lg space-y-4 overflow-y-auto rounded-2xl border border-border bg-surface p-5 shadow-[var(--shadow-elevated)]"
      >
        <div className="flex items-start justify-between gap-2 border-b border-border pb-3">
          <h3 id="sl-import-title" className="type-h4 text-foreground">
            Import Items (Preview & Confirm)
          </h3>
          <button
            type="button"
            onClick={onClose}
            className={buttonVariants({ variant: "outline", size: "sm", className: "rounded-[4px]" })}
          >
            Cancel
          </button>
        </div>

        {errorMsg ? <FormError title="Import failed" message={errorMsg} /> : null}

        <div className="grid grid-cols-3 gap-2 text-xs">
          <label className="space-y-1">
            <span className="block font-medium text-muted-foreground">Source</span>
            <select
              value={sourceKind}
              onChange={(e) => {
                setSourceKind(e.target.value as "wishlist" | "budget_plan");
                setRows([]);
              }}
              className="w-full rounded-[4px] border border-border bg-background px-2 py-2 text-xs text-foreground"
            >
              <option value="wishlist">Wishlist</option>
              <option value="budget_plan">Budget plan</option>
            </select>
          </label>
          <div className="col-span-2">
            <Input
              id="sl-import-source-id"
              label={sourceKind === "wishlist" ? "Wishlist UUID" : "Budget plan UUID"}
              placeholder="Paste UUID"
              value={sourceId}
              onChange={(e) => setSourceId(e.target.value)}
            />
          </div>
        </div>

        <Button variant="outline" size="sm" disabled={busy || !sourceId.trim()} onClick={() => void handlePreview()} className="rounded-[4px]">
          Load Preview
        </Button>

        {rows.length > 0 ? (
          <ul className="space-y-1.5 text-xs">
            {rows.map((r) => (
              <li key={r.source_id} className="flex items-center gap-2 rounded-lg border border-border bg-background/60 p-2">
                <input
                  type="checkbox"
                  disabled={!r.eligible}
                  checked={selected.has(r.source_id)}
                  onChange={() => toggle(r.source_id)}
                  className="h-4 w-4 rounded border-border"
                />
                <span className="flex-1 text-foreground">{r.item_name} (×{r.quantity})</span>
                {!r.eligible ? <span className="text-[11px] text-warning">{r.skip_reason}</span> : null}
              </li>
            ))}
          </ul>
        ) : null}

        <div className="flex justify-end gap-2">
          <Button variant="outline" size="sm" onClick={onClose} className="rounded-[4px]">Cancel</Button>
          <Button
            variant="primary"
            size="sm"
            disabled={busy || submitting || selected.size === 0}
            onClick={() => void handleConfirm()}
            className="rounded-[4px]"
          >
            Confirm Import ({selected.size})
          </Button>
        </div>
      </div>
    </div>
  );
}
