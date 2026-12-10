import type { ReactNode } from "react";
import { cn } from "@/lib/cn";

export interface FormFieldProps {
  readonly inputId: string;
  readonly label: string;
  readonly required?: boolean;
  readonly labelAction?: ReactNode;
  readonly error?: string;
  readonly hint?: string;
  readonly className?: string;
  readonly children: ReactNode;
}

/**
 * Shared accessible form field layout binding label, optional header action, validation error, and hint text.
 */
export function FormField({
  inputId,
  label,
  required = false,
  labelAction,
  error,
  hint,
  className,
  children,
}: FormFieldProps) {
  const errorId = error ? `${inputId}-error` : undefined;
  const hintId = hint ? `${inputId}-hint` : undefined;

  return (
    <div className={cn("flex flex-col gap-1.5", className)}>
      <div className="flex flex-wrap items-center justify-between gap-2">
        <label
          htmlFor={inputId}
          className="type-body-sm font-medium text-foreground"
        >
          {label}
          {required ? (
            <span className="ml-1 text-error" aria-hidden="true">
              *
            </span>
          ) : null}
        </label>

        {labelAction ? <div className="shrink-0">{labelAction}</div> : null}
      </div>

      {children}

      {error ? (
        <p id={errorId} role="alert" className="type-caption font-medium text-error">
          {error}
        </p>
      ) : null}

      {hint ? (
        <p id={hintId} className="type-caption text-muted-foreground">
          {hint}
        </p>
      ) : null}
    </div>
  );
}
