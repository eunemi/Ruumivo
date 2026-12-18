"use client";

import { useState } from "react";
import { FormError } from "@/components/auth/form-error";
import { FormStatus } from "@/components/auth/form-status";
import { Button } from "@/components/ui";
import {
  DesignerApiClientError,
  patchRoomType,
} from "@/lib/designer/api-client";
import { ROOM_TYPE_OPTIONS } from "@/lib/designer/constants";
import type { RoomType } from "@/types/designer";

export interface RoomTypeSelectorProps {
  readonly projectId: string;
  readonly roomId: string;
  readonly savedRoomType: RoomType;
  readonly disabled: boolean;
  readonly backendConfigured: boolean;
  readonly onRoomTypeSaved: (nextType: RoomType) => void;
  readonly onSessionExpired: () => void;
}

/**
 * Room type selector initialized from persisted room data.
 * Generation POST requests reject room_type overrides (extra="forbid"), so changes save
 * explicitly via PATCH /api/designer/.../rooms/{roomId}.
 */
export function RoomTypeSelector({
  projectId,
  roomId,
  savedRoomType,
  disabled,
  backendConfigured,
  onRoomTypeSaved,
  onSessionExpired,
}: RoomTypeSelectorProps) {
  const [draftType, setDraftType] = useState<RoomType>(savedRoomType);
  const [isSaving, setIsSaving] = useState(false);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const [statusMessage, setStatusMessage] = useState<string | null>(null);

  const isDirty = draftType !== savedRoomType;

  const handleSave = async () => {
    if (!isDirty || disabled || !backendConfigured || isSaving) {
      return;
    }
    setIsSaving(true);
    setErrorMessage(null);
    setStatusMessage(null);

    try {
      const updated = await patchRoomType({
        projectId,
        roomId,
        roomType: draftType,
      });
      onRoomTypeSaved(updated.room_type);
      setDraftType(updated.room_type);
      setStatusMessage("Room type updated.");
    } catch (error) {
      if (
        error instanceof DesignerApiClientError &&
        error.details.status === 401
      ) {
        onSessionExpired();
        return;
      }
      setErrorMessage(
        error instanceof DesignerApiClientError
          ? error.details.message
          : "Could not save room type right now.",
      );
    } finally {
      setIsSaving(false);
    }
  };

  return (
    <div className="space-y-2.5">
      <div className="flex flex-col gap-2 sm:flex-row sm:items-end">
        <div className="flex flex-1 flex-col gap-1.5">
          <label
            htmlFor="designer-room-type"
            className="type-body-sm font-medium text-foreground"
          >
            Room Type
          </label>
          <select
            id="designer-room-type"
            value={draftType}
            disabled={disabled || !backendConfigured || isSaving}
            onChange={(event) => {
              setDraftType(event.target.value as RoomType);
              setErrorMessage(null);
              setStatusMessage(null);
            }}
            className="min-h-11 w-full rounded-lg border border-border-strong bg-surface px-3.5 py-2.5 font-sans text-sm text-foreground focus-visible:border-primary focus-visible:outline-2 focus-visible:outline-offset-0 focus-visible:outline-ring disabled:cursor-not-allowed disabled:bg-secondary/70 disabled:text-muted-foreground"
          >
            {ROOM_TYPE_OPTIONS.map((option) => (
              <option key={option.value} value={option.value}>
                {option.label}
              </option>
            ))}
          </select>
        </div>

        {isDirty ? (
          <Button
            variant="secondary"
            size="md"
            disabled={disabled || !backendConfigured || isSaving}
            onClick={() => void handleSave()}
          >
            {isSaving ? "Saving..." : "Save Room Type"}
          </Button>
        ) : null}
      </div>

      <p className="type-caption text-muted-foreground">
        Your saved room type guides the design and is never overwritten
        automatically by AI analysis.
      </p>

      {isDirty ? (
        <p className="type-caption font-medium text-warning-foreground">
          Save your room type change before generating so the backend applies it.
        </p>
      ) : null}

      {errorMessage ? <FormError message={errorMessage} /> : null}
      {statusMessage ? (
        <FormStatus tone="success" message={statusMessage} />
      ) : null}
    </div>
  );
}
