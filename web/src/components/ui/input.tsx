import { useId, type InputHTMLAttributes } from "react";
import { cn } from "@/lib/cn";

export interface InputProps extends InputHTMLAttributes<HTMLInputElement> {
  readonly label: string;
  readonly hint?: string;
  readonly error?: string;
  readonly containerClassName?: string;
}

/**
 * Accessible form input with bound label, optional hint, error message, and focus/disabled states.
 */
export function Input({
  label,
  hint,
  error,
  id,
  required,
  disabled,
  className,
  containerClassName,
  ...props
}: InputProps) {
  const generatedId = useId();
  const inputId = id ?? generatedId;
  const hintId = hint ? `${inputId}-hint` : undefined;
  const errorId = error ? `${inputId}-error` : undefined;
  const describedBy =
    [errorId, hintId].filter(Boolean).join(" ") || undefined;

  return (
    <div className={cn("flex flex-col gap-1.5", containerClassName)}>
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

      <input
        id={inputId}
        required={required}
        disabled={disabled}
        aria-invalid={error ? true : undefined}
        aria-describedby={describedBy}
        className={cn(
          "min-h-11 w-full rounded-lg border bg-surface px-3.5 py-2.5 font-sans text-sm text-foreground transition-colors duration-150",
          "placeholder:text-muted-foreground",
          "focus-visible:outline-2 focus-visible:outline-offset-0 focus-visible:outline-ring focus-visible:border-primary",
          "disabled:cursor-not-allowed disabled:bg-secondary/70 disabled:text-muted-foreground disabled:opacity-75",
          error
            ? "border-error focus-visible:outline-error focus-visible:border-error"
            : "border-border-strong hover:border-foreground/60",
          className,
        )}
        {...props}
      />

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
