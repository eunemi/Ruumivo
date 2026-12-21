"use client";

import { useEffect, useState } from "react";
import { Button, Input, buttonVariants } from "@/components/ui";
import type { BudgetCurrency } from "@/types/budget";
import type { ShoppingListItemResponse } from "@/types/shopping-list";

export interface RecordPurchaseDialogProps {
  readonly open: boolean;
  readonly item: ShoppingListItemResponse | null;
  readonly currency: BudgetCurrency;
  readonly submitting: boolean;
  readonly onSubmit: (vals: {
    readonly quantity: number;
    readonly actual_unit_price: string | null;
    readonly additional_cost: string | null;
    readonly notes: string | null;
  }) => void;
  readonly onClose: () => void;
}

export function RecordPurchaseDialog({
  open,
  item,
  currency,
  submitting,
  onSubmit,
  onClose,
}: RecordPurchaseDialogProps) {
  const [qty, setQty] = useState("1");
  const [unitPrice, setUnitPrice] = useState("");
  const [extraCost, setExtraCost] = useState("");
  const [notes, setNotes] = useState("");

  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose, open]);

  if (!open || !item) return null;

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    const nQty = Math.max(1, Math.min(item.remaining_quantity, Number.parseInt(qty, 10) || 1));
    onSubmit({
      quantity: nQty,
      actual_unit_price: unitPrice.trim() || null,
      additional_cost: extraCost.trim() || null,
      notes: notes.trim() || null,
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
        aria-labelledby="record-purchase-title"
        className="w-full max-w-md space-y-4 rounded-2xl border border-border bg-surface p-5 shadow-[var(--shadow-elevated)]"
      >
        <div className="flex items-start justify-between gap-2 border-b border-border pb-3">
          <div>
            <p className="type-caption text-primary">Explicit Purchase Record</p>
            <h3 id="record-purchase-title" className="type-h4 text-foreground">
              Record Purchase — {item.item_name}
            </h3>
          </div>
          <button
            type="button"
            onClick={onClose}
            className={buttonVariants({ variant: "outline", size: "sm", className: "rounded-[4px]" })}
          >
            Cancel
          </button>
        </div>

        <form onSubmit={handleSubmit} className="space-y-3 text-xs">
          <Input
            id="pur-qty"
            label={`Quantity purchased (remaining: ${item.remaining_quantity})`}
            type="number"
            min={1}
            max={item.remaining_quantity}
            required
            value={qty}
            onChange={(e) => setQty(e.target.value)}
          />
          <Input
            id="pur-unit"
            label={`Actual unit price (${currency}, optional)`}
            inputMode="decimal"
            placeholder="Leave blank if unknown"
            value={unitPrice}
            onChange={(e) => setUnitPrice(e.target.value)}
          />
          <Input
            id="pur-extra"
            label={`Additional shipping/tax/install (${currency}, optional)`}
            inputMode="decimal"
            placeholder="0.00"
            value={extraCost}
            onChange={(e) => setExtraCost(e.target.value)}
          />
          <Input
            id="pur-notes"
            label="Purchase note (optional)"
            maxLength={500}
            value={notes}
            onChange={(e) => setNotes(e.target.value)}
          />
          <div className="flex justify-end gap-2 pt-1">
            <Button variant="outline" size="sm" onClick={onClose} disabled={submitting} className="rounded-[4px]">
              Cancel
            </Button>
            <Button variant="primary" size="sm" type="submit" disabled={submitting} className="rounded-[4px]">
              {submitting ? "Recording..." : "Save Purchase Record"}
            </Button>
          </div>
        </form>
      </div>
    </div>
  );
}
