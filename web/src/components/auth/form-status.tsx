import { cn } from "@/lib/cn";

export type FormStatusTone = "pending" | "info" | "warning" | "success";

export interface FormStatusProps {
  readonly id?: string;
  readonly tone?: FormStatusTone;
  readonly title?: string;
  readonly message: string;
  readonly className?: string;
}

const TONE_CLASSES: Record<FormStatusTone, string> = {
  pending: "border-border bg-secondary/75 text-foreground",
  info: "border-border bg-secondary/75 text-foreground",
  warning: "border-warning-border bg-warning-surface text-warning-foreground",
  success: "border-success-border bg-success-surface text-success-foreground",
};

/**
 * Reusable live-region status banner for auth integration state, recovery session status, and non-destructive feedback.
 */
export function FormStatus({
  id,
  tone = "info",
  title,
  message,
  className,
}: FormStatusProps) {
  return (
    <div
      id={id}
      role="status"
      aria-live="polite"
      className={cn(
        "flex items-start gap-2.5 rounded-xl border px-4 py-3",
        TONE_CLASSES[tone],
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
        {tone === "success" ? (
          <path
            d="M4.5 10.5L8 14L15.5 6.5"
            stroke="currentColor"
            strokeWidth="1.75"
            strokeLinecap="round"
            strokeLinejoin="round"
          />
        ) : (
          <>
            <circle
              cx="10"
              cy="10"
              r="8"
              stroke="currentColor"
              strokeWidth="1.5"
            />
            <path
              d="M10 9V14M10 6.5H10.01"
              stroke="currentColor"
              strokeWidth="1.75"
              strokeLinecap="round"
            />
          </>
        )}
      </svg>

      <div className="min-w-0 flex-1 space-y-0.5 [overflow-wrap:anywhere]">
        {title ? (
          <p className="type-body-sm font-semibold">{title}</p>
        ) : null}
        <p className="type-body-sm">{message}</p>
      </div>
    </div>
  );
}
