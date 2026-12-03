import type { HTMLAttributes } from "react";
import { cn } from "@/lib/cn";

export type SectionSpacing = "sm" | "md" | "lg";
export type SectionBackground = "default" | "secondary" | "surface";

export interface SectionProps extends HTMLAttributes<HTMLElement> {
  readonly spacing?: SectionSpacing;
  readonly background?: SectionBackground;
  readonly bordered?: boolean;
  readonly as?: "section" | "div";
}

const SPACING_CLASSES: Record<SectionSpacing, string> = {
  sm: "py-8 sm:py-12",
  md: "py-12 sm:py-16 lg:py-24",
  lg: "py-16 sm:py-24 lg:py-32",
};

const BACKGROUND_CLASSES: Record<SectionBackground, string> = {
  default: "bg-background text-foreground",
  secondary: "bg-secondary text-secondary-foreground",
  surface: "bg-surface text-foreground",
};

/**
 * Page section wrapper providing consistent vertical rhythm and surface backgrounds.
 */
export function Section({
  spacing = "md",
  background = "default",
  bordered = false,
  as: Component = "section",
  className,
  children,
  ...props
}: SectionProps) {
  return (
    <Component
      className={cn(
        SPACING_CLASSES[spacing],
        BACKGROUND_CLASSES[background],
        bordered && "border-y border-border",
        className,
      )}
      {...props}
    >
      {children}
    </Component>
  );
}
