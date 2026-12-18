"use client";

import { Badge } from "@/components/ui";
import {
  MAX_VARIATIONS_PER_GROUP,
  VARIATION_COUNT_OPTIONS,
  VARIATION_MODE_OPTIONS,
} from "@/lib/designer/constants";
import { cn } from "@/lib/cn";
import type { DesignerStyleOption, VariationMode } from "@/types/designer";

export interface VariationConfigurationProps {
  readonly mode: VariationMode;
  readonly count: number;
  readonly activeStyles: ReadonlyArray<DesignerStyleOption>;
  readonly selectedStyleIds: ReadonlyArray<string>;
  readonly disabled: boolean;
  readonly fieldError?: string;
  readonly onChangeMode: (nextMode: VariationMode) => void;
  readonly onChangeCount: (nextCount: number) => void;
  readonly onToggleMultiStyle: (styleId: string) => void;
}

/**
 * Accessible controls for selecting single vs same-style vs different-style AI variations,
 * bounded count (1-4 server-enforced ceiling), and distinct approved style chips.
 * Never fabricates prices, credits, quota balances, or completion times.
 */
export function VariationConfiguration({
  mode,
  count,
  activeStyles,
  selectedStyleIds,
  disabled,
  fieldError,
  onChangeMode,
  onChangeCount,
  onToggleMultiStyle,
}: VariationConfigurationProps) {
  const allowedCounts =
    mode === "different_styles"
      ? VARIATION_COUNT_OPTIONS.filter((n) => n >= 2 && n <= MAX_VARIATIONS_PER_GROUP)
      : VARIATION_COUNT_OPTIONS.filter((n) => n >= 1 && n <= MAX_VARIATIONS_PER_GROUP);

  const selectedSet = new Set(selectedStyleIds);

  return (
    <fieldset disabled={disabled} className="space-y-4">
      <div className="space-y-1">
        <legend className="type-h4 text-foreground">
          Design Variations
        </legend>
        <p className="type-caption text-muted-foreground">
          Generate one concept or explore up to {MAX_VARIATIONS_PER_GROUP} variations from the same source photograph. Server limits, provider capabilities, and spending authorizations govern actual execution.
        </p>
      </div>

      <div
        role="radiogroup"
        aria-label="Variation generation mode"
        className="grid gap-2.5 sm:grid-cols-3"
      >
        {VARIATION_MODE_OPTIONS.map((option) => {
          const isSelected = mode === option.value;
          return (
            <label
              key={option.value}
              className={cn(
                "flex cursor-pointer flex-col gap-1 rounded-xl border p-3 transition-colors",
                "focus-within:outline-2 focus-within:outline-offset-2 focus-within:outline-ring",
                isSelected
                  ? "border-primary bg-secondary/60"
                  : "border-border bg-background hover:bg-secondary/35",
                disabled && "cursor-not-allowed opacity-60",
              )}
            >
              <span className="flex items-center gap-2 font-sans text-xs font-semibold text-foreground">
                <input
                  type="radio"
                  name="variation-mode"
                  value={option.value}
                  checked={isSelected}
                  onChange={() => onChangeMode(option.value)}
                  className="accent-primary"
                />
                {option.label}
              </span>
              <span className="type-caption text-muted-foreground">
                {option.description}
              </span>
            </label>
          );
        })}
      </div>

      {mode !== "single" ? (
        <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-border bg-secondary/30 px-3.5 py-2.5">
          <span className="font-sans text-xs font-medium text-foreground">
            Number of designs
          </span>
          <div className="flex flex-wrap gap-2" role="group" aria-label="Number of design variations">
            {allowedCounts.map((n) => {
              const active = count === n;
              return (
                <button
                  key={n}
                  type="button"
                  disabled={disabled}
                  aria-pressed={active}
                  onClick={() => onChangeCount(n)}
                  className={cn(
                    "min-h-9 min-w-10 rounded-lg border px-3 py-1 font-sans text-xs font-semibold tabular-nums transition-colors",
                    "focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring",
                    "disabled:cursor-not-allowed disabled:opacity-50",
                    active
                      ? "border-primary bg-primary text-primary-foreground"
                      : "border-border bg-surface text-foreground hover:bg-secondary/60",
                  )}
                >
                  {n}
                </button>
              );
            })}
          </div>
        </div>
      ) : null}

      {mode === "different_styles" ? (
        <div className="space-y-2.5 rounded-xl border border-border bg-background p-3.5">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <span className="font-sans text-xs font-semibold text-foreground">
              Choose {count} distinct active interior styles
            </span>
            <Badge
              variant={selectedStyleIds.length === count ? "success" : "neutral"}
            >
              {selectedStyleIds.length} / {count} selected
            </Badge>
          </div>
          <div className="flex flex-wrap gap-2">
            {activeStyles.map((style) => {
              const checked = selectedSet.has(style.id);
              const atLimit = !checked && selectedStyleIds.length >= count;
              return (
                <button
                  key={style.id}
                  type="button"
                  disabled={disabled || atLimit}
                  aria-pressed={checked}
                  onClick={() => onToggleMultiStyle(style.id)}
                  className={cn(
                    "min-h-9 rounded-full border px-3 py-1 font-sans text-xs font-medium transition-colors",
                    "focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring",
                    "disabled:cursor-not-allowed disabled:opacity-45",
                    checked
                      ? "border-primary bg-primary text-primary-foreground"
                      : "border-border bg-surface text-foreground hover:bg-secondary/50",
                  )}
                >
                  {checked ? "✓ " : ""}
                  {style.name}
                </button>
              );
            })}
          </div>
          <p className="type-caption text-muted-foreground">
            One shared room analysis is reused across all selected styles when compatible. Each variation is validated independently against the original photograph.
          </p>
        </div>
      ) : null}

      {fieldError ? (
        <p role="alert" className="text-xs font-medium text-error">
          {fieldError}
        </p>
      ) : null}
    </fieldset>
  );
}
