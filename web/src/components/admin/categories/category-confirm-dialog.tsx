"use client";

import { useEffect, useRef } from "react";
import { Badge, Button, Card } from "@/components/ui";
import type { CategoryItem } from "@/types/categories";

export interface CategoryConfirmDialogProps {
  readonly mode: "archive" | "restore";
  readonly category: CategoryItem;
  readonly isSubmitting: boolean;
  readonly errorMessage: string | null;
  readonly onCancel: () => void;
  readonly onConfirm: () => void;
}

export function CategoryConfirmDialog({
  mode,
  category,
  isSubmitting,
  errorMessage,
  onCancel,
  onConfirm,
}: CategoryConfirmDialogProps) {
  const containerRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    containerRef.current?.querySelector<HTMLButtonElement>("button:not([disabled])")?.focus();
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape" && !isSubmitting) {
        onCancel();
        return;
      }
      if (event.key === "Tab" && containerRef.current) {
        const focusable = containerRef.current.querySelectorAll<HTMLElement>(
          'button:not([disabled]), [href], input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])',
        );
        if (focusable.length === 0) return;
        const first = focusable[0];
        const last = focusable[focusable.length - 1];
        if (!first || !last) return;
        if (event.shiftKey && document.activeElement === first) {
          event.preventDefault();
          last.focus();
        } else if (!event.shiftKey && document.activeElement === last) {
          event.preventDefault();
          first.focus();
        }
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [isSubmitting, onCancel]);

  const isArchive = mode === "archive";
  const descendantProducts = Math.max(
    0,
    category.subtree_product_count - category.direct_product_count,
  );

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-foreground/45 p-4"
      role="presentation"
    >
      <div
        ref={containerRef}
        role="dialog"
        aria-modal="true"
        aria-labelledby="category-lifecycle-title"
        className="w-full max-w-md"
      >
        <Card padding="lg" elevation="md" className="space-y-4 bg-surface">
          <div className="space-y-2">
            <Badge variant={isArchive ? "warning" : "success"}>
              {isArchive ? "Archive Category" : "Restore Category"}
            </Badge>
            <h2 id="category-lifecycle-title" className="type-h3 text-foreground">
              {isArchive ? `Archive "${category.name}"?` : `Restore "${category.name}"?`}
            </h2>
            <p className="type-body-sm text-muted-foreground">
              {isArchive
                ? "Archiving hides this category and its descendants from public catalogue views without deleting records or changing descendants' stored active flags."
                : "Restoring reactivates only this category. Independently inactive subcategories remain inactive until restored separately."}
            </p>
          </div>

          <div className="grid grid-cols-2 gap-3 rounded-xl border border-border bg-secondary/40 p-3 text-xs tabular-nums">
            <div>
              <p className="text-muted-foreground">Subcategories</p>
              <p className="mt-0.5 text-sm font-semibold text-foreground">
                {category.child_count} direct
              </p>
            </div>
            <div>
              <p className="text-muted-foreground">Products Affected</p>
              <p className="mt-0.5 text-sm font-semibold text-foreground">
                {category.direct_product_count} direct / {descendantProducts} nested
              </p>
            </div>
          </div>

          {errorMessage ? (
            <p role="alert" className="rounded-lg border border-error/30 bg-error-surface p-3 text-xs text-error">
              {errorMessage}
            </p>
          ) : null}

          <div className="flex flex-wrap justify-end gap-2 pt-1">
            <Button
              variant="secondary"
              size="sm"
              disabled={isSubmitting}
              onClick={onCancel}
            >
              Cancel
            </Button>
            <Button
              variant="primary"
              size="sm"
              disabled={isSubmitting}
              onClick={onConfirm}
            >
              {isSubmitting
                ? isArchive
                  ? "Archiving..."
                  : "Restoring..."
                : isArchive
                  ? "Confirm Archive"
                  : "Confirm Restore"}
            </Button>
          </div>
        </Card>
      </div>
    </div>
  );
}
