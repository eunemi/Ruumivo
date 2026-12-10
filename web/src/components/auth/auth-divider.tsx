import { cn } from "@/lib/cn";

export interface AuthDividerProps {
  readonly label?: string;
  readonly className?: string;
}

/**
 * Subtle editorial divider separating primary email authentication from secondary options.
 */
export function AuthDivider({ label = "or", className }: AuthDividerProps) {
  return (
    <div
      role="separator"
      aria-label={label}
      className={cn("relative flex items-center py-1", className)}
    >
      <div className="h-px w-full bg-border" />
      <span className="shrink-0 bg-background px-3 type-caption font-medium tracking-[0.06em] text-muted-foreground uppercase">
        {label}
      </span>
      <div className="h-px w-full bg-border" />
    </div>
  );
}
