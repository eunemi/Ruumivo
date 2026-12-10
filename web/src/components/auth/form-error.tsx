import { cn } from "@/lib/cn";

export interface FormErrorProps {
  readonly id?: string;
  readonly title?: string;
  readonly message?: string;
  readonly className?: string;
}

/**
 * Accessible form-level error banner announcing validation or auth failures.
 */
export function FormError({ id, title, message, className }: FormErrorProps) {
  if (!message) {
    return null;
  }

  return (
    <div
      id={id}
      role="alert"
      className={cn(
        "flex items-start gap-2.5 rounded-xl border border-error-border bg-error-surface px-4 py-3 text-error-foreground",
        className,
      )}
    >
      <svg
        width="18"
        height="18"
        viewBox="0 0 20 20"
        fill="none"
        aria-hidden="true"
        className="mt-0.5 shrink-0"
      >
        <circle cx="10" cy="10" r="8" stroke="currentColor" strokeWidth="1.5" />
        <path
          d="M10 6V10.5M10 13.5H10.01"
          stroke="currentColor"
          strokeWidth="1.75"
          strokeLinecap="round"
        />
      </svg>

      <div className="min-w-0 flex-1 space-y-0.5 [overflow-wrap:anywhere]">
        {title ? (
          <p className="type-body-sm font-semibold text-error-foreground">
            {title}
          </p>
        ) : null}
        <p className="type-body-sm text-error-foreground">{message}</p>
      </div>
    </div>
  );
}
