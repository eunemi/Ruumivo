"use client";

import {
  useEffect,
  useRef,
  useState,
  type ChangeEvent,
  type DragEvent,
} from "react";
import { FormError } from "@/components/auth/form-error";
import { FormStatus } from "@/components/auth/form-status";
import { Badge, Button, Card, buttonVariants } from "@/components/ui";
import {
  deleteRoomPhoto,
  DesignerApiClientError,
  getRoomPhotoSignedUrl,
  uploadRoomPhotoWithProgress,
} from "@/lib/designer/api-client";
import { ROOM_IMAGE_ACCEPT_ATTR } from "@/lib/designer/constants";
import { getDesignerErrorPresentation } from "@/lib/designer/status-presentation";
import {
  isSafePrivateImageUrl,
  validateRoomImageFileMeta,
} from "@/lib/designer/validation";
import { cn } from "@/lib/cn";
import type { RoomImageUrlResponse } from "@/types/designer";

export interface RoomPhotoPanelProps {
  readonly projectId: string;
  readonly roomId: string;
  readonly roomName: string;
  readonly hasInitialPhoto: boolean;
  readonly initialImage: RoomImageUrlResponse | null;
  readonly readOnly: boolean;
  readonly backendConfigured: boolean;
  readonly onPhotoStateChanged: (hasPhoto: boolean) => void;
  readonly onSessionExpired: () => void;
}

/**
 * Private room photograph preview, drag-and-drop upload, replacement, progress tracking,
 * and confirmed removal wired strictly to FastAPI via `/api/designer/.../image`.
 */
