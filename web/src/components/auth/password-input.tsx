"use client";

import { useId, useState, type InputHTMLAttributes, type ReactNode } from "react";
import { FormField } from "@/components/auth/form-field";
import { cn } from "@/lib/cn";

export interface PasswordInputProps
  extends Omit<InputHTMLAttributes<HTMLInputElement>, "type"> {
  readonly label: string;
  readonly hint?: string;
  readonly error?: string;
  readonly labelAction?: ReactNode;
  readonly containerClassName?: string;
}

/**
 * Accessible password input with an explicit show/hide toggle.
 * Preserves pasting, password manager autofill, and exact raw password characters.
 */
export function PasswordInput({
  label,
  hint,
  error,
  labelAction,
  id,
  required,
  disabled,
  className,
  containerClassName,
  ...props
}: PasswordInputProps) {
  const [isVisible, setIsVisible] = useState(false);
  const generatedId = useId();
  const inputId = id ?? generatedId;
  const errorId = error ? `${inputId}-error` : undefined;
  const hintId = hint ? `${inputId}-hint` : undefined;
  const describedBy =
    [errorId, hintId].filter(Boolean).join(" ") || undefined;

  return (
    <FormField
      inputId={inputId}
      label={label}
      required={required}
      labelAction={labelAction}
      error={error}
      hint={hint}
      className={containerClassName}
    >
      <div className="relative">
        <input
          id={inputId}
          type={isVisible ? "text" : "password"}
          required={required}
          disabled={disabled}
          aria-invalid={error ? true : undefined}
          aria-describedby={describedBy}
          className={cn(
            "min-h-11 w-full rounded-lg border bg-surface py-2.5 pr-12 pl-3.5 font-sans text-sm text-foreground transition-colors duration-150",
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

        <button
          type="button"
          disabled={disabled}
          aria-label={isVisible ? `Hide ${label.toLowerCase()}` : `Show ${label.toLowerCase()}`}
          aria-pressed={isVisible}
          aria-controls={inputId}
          onClick={() => setIsVisible((prev) => !prev)}
          className={cn(
            "absolute top-1/2 right-1 inline-flex h-9 w-9 -translate-y-1/2 items-center justify-center rounded-md text-muted-foreground transition-colors duration-150",
            "hover:bg-secondary hover:text-foreground focus-visible:outline-2 focus-visible:outline-offset-0 focus-visible:outline-ring",
            "disabled:pointer-events-none disabled:opacity-50",
          )}
        >
          {isVisible ? (
            <svg
              width="18"
              height="18"
              viewBox="0 0 20 20"
              fill="none"
              aria-hidden="true"
            >
              <path
                d="M3 3L17 17"
                stroke="currentColor"
                strokeWidth="1.5"
                strokeLinecap="round"
              />
              <path
                d="M8.5 5.2C9 5.07 9.5 5 10 5C14.1 5 17.2 8.2 18.2 10C17.8 10.75 17.15 11.7 16.25 12.6M13.5 14.3C12.45 14.75 11.25 15 10 15C5.9 15 2.8 11.8 1.8 10C2.45 8.8 3.6 7.35 5.15 6.35"
                stroke="currentColor"
                strokeWidth="1.5"
                strokeLinecap="round"
              />
            </svg>
          ) : (
            <svg
              width="18"
              height="18"
              viewBox="0 0 20 20"
              fill="none"
              aria-hidden="true"
            >
              <path
                d="M1.8 10C2.8 8.15 5.9 5 10 5C14.1 5 17.2 8.15 18.2 10C17.2 11.85 14.1 15 10 15C5.9 15 2.8 11.85 1.8 10Z"
                stroke="currentColor"
                strokeWidth="1.5"
                strokeLinejoin="round"
              />
              <circle
                cx="10"
                cy="10"
                r="2.5"
                stroke="currentColor"
                strokeWidth="1.5"
              />
            </svg>
          )}
        </button>
      </div>
    </FormField>
  );
}
