"use client";

import { ROOM_DESIGN_NOTES_MAX_LENGTH } from "@/lib/designer/constants";
import { cn } from "@/lib/cn";

export interface DesignNotesFieldProps {
  readonly value: string;
  readonly disabled: boolean;
  readonly error?: string;
  readonly onChange: (value: string) => void;
}

/**
 * Accessible optional design instructions field with visible character limit and safe validation.
 */
export function DesignNotesField({
  value,
  disabled,
  error,
  onChange,
}: DesignNotesFieldProps) {
  const remaining = ROOM_DESIGN_NOTES_MAX_LENGTH - value.length;
  const nearLimit = remaining <= 150;

  return (
    <div className="space-y-1.5">
      <div className="flex items-baseline justify-between gap-2">
        <label
          htmlFor="designer-notes-textarea"
          className="type-h4 text-foreground"
        >
          Custom Design Instructions (Optional)
        </label>
        <span
          className={cn(
            "type-caption tabular-nums",
            nearLimit ? "font-medium text-warning-foreground" : "text-muted-foreground",
          )}
        >
          {value.length} / {ROOM_DESIGN_NOTES_MAX_LENGTH}
        </span>
      </div>

      <textarea
        id="designer-notes-textarea"
        rows={4}
        maxLength={ROOM_DESIGN_NOTES_MAX_LENGTH}
        value={value}
        disabled={disabled}
        aria-invalid={error ? true : undefined}
        aria-describedby={
          error ? "designer-notes-error designer-notes-hint" : "designer-notes-hint"
        }
        placeholder="Describe your ideal space, preferred materials, furniture choices, or decorative details."
        onChange={(event) => onChange(event.target.value)}
        className={cn(
          "w-full resize-y rounded-lg border bg-surface px-3.5 py-2.5 font-sans text-sm text-foreground transition-colors",
          "placeholder:text-muted-foreground",
          "focus-visible:border-primary focus-visible:outline-2 focus-visible:outline-offset-0 focus-visible:outline-ring",
          "disabled:cursor-not-allowed disabled:bg-secondary/70 disabled:text-muted-foreground",
          error
            ? "border-error focus-visible:border-error focus-visible:outline-error"
            : "border-border-strong hover:border-foreground/60",
        )}
      />

      {error ? (
        <p
          id="designer-notes-error"
          role="alert"
          className="type-caption font-medium text-error"
        >
          {error}
        </p>
      ) : null}

      <p id="designer-notes-hint" className="type-caption text-muted-foreground">
        Avoid including URLs, personal contact details, or requests to remove
        structural features. Notes guide design preferences and are not executed
        as raw system prompts.
      </p>
    </div>
  );
}
