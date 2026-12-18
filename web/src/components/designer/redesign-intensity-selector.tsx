"use client";

import { REDESIGN_INTENSITY_OPTIONS } from "@/lib/designer/constants";
import { cn } from "@/lib/cn";
import type { RedesignIntensity } from "@/types/designer";

export interface RedesignIntensitySelectorProps {
  readonly value: RedesignIntensity;
  readonly disabled: boolean;
  readonly onChange: (value: RedesignIntensity) => void;
}

/**
 * Redesign intensity selector mapping strictly to backend RedesignIntensity enums.
 * Mandatory architectural preservation remains platform-enforced across all options.
 */
export function RedesignIntensitySelector({
  value,
  disabled,
  onChange,
}: RedesignIntensitySelectorProps) {
  return (
    <div className="space-y-3">
      <div className="space-y-1">
        <h3 className="type-h4 text-foreground">Redesign Intensity</h3>
        <p className="type-caption text-muted-foreground">
          Choose how extensively movable furniture, textiles, and finishes may
          change. Walls, windows, doors, and ceiling structure stay preserved.
        </p>
      </div>

      <div
        role="radiogroup"
        aria-label="Redesign intensity"
        className="grid gap-2.5 sm:grid-cols-3"
      >
        {REDESIGN_INTENSITY_OPTIONS.map((option) => {
          const isSelected = option.value === value;
          return (
            <button
              key={option.value}
              type="button"
              role="radio"
              aria-checked={isSelected}
              disabled={disabled}
              onClick={() => onChange(option.value)}
              className={cn(
                "flex flex-col gap-1.5 rounded-xl border p-3.5 text-left transition-colors",
                "focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring",
                "disabled:cursor-not-allowed disabled:opacity-60",
                isSelected
                  ? "border-primary bg-secondary/80 ring-2 ring-primary/35"
                  : "border-border bg-surface hover:border-border-strong hover:bg-secondary/35",
              )}
            >
              <div className="flex items-center justify-between gap-2">
                <span className="font-sans text-sm font-semibold text-foreground">
                  {option.label}
                </span>
                {isSelected ? (
                  <span
                    aria-hidden="true"
                    className="font-sans text-xs font-semibold text-primary"
                  >
                    ✓
                  </span>
                ) : null}
              </div>
              <span className="type-caption text-muted-foreground">
                {option.description}
              </span>
            </button>
          );
        })}
      </div>
    </div>
  );
}
