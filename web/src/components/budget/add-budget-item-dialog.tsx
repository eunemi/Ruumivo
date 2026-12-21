"use client";

import { useEffect, useRef, useState } from "react";
import { Button, Input, buttonVariants } from "@/components/ui";
import type { BudgetCurrency } from "@/types/budget";

export interface AddBudgetItemDialogProps {
  readonly open: boolean;
  readonly currency: BudgetCurrency;
  readonly categories: ReadonlyArray<{ readonly id: string; readonly name: string }>;
  readonly submitting: boolean;
  readonly onSubmit: (payload: {
    category_id: string;
    item_name: string;
    quantity: number;
    estimated_unit_price: string | null;
    actual_unit_price: string | null;
  }) => void;
  readonly onClose: () => void;
}

export function AddBudgetItemDialog({
  open,
  currency,
  categories,
  submitting,
  onSubmit,
  onClose,
}: AddBudgetItemDialogProps) {
  const [itemName, setItemName] = useState("");
  const [categoryId, setCategoryId] = useState(categories[0]?.id ?? "");
  const [quantity, setQuantity] = useState("1");
  const [estimated, setEstimated] = useState("");
  const [actual, setActual] = useState("");
  const [formErr, setFormErr] = useState<string | null>(null);
  const dialogRef = useRef<HTMLDivElement>(null);
  const closeRef = useRef<HTMLButtonElement>(null);

  useEffect(() => {
    if (!open) return;
    closeRef.current?.focus();
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose, open]);

  if (!open) return null;

  const handleSave = (e: React.FormEvent) => {
    e.preventDefault();
    const trimmedName = itemName.trim();
    const qtyNum = Number.parseInt(quantity, 10);
    if (!trimmedName) {
      setFormErr("Item name is required.");
      return;
    }
    if (!categoryId) {
      setFormErr("Select a furniture category.");
      return;
    }
    if (!Number.isInteger(qtyNum) || qtyNum < 1) {
      setFormErr("Quantity must be a positive integer.");
      return;
    }
    if (estimated.trim() && !/^\d+(?:\.\d{1,2})?$/.test(estimated.trim())) {
      setFormErr("Estimated unit price must be a non-negative decimal (max 2 places).");
      return;
    }
    if (actual.trim() && !/^\d+(?:\.\d{1,2})?$/.test(actual.trim())) {
      setFormErr("Actual unit price must be a non-negative decimal (max 2 places).");
      return;
    }
    setFormErr(null);
    onSubmit({
      category_id: categoryId,
      item_name: trimmedName,
      quantity: qtyNum,
      estimated_unit_price: estimated.trim() || null,
      actual_unit_price: actual.trim() || null,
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
        ref={dialogRef}
        role="dialog"
        aria-modal="true"
        aria-labelledby="add-budget-item-title"
        className="w-full max-w-md space-y-4 rounded-2xl border border-border bg-surface p-5 shadow-[var(--shadow-elevated)]"
      >
        <div className="flex items-start justify-between gap-2 border-b border-border pb-3">
          <div>
            <p className="type-caption text-primary">Manual Entry ({currency})</p>
            <h3 id="add-budget-item-title" className="type-h4 text-foreground">
              Add Budget Item
            </h3>
          </div>
          <button
            ref={closeRef}
            type="button"
            onClick={onClose}
            className={buttonVariants({ variant: "outline", size: "sm", className: "rounded-[4px]" })}
          >
            Cancel
          </button>
        </div>

        <form onSubmit={handleSave} className="space-y-3">
          <Input
            id="budget-item-name"
            label="Item name"
            value={itemName}
            onChange={(e) => setItemName(e.target.value)}
            placeholder="e.g., Solid Oak Side Table"
          />
          <label className="block space-y-1 text-xs">
            <span className="font-medium text-foreground">Category</span>
            <select
              value={categoryId}
              onChange={(e) => setCategoryId(e.target.value)}
              className="w-full rounded-[4px] border border-border bg-background px-2 py-2 text-xs text-foreground"
            >
              {categories.length === 0 ? (
                <option value="">No categories loaded</option>
              ) : (
                categories.map((c) => (
                  <option key={c.id} value={c.id}>
                    {c.name}
                  </option>
                ))
              )}
            </select>
          </label>
          <div className="grid grid-cols-3 gap-2">
            <Input
              id="budget-item-qty"
              label="Qty"
              inputMode="numeric"
              value={quantity}
              onChange={(e) => setQuantity(e.target.value)}
            />
            <Input
              id="budget-item-est"
              label="Est. Unit"
              inputMode="decimal"
              placeholder="Optional"
              value={estimated}
              onChange={(e) => setEstimated(e.target.value)}
            />
            <Input
              id="budget-item-act"
              label="Actual Unit"
              inputMode="decimal"
              placeholder="Optional"
              value={actual}
              onChange={(e) => setActual(e.target.value)}
            />
          </div>
          {formErr ? <p className="text-xs text-error">{formErr}</p> : null}
          <p className="type-caption text-muted-foreground">
            User-entered amounts are clearly tagged as manual values; unknown prices are never counted as zero.
          </p>
          <div className="flex justify-end gap-2 border-t border-border pt-3">
            <Button type="button" variant="outline" size="sm" onClick={onClose} className="rounded-[4px]">
              Close
            </Button>
            <Button type="submit" variant="primary" size="sm" disabled={submitting} className="rounded-[4px]">
              {submitting ? "Adding…" : "Add Item"}
            </Button>
          </div>
        </form>
      </div>
    </div>
  );
}
