import type { HTMLAttributes } from "react";
import { cn } from "@/lib/cn";

export type CardElevation = "none" | "sm" | "md";
export type CardPadding = "none" | "sm" | "md" | "lg";

export interface CardProps extends HTMLAttributes<HTMLElement> {
  readonly bordered?: boolean;
  readonly elevation?: CardElevation;
  readonly padding?: CardPadding;
  readonly as?: "div" | "article" | "section";
}

const ELEVATION_CLASSES: Record<CardElevation, string> = {
  none: "",
  sm: "shadow-[var(--shadow-subtle)]",
  md: "shadow-[var(--shadow-elevated)]",
};

const PADDING_CLASSES: Record<CardPadding, string> = {
  none: "",
  sm: "p-4",
  md: "p-6",
  lg: "p-8",
};

/**
 * Reusable surface container with optional hairline border and subtle warm elevation.
 */
export function Card({
  bordered = true,
  elevation = "sm",
  padding = "md",
  as: Component = "div",
  className,
  children,
  ...props
}: CardProps) {
  return (
    <Component
      className={cn(
        "rounded-xl bg-surface text-foreground",
        bordered && "border border-border",
        ELEVATION_CLASSES[elevation],
        PADDING_CLASSES[padding],
        className,
      )}
      {...props}
    >
      {children}
    </Component>
  );
}

export function CardHeader({
  className,
  children,
  ...props
}: HTMLAttributes<HTMLDivElement>) {
  return (
    <div className={cn("space-y-1.5", className)} {...props}>
      {children}
    </div>
  );
}

export function CardTitle({
  className,
  children,
  ...props
}: HTMLAttributes<HTMLHeadingElement>) {
  return (
    <h3 className={cn("type-h4 text-foreground", className)} {...props}>
      {children}
    </h3>
  );
}

export function CardDescription({
  className,
  children,
  ...props
}: HTMLAttributes<HTMLParagraphElement>) {
  return (
    <p className={cn("type-body-sm text-muted-foreground", className)} {...props}>
      {children}
    </p>
  );
}

export function CardContent({
  className,
  children,
  ...props
}: HTMLAttributes<HTMLDivElement>) {
  return (
    <div className={cn("mt-4", className)} {...props}>
      {children}
    </div>
  );
}

export function CardFooter({
  className,
  children,
  ...props
}: HTMLAttributes<HTMLDivElement>) {
  return (
    <div
      className={cn(
        "mt-5 flex flex-wrap items-center gap-3 border-t border-border pt-4",
        className,
      )}
      {...props}
    >
      {children}
    </div>
  );
}
