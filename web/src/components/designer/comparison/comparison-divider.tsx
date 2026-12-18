"use client";

import { cn } from "@/lib/cn";

export interface ComparisonDividerProps {
  readonly isDragging: boolean;
}

/**
 * Lightweight hairline divider line and tactile grip handle driven purely by CSS `--comparison-pos`.
 */
export function ComparisonDivider({ isDragging }: ComparisonDividerProps) {
  return (
    <>
      <div
        aria-hidden="true"
        className="pointer-events-none absolute inset-y-0 z-10 w-0.5 -translate-x-1/2 bg-surface shadow-[var(--shadow-subtle)]"
        style={{ left: "var(--comparison-pos, 50%)" }}
      />
      <div
        aria-hidden="true"
        className={cn(
          "pointer-events-none absolute top-1/2 z-20 flex h-11 w-11 -translate-x-1/2 -translate-y-1/2 items-center justify-center rounded-full border border-border-strong bg-surface text-foreground shadow-[var(--shadow-elevated)] transition-transform duration-150",
          isDragging && "scale-105 ring-2 ring-primary/40",
        )}
        style={{ left: "var(--comparison-pos, 50%)" }}
      >
        <svg
          width="20"
          height="20"
          viewBox="0 0 20 20"
          fill="none"
          aria-hidden="true"
        >
          <path
            d="M7.5 6L4 10L7.5 14M12.5 6L16 10L12.5 14"
            stroke="currentColor"
            strokeWidth="1.75"
            strokeLinecap="round"
            strokeLinejoin="round"
          />
        </svg>
      </div>
    </>
  );
}
