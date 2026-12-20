"use client";

import { useEffect, useRef, useState } from "react";
import { Badge, Button, Input } from "@/components/ui";
import {
  formatBytes,
  getRightsStatusMeta,
  validateAltText,
  validateCatalogueImageFile,
} from "@/lib/admin/media-validation";
import type { CategoryImage } from "@/types/media";

export interface CategoryImageDialogProps {
  readonly categoryId: string;
  readonly categoryName: string;
  readonly canUpdate: boolean;
  readonly onClose: () => void;
}

export function CategoryImageDialog({
  categoryId,
  categoryName,
  canUpdate,
  onClose,
}: CategoryImageDialogProps) {
  const [image, setImage] = useState<CategoryImage | null>(null);
  const [altText, setAltText] = useState("");
  const [sourceRef, setSourceRef] = useState("");
  const [isLoading, setIsLoading] = useState(true);
  const [isBusy, setIsBusy] = useState(false);
  const [feedback, setFeedback] = useState<string | null>(null);
  const [refreshTick, setRefreshTick] = useState(0);
  const containerRef = useRef<HTMLDivElement | null>(null);
  const fileRef = useRef<HTMLInputElement | null>(null);

  useEffect(() => {
    const controller = new AbortController();
    void (async () => {
      try {
        const res = await fetch(`/api/admin/categories/${categoryId}/image`, {
          credentials: "same-origin",
          cache: "no-store",
          signal: controller.signal,
        });
        if (controller.signal.aborted) return;
        if (res.ok) {
          const data = (await res.json()) as CategoryImage;
          setImage(data);
          setAltText(data.alt_text ?? "");
          setSourceRef(data.source_reference ?? "");
        }
      } finally {
        if (!controller.signal.aborted) setIsLoading(false);
      }
    })();
    return () => controller.abort();
  }, [categoryId, refreshTick]);

  useEffect(() => {
    containerRef.current?.querySelector<HTMLButtonElement>("button")?.focus();
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
    };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [onClose]);

  async function handleUpload(file: File | undefined) {
    if (!file) return;
    const fErr = validateCatalogueImageFile(file);
    if (fErr) {
      setFeedback(fErr);
      return;
    }
    const aErr = validateAltText(altText);
    if (aErr) {
      setFeedback(aErr);
      return;
    }
    setIsBusy(true);
    setFeedback(null);
    try {
      const fd = new FormData();
      fd.append("file", file);
      fd.append("alt_text", altText.trim());
      if (sourceRef.trim()) fd.append("source_reference", sourceRef.trim());
      const res = await fetch(`/api/admin/categories/${categoryId}/image`, {
        method: "POST",
        credentials: "same-origin",
        body: fd,
      });
      if (!res.ok) {
        const body = (await res.json().catch(() => ({}))) as { error?: { message?: string } };
        setFeedback(body.error?.message ?? "Category image upload failed.");
        return;
      }
      setRefreshTick((t) => t + 1);
      setFeedback("Category image uploaded (rights pending verification).");
    } finally {
      setIsBusy(false);
      if (fileRef.current) fileRef.current.value = "";
    }
  }

  async function handleDelete() {
    setIsBusy(true);
    setFeedback(null);
    try {
      const res = await fetch(`/api/admin/categories/${categoryId}/image`, {
        method: "DELETE",
        credentials: "same-origin",
      });
      if (!res.ok && res.status !== 204) {
        const body = (await res.json().catch(() => ({}))) as { error?: { message?: string } };
        setFeedback(body.error?.message ?? "Could not remove category image.");
        return;
      }
      setRefreshTick((t) => t + 1);
      setFeedback("Category image removed.");
    } finally {
      setIsBusy(false);
    }
  }

  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-label={`Category image for ${categoryName}`}
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 p-4"
    >
      <div
        ref={containerRef}
        className="w-full max-w-lg space-y-4 rounded-2xl bg-surface p-5 shadow-xl"
      >
        <div className="flex items-start justify-between gap-2">
          <div>
            <h2 className="type-h4 text-foreground">Category Image</h2>
            <p className="text-xs text-muted-foreground">{categoryName}</p>
          </div>
          <Button variant="ghost" size="sm" onClick={onClose}>
            Close
          </Button>
        </div>

        {feedback ? (
          <p role="status" className="rounded-lg border border-border bg-secondary/40 px-3 py-2 text-xs text-foreground">
            {feedback}
          </p>
        ) : null}

        {isLoading ? (
          <p className="text-xs text-muted-foreground">Loading category media…</p>
        ) : image?.has_image ? (
          <div className="space-y-2">
            {image.preview_url ? (
              /* eslint-disable-next-line @next/next/no-img-element -- signed URL bypasses shared Next.js image cache */
              <img
                src={image.preview_url}
                alt={image.alt_text ?? categoryName}
                className="max-h-56 w-full rounded-lg border border-border object-contain"
              />
            ) : null}
            <div className="flex flex-wrap items-center gap-2 text-xs">
              <Badge variant={getRightsStatusMeta(image.rights_status).variant}>
                {getRightsStatusMeta(image.rights_status).label}
              </Badge>
              <span className="text-muted-foreground tabular-nums">
                {image.width ?? "—"} × {image.height ?? "—"} px · {formatBytes(image.size_bytes)}
              </span>
            </div>
          </div>
        ) : (
          <p className="text-xs text-muted-foreground">No image uploaded yet.</p>
        )}

        {canUpdate ? (
          <div className="space-y-3 border-t border-border pt-3">
            <Input
              id="cat-img-alt"
              label="Alternative Text (required)"
              value={altText}
              onChange={(e) => setAltText(e.target.value)}
            />
            <Input
              id="cat-img-source"
              label="Source / License Reference"
              value={sourceRef}
              onChange={(e) => setSourceRef(e.target.value)}
            />
            <input
              ref={fileRef}
              type="file"
              accept="image/jpeg,image/png,image/webp"
              className="sr-only"
              aria-label="Choose category image"
              onChange={(e) => void handleUpload(e.target.files?.[0])}
            />
            <div className="flex flex-wrap gap-2">
              <Button variant="primary" size="sm" disabled={isBusy} onClick={() => fileRef.current?.click()}>
                {image?.has_image ? "Replace Image" : "Upload Image"}
              </Button>
              {image?.has_image ? (
                <Button variant="ghost" size="sm" disabled={isBusy} onClick={() => void handleDelete()}>
                  Remove Image
                </Button>
              ) : null}
            </div>
          </div>
        ) : (
          <p className="text-xs text-muted-foreground">
            Requires <code>catalogue.categories.update</code> permission to upload or remove category images.
          </p>
        )}
      </div>
    </div>
  );
}
