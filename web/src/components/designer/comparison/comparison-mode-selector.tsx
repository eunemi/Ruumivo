"use client";

import { COMPARISON_MODE_OPTIONS } from "@/lib/designer/comparison";
import { cn } from "@/lib/cn";
import type { ComparisonMode } from "@/types/comparison";

export interface ComparisonModeSelectorProps {
  readonly activeMode: ComparisonMode;
  readonly sourceAvailable: boolean;
  readonly overlaySupported: boolean;
  readonly onChangeMode: (mode: ComparisonMode) => void;
}

/**
 * Accessible segmented selector for Before & After Slider, Side-by-Side, Original, and Generated views.
 */
export function ComparisonModeSelector({
  activeMode,
  sourceAvailable,
  overlaySupported,
  onChangeMode,
}: ComparisonModeSelectorProps) {
  return (
    <div
      role="tablist"
      aria-label="Image comparison modes"
      className="flex flex-wrap gap-1.5 rounded-xl border border-border bg-secondary/45 p-1"
    >
      {COMPARISON_MODE_OPTIONS.map((option) => {
        const isDisabled =
          (!sourceAvailable && option.mode !== "generated") ||
          (option.mode === "slider" && !overlaySupported);
        const isActive = activeMode === option.mode;

        const disabledTitle = !sourceAvailable
          ? "Original source photograph revision is unavailable"
          : option.mode === "slider" && !overlaySupported
            ? "Image dimensions differ; use Side-by-Side view to avoid distortion"
            : undefined;

        return (
          <button
            key={option.mode}
            type="button"
            role="tab"
            aria-selected={isActive}
            disabled={isDisabled}
            title={disabledTitle}
            onClick={() => onChangeMode(option.mode)}
            className={cn(
              "min-h-9 rounded-lg px-3 py-1.5 font-sans text-xs font-medium transition-colors",
              "focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring",
              "disabled:cursor-not-allowed disabled:opacity-45",
              isActive
                ? "bg-primary text-primary-foreground shadow-[var(--shadow-subtle)]"
                : "text-foreground hover:bg-surface/80",
            )}
          >
            <span className="hidden sm:inline">{option.label}</span>
            <span className="sm:hidden">{option.shortLabel}</span>
          </button>
        );
      })}
    </div>
  );
}
