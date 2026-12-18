"use client";

import { useState } from "react";
import { FormError } from "@/components/auth/form-error";
import { Button, Input } from "@/components/ui";
import { CURATED_COLOR_PALETTES } from "@/lib/designer/constants";
import { validateHexColor } from "@/lib/designer/validation";
import { cn } from "@/lib/cn";
import type { ColorPalettePreference } from "@/types/designer";

export interface ColorPaletteSelectorProps {
  readonly value: ColorPalettePreference | null;
  readonly selectedPresetId: string | null;
  readonly disabled: boolean;
  readonly error?: string;
  readonly onChange: (
    nextPalette: ColorPalettePreference | null,
    presetId: string | null,
  ) => void;
}

/**
 * Accessible color palette picker with curated #RRGGBB presets, optional custom primary HEX,
 * non-color selection states, and clear paint-matching disclaimer.
 */
export function ColorPaletteSelector({
  value,
  selectedPresetId,
  disabled,
  error,
  onChange,
}: ColorPaletteSelectorProps) {
  const [customHexInput, setCustomHexInput] = useState("");
  const [customHexError, setCustomHexError] = useState<string | undefined>();

  const handleApplyCustomHex = () => {
    const check = validateHexColor(customHexInput);
    if (check.error || !check.normalized) {
      setCustomHexError(
        check.error ?? "Enter a 6-digit HEX color like #C58B70.",
      );
      return;
    }
    setCustomHexError(undefined);
    onChange(
      {
        ...(value ?? {}),
        primary_color: check.normalized,
      },
      null,
    );
  };

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div className="space-y-1">
          <h3 className="type-h4 text-foreground">Color Palette (Optional)</h3>
          <p className="type-caption text-muted-foreground">
            Leave empty to follow your selected style&apos;s default palette.
          </p>
        </div>

        {value ? (
          <Button
            variant="ghost"
            size="sm"
            disabled={disabled}
            onClick={() => {
              setCustomHexInput("");
              setCustomHexError(undefined);
              onChange(null, null);
            }}
          >
            Clear Palette
          </Button>
        ) : null}
      </div>

      <div
        role="radiogroup"
        aria-label="Color palette presets"
        className="grid gap-2.5 sm:grid-cols-2"
      >
        {CURATED_COLOR_PALETTES.map((preset) => {
          const isSelected = selectedPresetId === preset.id;
          return (
            <button
              key={preset.id}
              type="button"
              role="radio"
              aria-checked={isSelected}
              disabled={disabled}
              onClick={() => {
                setCustomHexError(undefined);
                onChange(preset.preference, preset.id);
              }}
              className={cn(
                "flex flex-col gap-2 rounded-xl border p-3 text-left transition-colors",
                "focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring",
                "disabled:cursor-not-allowed disabled:opacity-60",
                isSelected
                  ? "border-primary bg-secondary/80 ring-2 ring-primary/35"
                  : "border-border bg-surface hover:border-border-strong hover:bg-secondary/35",
              )}
            >
              <div className="flex items-center justify-between gap-2">
                <span className="font-sans text-sm font-semibold text-foreground">
                  {preset.name}
                </span>
                {isSelected ? (
                  <span className="font-sans text-[11px] font-semibold text-primary">
                    ✓ Selected
                  </span>
                ) : null}
              </div>

              <div className="flex items-center gap-1.5">
                {preset.swatches.map((swatch) => (
                  <span
                    key={`${preset.id}-${swatch.hex}`}
                    title={`${swatch.label} (${swatch.hex})`}
                    role="img"
                    aria-label={`${swatch.label} ${swatch.hex}`}
                    className="h-6 flex-1 rounded-md border border-border-strong/40"
                    style={{ backgroundColor: swatch.hex }}
                  />
                ))}
              </div>

              <span className="type-caption text-muted-foreground">
                {preset.description}
              </span>
            </button>
          );
        })}
      </div>

      <div className="flex flex-col gap-2 rounded-xl border border-border bg-secondary/35 p-3.5 sm:flex-row sm:items-end">
        <Input
          label="Custom Primary HEX (Optional)"
          placeholder="#C58B70"
          value={customHexInput}
          disabled={disabled}
          error={customHexError}
          containerClassName="flex-1"
          maxLength={7}
          onChange={(event) => {
            setCustomHexInput(event.target.value);
            setCustomHexError(undefined);
          }}
          hint="Format: #RRGGBB"
        />
        <Button
          variant="secondary"
          size="md"
          disabled={disabled || !customHexInput.trim()}
          onClick={handleApplyCustomHex}
        >
          Apply HEX
        </Button>
      </div>

      {value?.primary_color ? (
        <div className="flex flex-wrap items-center gap-2 text-xs text-muted-foreground">
          <span
            aria-hidden="true"
            className="inline-block size-4 rounded border border-border-strong/50"
            style={{ backgroundColor: value.primary_color }}
          />
          <span>
            Active primary color:{" "}
            <strong className="font-medium text-foreground">
              {value.primary_color}
            </strong>
          </span>
        </div>
      ) : null}

      <p className="type-caption text-muted-foreground">
        Generated visual concepts approximate color moods and do not guarantee
        exact matches to physical paint or fabric swatches.
      </p>

      {error ? <FormError message={error} /> : null}
    </div>
  );
}
