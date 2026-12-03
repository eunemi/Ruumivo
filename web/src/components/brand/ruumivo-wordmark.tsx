import type { HTMLAttributes } from "react";
import { cn } from "@/lib/cn";

export type WordmarkSize = "sm" | "md" | "lg";

export interface RuumivoWordmarkProps extends HTMLAttributes<HTMLElement> {
  readonly size?: WordmarkSize;
  readonly showTagline?: boolean;
  readonly as?: "span" | "p" | "div";
}

const SIZE_CLASSES: Record<WordmarkSize, string> = {
  sm: "text-xl tracking-[-0.02em]",
  md: "text-2xl sm:text-[1.75rem] tracking-[-0.025em]",
  lg: "text-3xl sm:text-4xl tracking-[-0.03em]",
};

/**
 * Temporary typography-based Ruumivo wordmark.
 * Note: Placeholder brand mark for foundation work; not the final approved brand logo.
 */
export function RuumivoWordmark({
  size = "md",
  showTagline = false,
  as: Component = "span",
  className,
  ...props
}: RuumivoWordmarkProps) {
  return (
    <Component
      className={cn("inline-flex flex-col gap-1", className)}
      {...props}
    >
      <span
        className={cn(
          "font-serif font-semibold leading-none text-foreground",
          SIZE_CLASSES[size],
        )}
      >
        Ruumivo
      </span>
      {showTagline ? (
        <span className="type-caption text-muted-foreground">
          Reimagine your space. Redefine your home.
        </span>
      ) : null}
    </Component>
  );
}
