"use client";

import { useEffect, useRef, useState, type DragEvent } from "react";
import { Badge, Button, Card, Input } from "@/components/ui";
import {
  formatBytes,
  getImageRoleLabel,
  getRightsStatusMeta,
  validateAltText,
  validateCatalogueImageFile,
} from "@/lib/admin/media-validation";
import {
  IMAGE_ROLES,
  PRODUCT_GALLERY_LIMIT,
  VARIANT_GALLERY_LIMIT,
  type AdminProductImage,
  type ImageRole,
  type ProductImageUploadBatchResponse,
} from "@/types/media";
import type { ProductVariant } from "@/types/products";

export interface ProductMediaPanelProps {
  readonly productId: string;
  readonly variants: ReadonlyArray<ProductVariant>;
  readonly canManage: boolean;
  readonly onMediaChanged?: () => void;
}

export function ProductMediaPanel({
  productId,
  variants,
  canManage,
  onMediaChanged,
}: ProductMediaPanelProps) {
  const [images, setImages] = useState<ReadonlyArray<AdminProductImage>>([]);
  const [isLoading, setIsLoading] = useState(true);
  const [refreshTick, setRefreshTick] = useState(0);
  const [feedback, setFeedback] = useState<{
    readonly type: "success" | "error" | "warning";
    readonly text: string;
  } | null>(null);

  const [selectedVariantId, setSelectedVariantId] = useState("");
  const [uploadRole, setUploadRole] = useState<ImageRole>("gallery");
  const [uploadAlt, setUploadAlt] = useState("");
  const [sourceRef, setSourceRef] = useState("");
  const [isDragging, setIsDragging] = useState(false);

  const [uploadProgress, setUploadProgress] = useState<number | null>(null);
  const [isUploading, setIsUploading] = useState(false);
  const [localPreviewUrl, setLocalPreviewUrl] = useState<string | null>(null);

  const [busyId, setBusyId] = useState<string | null>(null);
  const [editingAltId, setEditingAltId] = useState<string | null>(null);
  const [editingAltValue, setEditingAltValue] = useState("");
  const [previewImage, setPreviewImage] = useState<AdminProductImage | null>(null);

  const fileInputRef = useRef<HTMLInputElement | null>(null);
  const replaceInputRef = useRef<HTMLInputElement | null>(null);
  const replaceTargetRef = useRef<AdminProductImage | null>(null);
  const lastTriggerRef = useRef<HTMLElement | null>(null);
  const previewCloseRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    const controller = new AbortController();
    void (async () => {
      try {
        const res = await fetch(`/api/admin/products/${productId}/images`, {
          credentials: "same-origin",
          cache: "no-store",
          signal: controller.signal,
        });
        if (controller.signal.aborted) return;
        if (res.ok) {
          setImages((await res.json()) as ReadonlyArray<AdminProductImage>);
        } else {
          setFeedback({ type: "error", text: "Unable to load product images." });
        }
      } catch {
        if (!controller.signal.aborted) {
          setFeedback({ type: "error", text: "Network error loading product media." });
        }
      } finally {
        if (!controller.signal.aborted) setIsLoading(false);
      }
    })();
    return () => controller.abort();
  }, [productId, refreshTick]);

  useEffect(() => {
    return () => {
      if (localPreviewUrl) URL.revokeObjectURL(localPreviewUrl);
    };
  }, [localPreviewUrl]);

  useEffect(() => {
    if (!previewImage) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        setPreviewImage(null);
        lastTriggerRef.current?.focus();
      }
    };
    document.addEventListener("keydown", onKey);
    previewCloseRef.current?.querySelector<HTMLButtonElement>("button")?.focus();
    return () => document.removeEventListener("keydown", onKey);
  }, [previewImage]);

  const scopeImages = images.filter((img) =>
    selectedVariantId ? img.variant_id === selectedVariantId : img.variant_id === null,
  );
  const scopeLimit = selectedVariantId ? VARIANT_GALLERY_LIMIT : PRODUCT_GALLERY_LIMIT;

  function triggerRefresh() {
    setRefreshTick((t) => t + 1);
    onMediaChanged?.();
  }

  function handleFiles(fileList: FileList | null) {
    if (!fileList || fileList.length === 0 || !canManage) return;
    const files = Array.from(fileList);
    for (const f of files) {
      const err = validateCatalogueImageFile(f);
      if (err) {
        setFeedback({ type: "error", text: err });
        return;
      }
    }
    if (localPreviewUrl) URL.revokeObjectURL(localPreviewUrl);
    const preview = URL.createObjectURL(files[0]!);
    setLocalPreviewUrl(preview);

    const formData = new FormData();
    for (const f of files) formData.append("files", f);
    formData.append("image_role", uploadRole);
    if (selectedVariantId) formData.append("variant_id", selectedVariantId);
    if (uploadAlt.trim()) formData.append("alt_text", uploadAlt.trim());
    if (sourceRef.trim()) formData.append("source_reference", sourceRef.trim());

    setIsUploading(true);
    setUploadProgress(null);
    setFeedback(null);

    const xhr = new XMLHttpRequest();
    xhr.open("POST", `/api/admin/products/${productId}/images`);
    xhr.withCredentials = true;
    xhr.upload.onprogress = (evt) => {
      if (evt.lengthComputable && evt.total > 0) {
        setUploadProgress(Math.round((evt.loaded / evt.total) * 100));
      } else {
        setUploadProgress(null);
      }
    };
    xhr.onload = () => {
      setIsUploading(false);
      setUploadProgress(null);
      URL.revokeObjectURL(preview);
      setLocalPreviewUrl(null);
      if (fileInputRef.current) fileInputRef.current.value = "";
      try {
        const body = JSON.parse(xhr.responseText || "{}") as ProductImageUploadBatchResponse & {
          error?: { message?: string };
        };
        if (xhr.status >= 200 && xhr.status < 300) {
          if (body.failed_count > 0) {
            const firstErr = body.results.find((r) => r.status === "failed")?.error_message ?? "Some files failed.";
            setFeedback({
              type: "warning",
              text: `${body.succeeded_count} uploaded, ${body.failed_count} failed (${firstErr}).`,
            });
          } else {
            setFeedback({
              type: "success",
              text: `${body.succeeded_count} image(s) uploaded and normalized to WebP (rights pending verification).`,
            });
            setUploadAlt("");
            setSourceRef("");
          }
          triggerRefresh();
        } else {
          setFeedback({
            type: "error",
            text: body.error?.message ?? "Upload failed. Existing images were preserved.",
          });
        }
      } catch {
        setFeedback({ type: "error", text: "Unexpected upload response." });
      }
    };
    xhr.onerror = () => {
      setIsUploading(false);
      setUploadProgress(null);
      URL.revokeObjectURL(preview);
      setLocalPreviewUrl(null);
      setFeedback({ type: "error", text: "Network error during image upload." });
    };
    xhr.send(formData);
  }

  function handleDrop(e: DragEvent<HTMLDivElement>) {
    e.preventDefault();
    setIsDragging(false);
    handleFiles(e.dataTransfer.files);
  }

  async function handleReplaceFile(file: File | undefined) {
    const target = replaceTargetRef.current;
    replaceTargetRef.current = null;
    if (replaceInputRef.current) replaceInputRef.current.value = "";
    if (!file || !target) return;
    const err = validateCatalogueImageFile(file);
    if (err) {
      setFeedback({ type: "error", text: err });
      return;
    }
    setBusyId(target.id);
    setFeedback(null);
    try {
      const fd = new FormData();
      fd.append("file", file);
      fd.append("expected_updated_at", target.updated_at);
      const res = await fetch(`/api/admin/products/${productId}/images/${target.id}/replace`, {
        method: "POST",
        credentials: "same-origin",
        body: fd,
      });
      if (!res.ok) {
        const body = (await res.json().catch(() => ({}))) as { error?: { message?: string } };
        setFeedback({
          type: "error",
          text: body.error?.message ?? "Replacement failed; existing image preserved.",
        });
        return;
      }
      setFeedback({
        type: "success",
        text: "Image replaced with new immutable revision (rights reset to Pending Verification).",
      });
      triggerRefresh();
    } catch {
      setFeedback({ type: "error", text: "Network error replacing image; existing image preserved." });
    } finally {
      setBusyId(null);
    }
  }

  async function handleSetPrimary(img: AdminProductImage) {
    setBusyId(img.id);
    setFeedback(null);
    try {
      const res = await fetch(`/api/admin/products/${productId}/images/${img.id}/primary`, {
        method: "POST",
        credentials: "same-origin",
      });
      if (!res.ok) {
        const body = (await res.json().catch(() => ({}))) as { error?: { message?: string } };
        setFeedback({ type: "error", text: body.error?.message ?? "Could not set primary image." });
        return;
      }
      setFeedback({ type: "success", text: "Primary image updated." });
      triggerRefresh();
    } finally {
      setBusyId(null);
    }
  }

  async function handleSaveAlt(img: AdminProductImage) {
    const err = validateAltText(editingAltValue);
    if (err) {
      setFeedback({ type: "error", text: err });
      return;
    }
    setBusyId(img.id);
    try {
      const res = await fetch(`/api/admin/products/${productId}/images/${img.id}`, {
        method: "PATCH",
        credentials: "same-origin",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          expected_updated_at: img.updated_at,
          alt_text: editingAltValue.trim(),
        }),
      });
      if (!res.ok) {
        const body = (await res.json().catch(() => ({}))) as { error?: { message?: string } };
        setFeedback({ type: "error", text: body.error?.message ?? "Could not update alt text." });
        return;
      }
      setEditingAltId(null);
      setFeedback({ type: "success", text: "Alternative text saved." });
      triggerRefresh();
    } finally {
      setBusyId(null);
    }
  }

  async function handleChangeRole(img: AdminProductImage, nextRole: ImageRole) {
    setBusyId(img.id);
    try {
      const res = await fetch(`/api/admin/products/${productId}/images/${img.id}`, {
        method: "PATCH",
        credentials: "same-origin",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ expected_updated_at: img.updated_at, image_role: nextRole }),
      });
      if (!res.ok) {
        const body = (await res.json().catch(() => ({}))) as { error?: { message?: string } };
        setFeedback({ type: "error", text: body.error?.message ?? "Role update failed." });
        return;
      }
      triggerRefresh();
    } finally {
      setBusyId(null);
    }
  }

  async function handleReorder(index: number, delta: -1 | 1) {
    const next = [...scopeImages];
    const targetIdx = index + delta;
    if (targetIdx < 0 || targetIdx >= next.length) return;
    const temp = next[index]!;
    next[index] = next[targetIdx]!;
    next[targetIdx] = temp;
    setBusyId(temp.id);
    try {
      const res = await fetch(`/api/admin/products/${productId}/images/reorder`, {
        method: "POST",
        credentials: "same-origin",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          variant_id: selectedVariantId || null,
          ordered_ids: next.map((i) => i.id),
        }),
      });
      if (!res.ok) {
        const body = (await res.json().catch(() => ({}))) as { error?: { message?: string } };
        setFeedback({ type: "error", text: body.error?.message ?? "Reorder failed." });
        return;
      }
      triggerRefresh();
    } finally {
      setBusyId(null);
    }
  }

  async function handleDelete(img: AdminProductImage) {
    setBusyId(img.id);
    setFeedback(null);
    try {
      const res = await fetch(`/api/admin/products/${productId}/images/${img.id}`, {
        method: "DELETE",
        credentials: "same-origin",
      });
      if (!res.ok && res.status !== 204) {
        const body = (await res.json().catch(() => ({}))) as { error?: { message?: string } };
        setFeedback({ type: "error", text: body.error?.message ?? "Could not delete image." });
        return;
      }
      setFeedback({ type: "success", text: "Image removed." });
      triggerRefresh();
    } finally {
      setBusyId(null);
    }
  }

  async function handleRevokeRights(img: AdminProductImage) {
    setBusyId(img.id);
    try {
      const res = await fetch(`/api/admin/products/${productId}/images/${img.id}`, {
        method: "PATCH",
        credentials: "same-origin",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ expected_updated_at: img.updated_at, rights_status: "restricted" }),
      });
      if (!res.ok) {
        const body = (await res.json().catch(() => ({}))) as { error?: { message?: string } };
        setFeedback({ type: "error", text: body.error?.message ?? "Could not restrict rights." });
        return;
      }
      setFeedback({ type: "warning", text: "Image marked restricted and removed from public eligibility." });
      triggerRefresh();
    } finally {
      setBusyId(null);
    }
  }

  return (
    <Card padding="lg" elevation="sm" className="space-y-4 bg-surface">
      <div className="flex flex-col gap-2 sm:flex-row sm:items-center sm:justify-between">
        <div>
          <h2 className="type-h4 text-foreground">
            Media ({scopeImages.length}/{scopeLimit})
          </h2>
          <p className="type-body-sm text-muted-foreground">
            JPEG, PNG, or WebP (max 15 MB, 256–8192 px). Normalized to private WebP derivatives with EXIF stripped.
          </p>
        </div>
        <select
          aria-label="Filter media by scope"
          value={selectedVariantId}
          onChange={(e) => setSelectedVariantId(e.target.value)}
          className="rounded-lg border border-border-strong bg-surface px-3 py-2 text-xs text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
        >
          <option value="">Canonical Product Gallery (max 12)</option>
          {variants.map((v) => (
            <option key={v.id} value={v.id}>
              Variant: {v.variant_name} ({v.sku}) (max 6)
            </option>
          ))}
        </select>
      </div>

      <p className="rounded-lg border border-warning/30 bg-warning-surface px-3 py-2 text-xs text-warning">
        New uploads always start as <strong>Pending Verification</strong>. Rights approval stays disabled until a dedicated <code>catalogue.media.approve_rights</code> permission is approved.
      </p>

      {feedback ? (
        <div
          role={feedback.type === "error" ? "alert" : "status"}
          className={`rounded-lg border px-3 py-2 text-xs ${
            feedback.type === "error"
              ? "border-error/30 bg-error-surface text-error"
              : feedback.type === "warning"
                ? "border-warning/30 bg-warning-surface text-warning"
                : "border-success/30 bg-success-surface text-success"
          }`}
        >
          {feedback.text}
        </div>
      ) : null}

      {canManage ? (
        <div
          onDragOver={(e) => {
            e.preventDefault();
            setIsDragging(true);
          }}
          onDragLeave={() => setIsDragging(false)}
          onDrop={handleDrop}
          className={`space-y-3 rounded-xl border-2 border-dashed p-4 transition-colors ${
            isDragging ? "border-primary bg-primary/5" : "border-border-strong bg-secondary/20"
          }`}
        >
          <div className="grid gap-3 sm:grid-cols-3">
            <Input
              id="media-upload-alt"
              label="Alt Text (optional for batch)"
              value={uploadAlt}
              onChange={(e) => setUploadAlt(e.target.value)}
            />
            <Input
              id="media-source-ref"
              label="Source / License Reference"
              value={sourceRef}
              onChange={(e) => setSourceRef(e.target.value)}
            />
            <div className="space-y-1.5">
              <label htmlFor="media-role-select" className="block text-sm font-medium text-foreground">
                Role
              </label>
              <select
                id="media-role-select"
                value={uploadRole}
                onChange={(e) => setUploadRole(e.target.value as ImageRole)}
                className="w-full rounded-lg border border-border-strong bg-surface px-3 py-2.5 text-sm text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
              >
                {IMAGE_ROLES.map((r) => (
                  <option key={r} value={r}>
                    {getImageRoleLabel(r)}
                  </option>
                ))}
              </select>
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-3">
            <input
              ref={fileInputRef}
              type="file"
              accept="image/jpeg,image/png,image/webp"
              multiple
              className="sr-only"
              aria-label="Choose product images to upload"
              onChange={(e) => handleFiles(e.target.files)}
            />
            <input
              ref={replaceInputRef}
              type="file"
              accept="image/jpeg,image/png,image/webp"
              className="sr-only"
              aria-label="Choose replacement image"
              onChange={(e) => void handleReplaceFile(e.target.files?.[0])}
            />
            <Button
              variant="secondary"
              size="sm"
              disabled={isUploading}
              onClick={() => fileInputRef.current?.click()}
            >
              {isUploading ? "Uploading…" : "Choose Images or Drop Here"}
            </Button>
            {isUploading ? (
              <span className="text-xs text-muted-foreground" role="status">
                {uploadProgress !== null
                  ? `Uploading: ${uploadProgress}%`
                  : "Processing image derivatives…"}
              </span>
            ) : null}
          </div>
        </div>
      ) : null}

      {isLoading ? (
        <p className="text-xs text-muted-foreground">Loading gallery…</p>
      ) : scopeImages.length === 0 ? (
        <p className="text-xs text-muted-foreground">
          No images uploaded for this scope yet.
        </p>
      ) : (
        <ul className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
          {scopeImages.map((img, index) => {
            const rights = getRightsStatusMeta(img.rights_status);
            const busy = busyId === img.id;
            return (
              <li
                key={img.id}
                className="flex flex-col justify-between gap-3 rounded-xl border border-border bg-surface p-3"
              >
                <div className="space-y-2">
                  <button
                    type="button"
                    onClick={(e) => {
                      lastTriggerRef.current = e.currentTarget;
                      setPreviewImage(img);
                    }}
                    className="block w-full overflow-hidden rounded-lg border border-border bg-secondary/40 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                    aria-label={`Preview ${img.alt_text}`}
                  >
                    {img.thumbnail_url ? (
                      /* eslint-disable-next-line @next/next/no-img-element -- short-lived signed URLs must bypass shared Next.js image cache */
                      <img
                        src={img.thumbnail_url}
                        alt={img.alt_text}
                        className="aspect-square w-full object-contain"
                      />
                    ) : (
                      <div className="flex aspect-square w-full items-center justify-center text-xs text-muted-foreground">
                        Preview unavailable
                      </div>
                    )}
                  </button>

                  <div className="flex flex-wrap gap-1.5">
                    <Badge variant={img.image_role === "primary" ? "success" : "neutral"}>
                      {getImageRoleLabel(img.image_role)}
                    </Badge>
                    <Badge variant={rights.variant}>{rights.label}</Badge>
                    {img.is_public_eligible ? (
                      <Badge variant="success">Public Eligible</Badge>
                    ) : (
                      <Badge variant="neutral">Internal Only</Badge>
                    )}
                  </div>

                  <p className="text-[11px] text-muted-foreground tabular-nums">
                    {img.width ?? "—"} × {img.height ?? "—"} px · {formatBytes(img.size_bytes)}
                  </p>

                  {editingAltId === img.id ? (
                    <div className="space-y-2">
                      <Input
                        id={`alt-${img.id}`}
                        label="Alternative Text"
                        value={editingAltValue}
                        onChange={(e) => setEditingAltValue(e.target.value)}
                      />
                      <div className="flex gap-2">
                        <Button size="sm" variant="primary" disabled={busy} onClick={() => void handleSaveAlt(img)}>
                          Save
                        </Button>
                        <Button size="sm" variant="ghost" onClick={() => setEditingAltId(null)}>
                          Cancel
                        </Button>
                      </div>
                    </div>
                  ) : (
                    <p className="line-clamp-2 text-xs text-foreground">{img.alt_text}</p>
                  )}
                </div>

                {canManage ? (
                  <div className="space-y-2 border-t border-border/60 pt-2">
                    <div className="flex flex-wrap gap-1.5">
                      <Button size="sm" variant="secondary" disabled={busy || index === 0} aria-label={`Move image ${index + 1} earlier`} onClick={() => void handleReorder(index, -1)}>
                        ↑
                      </Button>
                      <Button size="sm" variant="secondary" disabled={busy || index === scopeImages.length - 1} aria-label={`Move image ${index + 1} later`} onClick={() => void handleReorder(index, 1)}>
                        ↓
                      </Button>
                      {img.image_role !== "primary" ? (
                        <Button size="sm" variant="secondary" disabled={busy} onClick={() => void handleSetPrimary(img)}>
                          Set Primary
                        </Button>
                      ) : null}
                      <Button
                        size="sm"
                        variant="ghost"
                        disabled={busy}
                        onClick={() => {
                          setEditingAltId(img.id);
                          setEditingAltValue(img.alt_text);
                        }}
                      >
                        Edit Alt
                      </Button>
                    </div>
                    <div className="flex flex-wrap items-center gap-1.5">
                      <select
                        aria-label={`Role for ${img.alt_text}`}
                        value={img.image_role}
                        disabled={busy}
                        onChange={(e) => void handleChangeRole(img, e.target.value as ImageRole)}
                        className="rounded border border-border-strong bg-surface px-2 py-1 text-[11px] text-foreground"
                      >
                        {IMAGE_ROLES.map((r) => (
                          <option key={r} value={r}>
                            {getImageRoleLabel(r)}
                          </option>
                        ))}
                      </select>
                      <Button
                        size="sm"
                        variant="secondary"
                        disabled={busy}
                        onClick={() => {
                          replaceTargetRef.current = img;
                          replaceInputRef.current?.click();
                        }}
                      >
                        Replace
                      </Button>
                      {img.is_public_eligible ? (
                        <Button size="sm" variant="ghost" disabled={busy} onClick={() => void handleRevokeRights(img)}>
                          Restrict
                        </Button>
                      ) : null}
                      <Button size="sm" variant="ghost" disabled={busy} onClick={() => void handleDelete(img)}>
                        Remove
                      </Button>
                    </div>
                  </div>
                ) : null}
              </li>
            );
          })}
        </ul>
      )}

      {previewImage ? (
        <div
          role="dialog"
          aria-modal="true"
          aria-label={`Preview: ${previewImage.alt_text}`}
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/70 p-4"
        >
          <div
            ref={previewCloseRef}
            className="max-h-[90vh] w-full max-w-3xl space-y-3 overflow-y-auto rounded-2xl bg-surface p-5 shadow-xl"
          >
            <div className="flex items-start justify-between gap-3">
              <div>
                <p className="text-sm font-medium text-foreground">{previewImage.alt_text}</p>
                <p className="text-xs text-muted-foreground tabular-nums">
                  {getImageRoleLabel(previewImage.image_role)} · {previewImage.width ?? "—"} × {previewImage.height ?? "—"} px · {formatBytes(previewImage.size_bytes)}
                </p>
              </div>
              <Button
                variant="secondary"
                size="sm"
                onClick={() => {
                  setPreviewImage(null);
                  lastTriggerRef.current?.focus();
                }}
              >
                Close
              </Button>
            </div>
            {previewImage.preview_url ? (
              /* eslint-disable-next-line @next/next/no-img-element -- short-lived signed URLs must bypass shared Next.js image cache */
              <img
                src={previewImage.preview_url}
                alt={previewImage.alt_text}
                className="max-h-[65vh] w-full rounded-lg object-contain"
              />
            ) : (
              <p className="text-sm text-muted-foreground">Signed preview URL unavailable.</p>
            )}
          </div>
        </div>
      ) : null}
    </Card>
  );
}
