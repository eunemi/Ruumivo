"use client";

import { useRouter } from "next/navigation";
import { useEffect, useRef, useState, type ChangeEvent } from "react";
import { SettingsStatusMessage } from "@/components/settings/settings-status-message";
import { Button, UserAvatar } from "@/components/ui";
import {
  ALLOWED_AVATAR_MIME_TYPES,
  AVATAR_MAX_BYTES,
} from "@/lib/validation/avatar-image";

export interface AvatarUploaderProps {
  readonly displayName: string;
  readonly initials: string;
  readonly initialAvatarUrl: string | null;
  readonly hasSavedAvatar: boolean;
}

type ServerAvatarOverride =
  | { readonly kind: "initial" }
  | { readonly kind: "saved"; readonly url: string | null }
  | { readonly kind: "removed" };

/**
 * Accessible private avatar preview, upload, replacement, and removal control.
 */
export function AvatarUploader({
  displayName,
  initials,
  initialAvatarUrl,
  hasSavedAvatar,
}: AvatarUploaderProps) {
  const router = useRouter();
  const fileInputRef = useRef<HTMLInputElement>(null);

  const [avatarOverride, setAvatarOverride] = useState<ServerAvatarOverride>({
    kind: "initial",
  });
  const [selectedFile, setSelectedFile] = useState<File | null>(null);
  const [previewUrl, setPreviewUrl] = useState<string | null>(null);
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [errorMessage, setErrorMessage] = useState<string | undefined>();
  const [statusMessage, setStatusMessage] = useState<string | undefined>();

  // Ensure any active object URL is released cleanly on change or unmount.
  useEffect(() => {
    const activePreviewUrl = previewUrl;
    return () => {
      if (activePreviewUrl) {
        URL.revokeObjectURL(activePreviewUrl);
      }
    };
  }, [previewUrl]);

  const clearSelection = () => {
    setSelectedFile(null);
    setPreviewUrl(null);
    if (fileInputRef.current) {
      fileInputRef.current.value = "";
    }
  };

  const handleFileChange = (event: ChangeEvent<HTMLInputElement>) => {
    setErrorMessage(undefined);
    setStatusMessage(undefined);

    const file = event.target.files?.[0];
    if (!file) {
      clearSelection();
      return;
    }

    const lowerName = file.name.toLowerCase();
    const isAllowedMime = (
      ALLOWED_AVATAR_MIME_TYPES as ReadonlyArray<string>
    ).includes(file.type);

    if (file.type === "image/svg+xml" || lowerName.endsWith(".svg")) {
      clearSelection();
      setErrorMessage(
        "SVG images are not allowed. Choose a JPEG, PNG, or WebP file.",
      );
      return;
    }

    if (file.type && !isAllowedMime) {
      clearSelection();
      setErrorMessage("Please select a JPEG, PNG, or WebP image file.");
      return;
    }

    if (file.size === 0) {
      clearSelection();
      setErrorMessage("The selected file is empty.");
      return;
    }

    if (file.size > AVATAR_MAX_BYTES) {
      clearSelection();
      setErrorMessage("Avatar images must be 5 MB or smaller.");
      return;
    }

    setSelectedFile(file);
    setPreviewUrl(URL.createObjectURL(file));
  };

  const handleUpload = async () => {
    if (!selectedFile || isSubmitting) {
      return;
    }

    setIsSubmitting(true);
    setErrorMessage(undefined);
    setStatusMessage(undefined);

    try {
      const formData = new FormData();
      formData.append("avatar", selectedFile);

      const response = await fetch("/api/settings/avatar", {
        method: "POST",
        body: formData,
      });

      const payload = (await response.json().catch(() => null)) as {
        readonly ok?: boolean;
        readonly error?: string;
        readonly message?: string;
        readonly avatarUrl?: string | null;
      } | null;

      if (!response.ok || !payload?.ok) {
        setErrorMessage(
          payload?.error ??
            "Unable to upload your profile photo right now. Please try again.",
        );
        return;
      }

      setAvatarOverride({ kind: "saved", url: payload.avatarUrl ?? null });
      clearSelection();
      setStatusMessage(
        payload.message ?? "Your profile photo has been updated.",
      );
      router.refresh();
    } catch {
      setErrorMessage(
        "Network error while uploading your profile photo. Please try again.",
      );
    } finally {
      setIsSubmitting(false);
    }
  };

  const handleRemove = async () => {
    const currentlyHasAvatar =
      avatarOverride.kind === "saved"
        ? true
        : avatarOverride.kind === "removed"
          ? false
          : hasSavedAvatar;

    if (!currentlyHasAvatar || isSubmitting) {
      return;
    }

    setIsSubmitting(true);
    setErrorMessage(undefined);
    setStatusMessage(undefined);

    try {
      const response = await fetch("/api/settings/avatar", {
        method: "DELETE",
      });

      const payload = (await response.json().catch(() => null)) as {
        readonly ok?: boolean;
        readonly error?: string;
        readonly message?: string;
      } | null;

      if (!response.ok || !payload?.ok) {
        setErrorMessage(
          payload?.error ??
            "Unable to remove your profile photo right now. Please try again.",
        );
        return;
      }

      setAvatarOverride({ kind: "removed" });
      clearSelection();
      setStatusMessage(
        payload.message ?? "Your profile photo has been removed.",
      );
      router.refresh();
    } catch {
      setErrorMessage(
        "Network error while removing your profile photo. Please try again.",
      );
    } finally {
      setIsSubmitting(false);
    }
  };

  const effectiveSavedUrl =
    avatarOverride.kind === "saved"
      ? avatarOverride.url
      : avatarOverride.kind === "removed"
        ? null
        : initialAvatarUrl;

  const savedExists =
    avatarOverride.kind === "saved"
      ? true
      : avatarOverride.kind === "removed"
        ? false
        : hasSavedAvatar;

  const displayAvatarUrl = previewUrl ?? effectiveSavedUrl;

  return (
    <div className="space-y-4 rounded-xl border border-border bg-secondary/40 p-4 sm:p-5">
      <div className="flex flex-col gap-4 sm:flex-row sm:items-center sm:justify-between">
        <div className="flex items-center gap-4">
          <UserAvatar
            size="lg"
            name={displayName}
            initials={initials}
            avatarUrl={displayAvatarUrl}
          />
          <div className="space-y-1">
            <p className="type-body-sm font-semibold text-foreground">
              Profile Photo
            </p>
            <p className="type-caption text-muted-foreground">
              JPEG, PNG, or WebP up to 5 MB. Stored privately and shown across
              your workspace.
            </p>
            {selectedFile ? (
              <p className="type-caption font-medium text-primary">
                Preview ready: {selectedFile.name}
              </p>
            ) : null}
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2.5">
          <input
            ref={fileInputRef}
            id="avatar-file-input"
            type="file"
            accept="image/jpeg,image/png,image/webp"
            onChange={handleFileChange}
            disabled={isSubmitting}
            aria-label="Choose a profile photo (JPEG, PNG, or WebP, max 5 MB)"
            className="sr-only"
          />

          <Button
            variant="secondary"
            size="sm"
            disabled={isSubmitting}
            onClick={() => fileInputRef.current?.click()}
          >
            {savedExists || selectedFile ? "Change Photo" : "Upload Photo"}
          </Button>

          {selectedFile ? (
            <>
              <Button
                variant="primary"
                size="sm"
                disabled={isSubmitting}
                onClick={handleUpload}
              >
                {isSubmitting ? "Uploading..." : "Save Photo"}
              </Button>
              <Button
                variant="ghost"
                size="sm"
                disabled={isSubmitting}
                onClick={() => {
                  clearSelection();
                  setErrorMessage(undefined);
                }}
              >
                Cancel
              </Button>
            </>
          ) : savedExists ? (
            <Button
              variant="outline"
              size="sm"
              disabled={isSubmitting}
              onClick={handleRemove}
            >
              {isSubmitting ? "Removing..." : "Remove Photo"}
            </Button>
          ) : null}
        </div>
      </div>

      {errorMessage ? (
        <SettingsStatusMessage variant="error" message={errorMessage} />
      ) : null}

      {statusMessage ? (
        <SettingsStatusMessage variant="success" message={statusMessage} />
      ) : null}
    </div>
  );
}
