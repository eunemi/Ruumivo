import type { HTMLAttributes } from "react";
import { cn } from "@/lib/cn";

export type ContainerSize = "narrow" | "default" | "wide";
export type ContainerElement = "div" | "section" | "main" | "header" | "footer";

export interface ContainerProps extends HTMLAttributes<HTMLElement> {
  readonly size?: ContainerSize;
  readonly as?: ContainerElement;
}

const SIZE_CLASSES: Record<ContainerSize, string> = {
  narrow: "max-w-[var(--container-narrow)]",
  default: "max-w-[var(--container-max)]",
  wide: "max-w-[var(--container-wide)]",
};

/**
 * Centers page content with responsive horizontal padding and bounded maximum width.
 */
export function Container({
  size = "default",
  as: Component = "div",
  className,
  children,
  ...props
}: ContainerProps) {
  return (
    <Component
      className={cn(
        "mx-auto w-full px-4 sm:px-6 lg:px-8",
        SIZE_CLASSES[size],
        className,
      )}
      {...props}
    >
      {children}
    </Component>
  );
}
