"use client";

import { useEffect, useState } from "react";
import { FormError } from "@/components/auth/form-error";
import { Button, Input, buttonVariants } from "@/components/ui";
import { formatBudgetMoney } from "@/types/budget";
import type {
  WishlistBudgetPreviewResponse,
  WishlistItemResponse,
} from "@/types/wishlist";

export interface AddWishlistItemToBudgetDialogProps {
  readonly open: boolean;
  readonly item: WishlistItemResponse | null;
  readonly onClose: () => void;
  readonly onAdded?: () => void;
}

/**
 * Explicit two-step dialog connecting a saved wishlist item to an existing room budget plan.
 * Always previews server-verified price & category/room impact before explicit confirmation.
 */
export function AddWishlistItemToBudgetDialog({
  open,
  item,
  onClose,
  onAdded,
}: AddWishlistItemToBudgetDialogProps) {
  const [budgetPlanId, setBudgetPlanId] = useState("");
  const [quantity, setQuantity] = useState("1");
  const [preview, setPreview] = useState<WishlistBudgetPreviewResponse | null>(null);
  const [busy, setBusy] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [doneMsg, setDoneMsg] = useState<string | null>(null);

  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose, open]);

  if (!open || !item) return null;

  const handlePreview = async () => {
    setBusy(true);
    setErrorMsg(null);
    setDoneMsg(null);
    try {
      const qty = Math.max(1, Math.min(999, Number.parseInt(quantity, 10) || 1));
      const res = await fetch(
        `/api/wishlists/${encodeURIComponent(item.wishlist_id)}/items/${encodeURIComponent(item.id)}/budget-preview`,
        {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          cache: "no-store",
          body: JSON.stringify({
            budget_plan_id: budgetPlanId.trim(),
            quantity: qty,
          }),
        },
      );
      const body = (await res.json().catch(() => null)) as unknown;
      if (!res.ok) {
        const msg =
          body && typeof body === "object" && "error" in body
            ? String((body as { error?: { message?: unknown } }).error?.message ?? "Preview failed.")
            : "Could not preview budget impact.";
        setErrorMsg(msg);
        return;
      }
      setPreview(body as WishlistBudgetPreviewResponse);
    } finally {
      setBusy(false);
    }
  };

  const handleConfirmAdd = async () => {
    if (!preview) return;
    setBusy(true);
    setErrorMsg(null);
    try {
      const res = await fetch(
        `/api/wishlists/${encodeURIComponent(item.wishlist_id)}/items/${encodeURIComponent(item.id)}/add-to-budget`,
        {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          cache: "no-store",
          body: JSON.stringify({
            budget_plan_id: preview.budget_plan_id,
            expected_version: preview.session_version,
            variant_id: preview.variant_id,
            retailer_offer_id: preview.retailer_offer_id,
            quantity: preview.quantity,
            allow_duplicate_catalogue_item: preview.already_in_budget,
            confirm_add: true,
          }),
        },
      );
      const body = (await res.json().catch(() => null)) as unknown;
      if (!res.ok) {
        const msg =
          body && typeof body === "object" && "error" in body
            ? String((body as { error?: { message?: unknown } }).error?.message ?? "Failed to add item.")
            : "Could not add item to room budget.";
        setErrorMsg(msg);
        return;
      }
      setDoneMsg("Added to room budget plan. Removing from Wishlist later will keep the budget item.");
      onAdded?.();
    } finally {
      setBusy(false);
    }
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
        aria-labelledby="wl-budget-title"
        className="w-full max-w-lg space-y-4 rounded-2xl border border-border bg-surface p-5 shadow-[var(--shadow-elevated)]"
      >
        <div className="flex items-start justify-between gap-2 border-b border-border pb-3">
          <div>
            <p className="type-caption text-primary">Explicit Confirmation Required</p>
            <h3 id="wl-budget-title" className="type-h4 text-foreground">
              Add &ldquo;{item.product_name}&rdquo; to Room Budget
            </h3>
          </div>
          <button
            type="button"
            onClick={onClose}
            className={buttonVariants({ variant: "outline", size: "sm", className: "rounded-[4px]" })}
          >
            Close
          </button>
        </div>

        {errorMsg ? <FormError title="Budget action failed" message={errorMsg} /> : null}
        {doneMsg ? (
          <p className="rounded-lg border border-success/40 bg-success-surface p-3 text-xs text-success">
            {doneMsg}
          </p>
        ) : null}

        <div className="grid grid-cols-3 gap-2">
          <div className="col-span-2">
            <Input
              id="wl-budget-plan-id"
              label="Room budget plan UUID"
              placeholder="Paste budget plan ID"
              value={budgetPlanId}
              onChange={(e) => {
                setBudgetPlanId(e.target.value);
                setPreview(null);
              }}
            />
          </div>
          <Input
            id="wl-budget-qty"
            label="Quantity"
            inputMode="numeric"
            value={quantity}
            onChange={(e) => {
              setQuantity(e.target.value);
              setPreview(null);
            }}
          />
        </div>

        <Button
          variant="outline"
          size="sm"
          disabled={busy || !budgetPlanId.trim()}
          onClick={() => void handlePreview()}
          className="rounded-[4px]"
        >
          {busy && !preview ? "Calculating..." : "Preview Budget Impact"}
        </Button>

        {preview ? (
          <div className="space-y-2 rounded-xl border border-border bg-background/60 p-3 text-xs tabular-nums">
            <p className="font-semibold text-foreground">
              {preview.quantity} × {formatBudgetMoney(preview.unit_price, preview.currency)} ={" "}
              {formatBudgetMoney(preview.estimated_line_cost, preview.currency)}
            </p>
            <p className="text-muted-foreground">
              Projected room spend: {formatBudgetMoney(preview.projected_expenditure_after_add, preview.currency)} ·
              Remaining: {formatBudgetMoney(preview.projected_remaining_budget, preview.currency)}
            </p>
            {preview.warnings.length > 0 ? (
              <ul className="space-y-0.5 text-warning">
                {preview.warnings.map((w, i) => (
                  <li key={i}>• {w}</li>
                ))}
              </ul>
            ) : null}
            <div className="flex justify-end gap-2 pt-2">
              <Button variant="primary" size="sm" disabled={busy || Boolean(doneMsg)} onClick={() => void handleConfirmAdd()} className="rounded-[4px]">
                {busy ? "Adding..." : "Confirm Add to Budget"}
              </Button>
            </div>
          </div>
        ) : null}
      </div>
    </div>
  );
}