export function RoomPhotoPanel({
  projectId,
  roomId,
  roomName,
  hasInitialPhoto,
  initialImage,
  readOnly,
  backendConfigured,
  onPhotoStateChanged,
  onSessionExpired,
}: RoomPhotoPanelProps) {
  const fileInputRef = useRef<HTMLInputElement>(null);
  const removeTriggerRef = useRef<HTMLButtonElement>(null);
  const confirmCancelRef = useRef<HTMLButtonElement>(null);
  const uploadAbortRef = useRef<AbortController | null>(null);
  const refreshAttemptedRef = useRef(false);

  const [hasServerPhoto, setHasServerPhoto] = useState(hasInitialPhoto);
  const [signedImageUrl, setSignedImageUrl] = useState<string | null>(
    initialImage && isSafePrivateImageUrl(initialImage.image_url)
      ? initialImage.image_url
      : null,
  );
  const [isLoadingSignedUrl, setIsLoadingSignedUrl] = useState(
    hasInitialPhoto && !initialImage && backendConfigured,
  );
  const [selectedFile, setSelectedFile] = useState<File | null>(null);
  const [localPreviewUrl, setLocalPreviewUrl] = useState<string | null>(null);
  const [isDragging, setIsDragging] = useState(false);
  const [isUploading, setIsUploading] = useState(false);
  const [uploadProgress, setUploadProgress] = useState<number | null>(null);
  const [isRemoving, setIsRemoving] = useState(false);
  const [showRemoveConfirm, setShowRemoveConfirm] = useState(false);
  const [imageDimensionsLabel, setImageDimensionsLabel] = useState<
    string | null
  >(null);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const [statusMessage, setStatusMessage] = useState<string | null>(null);

  const canMutate = !readOnly && backendConfigured && !isUploading && !isRemoving;

  // Revoke temporary object URLs on replacement or unmount.
  useEffect(() => {
    const activeUrl = localPreviewUrl;
    return () => {
      if (activeUrl) {
        URL.revokeObjectURL(activeUrl);
      }
    };
  }, [localPreviewUrl]);

  // Abort any in-flight upload on unmount.
  useEffect(() => {
    return () => {
      uploadAbortRef.current?.abort();
    };
  }, []);

  // Load short-lived preview URL when room has a photo and server hydration didn't supply one.
  useEffect(() => {
    if (!hasServerPhoto || !backendConfigured || signedImageUrl) {
      return;
    }

    const controller = new AbortController();
    let cancelled = false;

    const loadPreview = async () => {
      try {
        const res = await getRoomPhotoSignedUrl({
          projectId,
          roomId,
          signal: controller.signal,
        });
        if (cancelled) {
          return;
        }
        if (isSafePrivateImageUrl(res.image_url)) {
          setSignedImageUrl(res.image_url);
        }
      } catch (error) {
        if (
          cancelled ||
          (error instanceof DOMException && error.name === "AbortError")
        ) {
          return;
        }
        if (
          error instanceof DesignerApiClientError &&
          error.details.status === 401
        ) {
          setSignedImageUrl(null);
          onSessionExpired();
          return;
        }
        if (
          error instanceof DesignerApiClientError &&
          error.details.status === 404
        ) {
          setHasServerPhoto(false);
          onPhotoStateChanged(false);
          return;
        }
        setErrorMessage("Could not load the private room photograph preview.");
      } finally {
        if (!cancelled) {
          setIsLoadingSignedUrl(false);
        }
      }
    };

    void loadPreview();

    return () => {
      cancelled = true;
      controller.abort();
    };
  }, [
    backendConfigured,
    hasServerPhoto,
    onPhotoStateChanged,
    onSessionExpired,
    projectId,
    roomId,
    signedImageUrl,
  ]);

  // Focus cancel button when remove dialog opens; close on Escape.
  useEffect(() => {
    if (!showRemoveConfirm) {
      return;
    }
    confirmCancelRef.current?.focus();
    const handleKey = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        setShowRemoveConfirm(false);
        removeTriggerRef.current?.focus();
      }
    };
    window.addEventListener("keydown", handleKey);
    return () => window.removeEventListener("keydown", handleKey);
  }, [showRemoveConfirm]);

  const clearLocalSelection = () => {
    setSelectedFile(null);
    setLocalPreviewUrl(null);
    if (fileInputRef.current) {
      fileInputRef.current.value = "";
    }
  };

  const acceptCandidateFile = (file: File | undefined) => {
    setErrorMessage(null);
    setStatusMessage(null);
    if (!file) {
      clearLocalSelection();
      return;
    }

    const check = validateRoomImageFileMeta({
      name: file.name,
      type: file.type,
      size: file.size,
    });
    if (!check.valid) {
      clearLocalSelection();
      setErrorMessage(check.error);
      return;
    }

    setSelectedFile(file);
    setLocalPreviewUrl(URL.createObjectURL(file));
  };

  const handleFileChange = (event: ChangeEvent<HTMLInputElement>) => {
    acceptCandidateFile(event.target.files?.[0]);
  };

  const handleDragOver = (event: DragEvent<HTMLDivElement>) => {
    if (!canMutate) {
      return;
    }
    event.preventDefault();
    setIsDragging(true);
  };

  const handleDragLeave = () => {
    setIsDragging(false);
  };

  const handleDrop = (event: DragEvent<HTMLDivElement>) => {
    event.preventDefault();
    setIsDragging(false);
    if (!canMutate) {
      return;
    }
    const dropped = event.dataTransfer.files?.[0];
    acceptCandidateFile(dropped);
  };

  const refreshSignedUrl = async () => {
    if (!hasServerPhoto || !backendConfigured) {
      return;
    }
    setErrorMessage(null);
    setIsLoadingSignedUrl(true);
    try {
      const res = await getRoomPhotoSignedUrl({ projectId, roomId });
      if (isSafePrivateImageUrl(res.image_url)) {
        setSignedImageUrl(res.image_url);
      } else {
        setErrorMessage("Received an invalid image preview URL.");
      }
    } catch (error) {
      if (
        error instanceof DesignerApiClientError &&
        error.details.status === 401
      ) {
        setSignedImageUrl(null);
        onSessionExpired();
        return;
      }
      setErrorMessage("Unable to refresh the private room photo preview.");
    } finally {
      setIsLoadingSignedUrl(false);
    }
  };

  const handleSignedImageError = () => {
    if (!refreshAttemptedRef.current && hasServerPhoto && backendConfigured) {
      refreshAttemptedRef.current = true;
      void refreshSignedUrl();
      return;
    }
    setSignedImageUrl(null);
    setErrorMessage(
      "The private photo preview expired or failed to load. Use Refresh Preview to request a new link.",
    );
  };

  const handleUpload = async () => {
    if (!selectedFile || !canMutate) {
      return;
    }
    setIsUploading(true);
    setUploadProgress(null);
    setErrorMessage(null);
    setStatusMessage(null);
    refreshAttemptedRef.current = false;

    const controller = new AbortController();
    uploadAbortRef.current = controller;

    try {
      const uploaded = await uploadRoomPhotoWithProgress({
        projectId,
        roomId,
        file: selectedFile,
        onProgress: (pct) => setUploadProgress(pct),
        signal: controller.signal,
      });

      setHasServerPhoto(true);
      onPhotoStateChanged(true);
      setImageDimensionsLabel(`${uploaded.width} × ${uploaded.height} px JPEG`);
      clearLocalSelection();

      // Immediately fetch a fresh short-lived signed URL for the normalized photo.
      try {
        const preview = await getRoomPhotoSignedUrl({ projectId, roomId });
        if (isSafePrivateImageUrl(preview.image_url)) {
          setSignedImageUrl(preview.image_url);
        }
      } catch {
        setSignedImageUrl(null);
      }

      setStatusMessage(
        "Room photograph uploaded securely. EXIF metadata was stripped and the image was normalized for design generation.",
      );
    } catch (error) {
      if (error instanceof DOMException && error.name === "AbortError") {
        setStatusMessage("Upload cancelled.");
        return;
      }
      if (error instanceof DesignerApiClientError) {
        if (error.details.status === 401) {
          setSignedImageUrl(null);
          onSessionExpired();
          return;
        }
        const meta = getDesignerErrorPresentation(
          error.details.code,
          error.details.message,
        );
        setErrorMessage(meta.message);
      } else {
        setErrorMessage("Upload failed. Please check your connection and try again.");
      }
    } finally {
      uploadAbortRef.current = null;
      setIsUploading(false);
      setUploadProgress(null);
    }
  };

  const handleConfirmRemove = async () => {
    if (!hasServerPhoto || !backendConfigured || readOnly) {
      return;
    }
    setIsRemoving(true);
    setErrorMessage(null);
    setStatusMessage(null);

    try {
      await deleteRoomPhoto({ projectId, roomId });
      setHasServerPhoto(false);
      setSignedImageUrl(null);
      setImageDimensionsLabel(null);
      setShowRemoveConfirm(false);
      onPhotoStateChanged(false);
      setStatusMessage("Room photograph removed from this room.");
    } catch (error) {
      setShowRemoveConfirm(false);
      if (error instanceof DesignerApiClientError) {
        if (error.details.status === 401) {
          setSignedImageUrl(null);
          onSessionExpired();
          return;
        }
        const meta = getDesignerErrorPresentation(
          error.details.code,
          error.details.message,
        );
        setErrorMessage(meta.message);
      } else {
        setErrorMessage("Could not remove the room photograph right now.");
      }
    } finally {
      setIsRemoving(false);
    }
  };

  const displaySrc = localPreviewUrl ?? signedImageUrl;

  return (
    <Card padding="md" elevation="sm" className="space-y-4 bg-surface">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div className="space-y-1">
          <h2 className="type-h3 text-foreground">Original Room Photo</h2>
          <p className="type-caption text-muted-foreground">
            JPEG, PNG, or WebP · Max 15 MiB · Private storage with EXIF removal
          </p>
        </div>
        <Badge
          variant={
            localPreviewUrl
              ? "accent"
              : hasServerPhoto
                ? "success"
                : "warning"
          }
        >
          {localPreviewUrl
            ? "Ready to Upload"
            : hasServerPhoto
              ? "Uploaded"
              : "Photo Required"}
        </Badge>
      </div>

      <div
        onDragOver={handleDragOver}
        onDragLeave={handleDragLeave}
        onDrop={handleDrop}
        className={cn(
          "relative overflow-hidden rounded-xl border transition-colors",
          isDragging
            ? "border-primary bg-secondary"
            : "border-border bg-secondary/45",
        )}
      >
        <div className="relative aspect-[4/3] w-full overflow-hidden">
          {displaySrc ? (
            // Native <img> renders ephemeral private signed URLs / local object URLs without shared /_next/image caching.
            // eslint-disable-next-line @next/next/no-img-element
            <img
              src={displaySrc}
              alt={
                localPreviewUrl
                  ? `Selected local preview for ${roomName}`
                  : `Uploaded photograph of ${roomName}`
              }
              referrerPolicy="no-referrer"
              decoding="async"
              onError={localPreviewUrl ? undefined : handleSignedImageError}
              className="h-full w-full object-cover"
            />
          ) : isLoadingSignedUrl ? (
            <div
              aria-busy="true"
              className="flex h-full w-full flex-col items-center justify-center gap-2 p-6 text-center"
            >
              <div className="h-8 w-8 animate-pulse rounded-full bg-border" />
              <p className="type-body-sm text-muted-foreground">
                Loading private room photograph...
              </p>
            </div>
          ) : (
            <div className="flex h-full w-full flex-col items-center justify-center gap-3 p-6 text-center">
              <div className="flex size-12 items-center justify-center rounded-full border border-dashed border-border-strong bg-surface text-muted-foreground">
                <svg
                  width="22"
                  height="22"
                  viewBox="0 0 24 24"
                  fill="none"
                  aria-hidden="true"
                >
                  <path
                    d="M4 16L8.5 11.5L12.5 15.5L16.5 10.5L20 15V19H4V16Z"
                    stroke="currentColor"
                    strokeWidth="1.5"
                    strokeLinejoin="round"
                  />
                  <rect
                    x="3"
                    y="4"
                    width="18"
                    height="16"
                    rx="2"
                    stroke="currentColor"
                    strokeWidth="1.5"
                  />
                  <circle cx="9" cy="8.5" r="1.5" fill="currentColor" />
                </svg>
              </div>
              <div className="max-w-xs space-y-1">
                <p className="type-body-sm font-medium text-foreground">
                  {hasServerPhoto
                    ? "Preview link unavailable"
                    : "No room photograph uploaded yet"}
                </p>
                <p className="type-caption text-muted-foreground">
                  {hasServerPhoto
                    ? "Refresh the private preview link to view your uploaded photo."
                    : readOnly
                      ? "This project is archived, so photos cannot be uploaded."
                      : "Drag and drop a clear, well-lit photograph here, or choose a file below."}
                </p>
              </div>
            </div>
          )}
        </div>
      </div>

      {imageDimensionsLabel ? (
        <p className="type-caption text-muted-foreground tabular-nums">
          Normalized image: {imageDimensionsLabel}
        </p>
      ) : null}

      {isUploading ? (
        <div role="status" aria-live="polite" className="space-y-1.5">
          <div className="flex items-center justify-between text-xs text-muted-foreground">
            <span>
              {uploadProgress !== null
                ? "Uploading room photograph..."
                : "Processing & uploading photograph..."}
            </span>
            {uploadProgress !== null ? (
              <span className="tabular-nums font-medium text-foreground">
                {uploadProgress}%
              </span>
            ) : null}
          </div>
          <div
            role="progressbar"
            aria-label="Room photograph upload progress"
            aria-valuemin={0}
            aria-valuemax={100}
            aria-valuenow={uploadProgress ?? undefined}
            className="h-2 w-full overflow-hidden rounded-full bg-secondary"
          >
            <div
              className={cn(
                "h-full rounded-full bg-primary transition-[width] duration-150",
                uploadProgress === null && "w-1/2 animate-pulse",
              )}
              style={
                uploadProgress !== null
                  ? { width: `${uploadProgress}%` }
                  : undefined
              }
            />
          </div>
        </div>
      ) : null}

      {selectedFile ? (
        <p className="type-caption font-medium text-primary [overflow-wrap:anywhere]">
          Selected: {selectedFile.name} (
          {(selectedFile.size / (1024 * 1024)).toFixed(2)} MiB)
        </p>
      ) : null}

      <input
        ref={fileInputRef}
        id="designer-room-photo-input"
        type="file"
        accept={ROOM_IMAGE_ACCEPT_ATTR}
        onChange={handleFileChange}
        disabled={!canMutate}
        aria-label="Choose a room photograph (JPEG, PNG, or WebP, max 15 MiB)"
        className="sr-only"
      />

      <div className="flex flex-wrap items-center gap-2.5">
        {!readOnly && backendConfigured ? (
          <Button
            variant="secondary"
            size="sm"
            disabled={!canMutate}
            onClick={() => fileInputRef.current?.click()}
          >
            {hasServerPhoto || selectedFile ? "Replace Photo" : "Choose Photo"}
          </Button>
        ) : null}

        {selectedFile ? (
          <>
            <Button
              variant="primary"
              size="sm"
              disabled={!canMutate}
              onClick={handleUpload}
            >
              {isUploading ? "Uploading..." : "Upload Photograph"}
            </Button>
            <Button
              variant="ghost"
              size="sm"
              disabled={isUploading}
              onClick={() => {
                clearLocalSelection();
                setErrorMessage(null);
              }}
            >
              Cancel
            </Button>
          </>
        ) : null}

        {hasServerPhoto && !selectedFile && backendConfigured ? (
          <Button
            variant="ghost"
            size="sm"
            disabled={isLoadingSignedUrl}
            onClick={() => {
              refreshAttemptedRef.current = false;
              void refreshSignedUrl();
            }}
          >
            Refresh Preview
          </Button>
        ) : null}

        {hasServerPhoto && !selectedFile && !readOnly && backendConfigured ? (
          <button
            ref={removeTriggerRef}
            type="button"
            disabled={!canMutate}
            onClick={() => setShowRemoveConfirm(true)}
            className={cn(
              buttonVariants({ variant: "outline", size: "sm" }),
              "text-error hover:bg-error-surface hover:text-error",
            )}
          >
            {isRemoving ? "Removing..." : "Remove Photo"}
          </button>
        ) : null}
      </div>

      <p className="type-caption text-muted-foreground">
        Room photos are normalized on our server, stripped of EXIF/location
        metadata, and never sent directly from your browser to external AI
        providers.
      </p>

      {errorMessage ? <FormError message={errorMessage} /> : null}
      {statusMessage ? (
        <FormStatus tone="success" message={statusMessage} />
      ) : null}

      {showRemoveConfirm ? (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-foreground/45 p-4"
          role="presentation"
        >
          <div
            role="alertdialog"
            aria-modal="true"
            aria-labelledby="remove-photo-title"
            aria-describedby="remove-photo-description"
            className="w-full max-w-md space-y-5 rounded-2xl border border-border bg-surface p-6 shadow-[var(--shadow-elevated)]"
          >
            <div className="space-y-2">
              <h3
                id="remove-photo-title"
                className="type-h4 text-foreground"
              >
                Remove room photograph?
              </h3>
              <p
                id="remove-photo-description"
                className="type-body-sm text-muted-foreground"
              >
                Removing this photograph clears it from {roomName}. You will need
                to upload a new photograph before starting future generations.
                Previously generated history remains unaffected.
              </p>
            </div>
            <div className="flex flex-wrap justify-end gap-2.5">
              <button
                ref={confirmCancelRef}
                type="button"
                disabled={isRemoving}
                onClick={() => {
                  setShowRemoveConfirm(false);
                  removeTriggerRef.current?.focus();
                }}
                className={buttonVariants({ variant: "outline", size: "sm" })}
              >
                Keep Photograph
              </button>
              <Button
                variant="primary"
                size="sm"
                disabled={isRemoving}
                onClick={() => void handleConfirmRemove()}
                className="border-error bg-error text-primary-foreground hover:bg-error/90"
              >
                {isRemoving ? "Removing..." : "Confirm Removal"}
              </Button>
            </div>
          </div>
        </div>
      ) : null}
    </Card>
  );
}
