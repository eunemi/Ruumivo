import type { HTMLAttributes } from "react";
import { cn } from "@/lib/cn";

export type BadgeVariant =
  | "neutral"
  | "primary"
  | "accent"
  | "success"
  | "warning"
  | "error";

export interface BadgeProps extends HTMLAttributes<HTMLSpanElement> {
  readonly variant?: BadgeVariant;
}

const VARIANT_CLASSES: Record<BadgeVariant, string> = {
  neutral: "bg-secondary text-secondary-foreground border-border",
  primary: "bg-primary text-primary-foreground border-primary",
  accent: "bg-accent text-accent-foreground border-accent",
  success: "bg-success-surface text-success-foreground border-success-border",
  warning: "bg-warning-surface text-warning-foreground border-warning-border",
  error: "bg-error-surface text-error-foreground border-error-border",
};

/**
 * Minimal semantic status and category label with accessible contrast pairings.
 */
export function Badge({
  variant = "neutral",
  className,
  children,
  ...props
}: BadgeProps) {
  return (
    <span
      className={cn(
        "inline-flex items-center rounded-full border px-2.5 py-0.5 font-sans text-xs font-medium tracking-[0.02em]",
        VARIANT_CLASSES[variant],
        className,
      )}
      {...props}
    >
      {children}
    </span>
  );
}
