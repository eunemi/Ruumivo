"use client";

import { useEffect, useState } from "react";
import { Button, Input, buttonVariants } from "@/components/ui";

export interface CreateWishlistDialogProps {
  readonly open: boolean;
  readonly mode: "create" | "edit";
  readonly initialName?: string;
  readonly initialDescription?: string;
  readonly submitting: boolean;
  readonly onSubmit: (values: { readonly name: string; readonly description: string | null }) => void;
  readonly onClose: () => void;
}

export function CreateWishlistDialog({
  open,
  mode,
  initialName = "",
  initialDescription = "",
  submitting,
  onSubmit,
  onClose,
}: CreateWishlistDialogProps) {
  const [name, setName] = useState(initialName);
  const [description, setDescription] = useState(initialDescription);

  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose, open]);

  if (!open) return null;

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    if (!name.trim()) return;
    onSubmit({ name: name.trim(), description: description.trim() || null });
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
        aria-labelledby="wishlist-dialog-title"
        className="w-full max-w-md space-y-4 rounded-2xl border border-border bg-surface p-5 shadow-[var(--shadow-elevated)]"
      >
        <div className="flex items-start justify-between gap-2 border-b border-border pb-3">
          <h3 id="wishlist-dialog-title" className="type-h4 text-foreground">
            {mode === "create" ? "Create Wishlist Collection" : "Edit Collection"}
          </h3>
          <button
            type="button"
            onClick={onClose}
            className={buttonVariants({ variant: "outline", size: "sm", className: "rounded-[4px]" })}
          >
            Cancel
          </button>
        </div>

        <form onSubmit={handleSubmit} className="space-y-3">
          <Input
            id="wishlist-name-input"
            label="Collection name"
            maxLength={100}
            required
            value={name}
            onChange={(e) => setName(e.target.value)}
            placeholder="e.g., Living Room Refresh"
          />
          <label htmlFor="wishlist-desc-input" className="block space-y-1 text-xs">
            <span className="font-medium text-muted-foreground">Description (optional)</span>
            <textarea
              id="wishlist-desc-input"
              maxLength={500}
              rows={3}
              value={description}
              onChange={(e) => setDescription(e.target.value)}
              placeholder="Short note about this collection..."
              className="w-full rounded-[4px] border border-border bg-background px-3 py-2 text-xs text-foreground focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring"
            />
          </label>
          <div className="flex justify-end gap-2 pt-1">
            <Button variant="outline" size="sm" onClick={onClose} disabled={submitting} className="rounded-[4px]">
              Cancel
            </Button>
            <Button variant="primary" size="sm" type="submit" disabled={submitting || !name.trim()} className="rounded-[4px]">
              {submitting ? "Saving..." : mode === "create" ? "Create Collection" : "Save Changes"}
            </Button>
          </div>
        </form>
      </div>
    </div>
  );
}
