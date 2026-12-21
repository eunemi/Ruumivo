"use client";

import type { AppearanceSwatchOption } from "@/types/appearance";

export interface MaterialSwatchGridProps {
  readonly label: string;
  readonly options: ReadonlyArray<AppearanceSwatchOption>;
  readonly compatibleIds?: ReadonlyArray<string> | null;
  readonly selectedId: string | null;
  readonly onSelect: (id: string) => void;
}

/**
 * Accessible grid for illustrative material, texture, and finish swatches (PART 14.5).
 * Incompatible options are disabled with explicit non-color labels.
 * Selecting a swatch NEVER initiates paid AI editing or modifies room images.
 */
export function MaterialSwatchGrid({
  label,
  options,
  compatibleIds = null,
  selectedId,
  onSelect,
}: MaterialSwatchGridProps) {
  return (
    <div className="space-y-2">
      <div className="flex items-center justify-between">
        <span className="text-xs font-medium text-foreground">{label}</span>
        <span className="text-[11px] text-muted-foreground">Illustrative swatches</span>
      </div>
      <div className="grid grid-cols-2 gap-2" role="group" aria-label={label}>
        {options.map((opt) => {
          const isCompatible = compatibleIds === null || compatibleIds.includes(opt.id);
          const isSelected = selectedId === opt.id;
          return (
            <button
              key={opt.id}
              type="button"
              disabled={!isCompatible}
              aria-pressed={isSelected}
              onClick={() => onSelect(opt.id)}
              className={`flex items-center gap-2 rounded-lg border px-2.5 py-2 text-left text-xs focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring ${
                !isCompatible
                  ? "cursor-not-allowed border-dashed border-border bg-secondary/20 text-muted-foreground opacity-65"
                  : isSelected
                    ? "border-primary bg-primary/10 font-semibold text-foreground"
                    : "border-border bg-background text-foreground hover:bg-secondary/40"
              }`}
            >
              {opt.swatchHex ? (
                <span
                  aria-hidden="true"
                  className="h-4 w-4 shrink-0 rounded-sm border border-border-strong"
                  style={{ backgroundColor: opt.swatchHex }}
                />
              ) : null}
              <span className="min-w-0 flex-1 truncate">
                {isSelected ? "✓ " : ""}
                {opt.label}
                {!isCompatible ? " (N/A)" : ""}
              </span>
            </button>
          );
        })}
      </div>
    </div>
  );
}
