"use client";

import { useState } from "react";
import {
  APPROVED_COLOR_PRESETS,
  isValidHexColor,
  type ColorCollection,
} from "@/types/appearance";

export interface ColorPalettePickerProps {
  readonly selectedHex: string;
  readonly selectedPresetId: string | null;
  readonly selectedCollection: ColorCollection | null;
  readonly onSelectColor: (params: {
    hex: string;
    presetId: string | null;
    collection: ColorCollection | null;
  }) => void;
}

const COLLECTIONS: ReadonlyArray<{ readonly id: ColorCollection | "all"; readonly label: string }> = [
  { id: "all", label: "All" },
  { id: "neutral", label: "Neutral" },
  { id: "warm", label: "Warm" },
  { id: "cool", label: "Cool" },
  { id: "earthy", label: "Earthy" },
  { id: "pastel", label: "Pastel" },
  { id: "bold", label: "Bold" },
];

/**
 * Accessible color swatch picker with custom HEX validation (PART 14.5).
 * Selecting swatches NEVER triggers paid AI calls or renders CSS filters on room images.
 */
export function ColorPalettePicker({
  selectedHex,
  selectedPresetId,
  onSelectColor,
}: ColorPalettePickerProps) {
  const [filter, setFilter] = useState<ColorCollection | "all">("all");
  const [hexDraft, setHexDraft] = useState(selectedHex);
  const [hexError, setHexError] = useState<string | null>(null);

  const visible =
    filter === "all"
      ? APPROVED_COLOR_PRESETS
      : APPROVED_COLOR_PRESETS.filter((p) => p.collection === filter);

  return (
    <div className="space-y-3">
      <div className="flex flex-wrap gap-1" role="group" aria-label="Color collections">
        {COLLECTIONS.map((col) => {
          const active = filter === col.id;
          return (
            <button
              key={col.id}
              type="button"
              aria-pressed={active}
              onClick={() => setFilter(col.id)}
              className={`rounded-[4px] border px-2 py-1 text-[11px] font-medium focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring ${
                active
                  ? "border-primary bg-primary text-primary-foreground"
                  : "border-border bg-background text-muted-foreground hover:text-foreground"
              }`}
            >
              {col.label}
            </button>
          );
        })}
      </div>

      <div className="grid grid-cols-2 gap-2" role="group" aria-label="Illustrative color swatches">
        {visible.map((preset) => {
          const isSelected =
            selectedPresetId === preset.preset_id ||
            selectedHex.toUpperCase() === preset.hex_code.toUpperCase();
          return (
            <button
              key={preset.preset_id}
              type="button"
              aria-pressed={isSelected}
              onClick={() => {
                setHexDraft(preset.hex_code);
                setHexError(null);
                onSelectColor({
                  hex: preset.hex_code,
                  presetId: preset.preset_id,
                  collection: preset.collection,
                });
              }}
              className={`flex items-center gap-2 rounded-lg border px-2 py-1.5 text-left text-xs focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring ${
                isSelected
                  ? "border-primary bg-primary/10 font-semibold text-foreground"
                  : "border-border bg-background text-foreground hover:bg-secondary/40"
              }`}
            >
              <span
                aria-hidden="true"
                className="h-5 w-5 shrink-0 rounded-full border border-border-strong"
                style={{ backgroundColor: preset.hex_code }}
              />
              <span className="min-w-0 flex-1 truncate">
                {preset.label}
                {isSelected ? " (Selected)" : ""}
              </span>
            </button>
          );
        })}
      </div>

      <div className="space-y-1">
        <label htmlFor="custom-hex-input" className="block text-xs font-medium text-foreground">
          Custom HEX (illustrative target only)
        </label>
        <div className="flex gap-2">
          <input
            id="custom-hex-input"
            type="text"
            value={hexDraft}
            maxLength={7}
            placeholder="#465442"
            onChange={(e) => {
              const next = e.target.value;
              setHexDraft(next);
              if (isValidHexColor(next)) {
                setHexError(null);
                onSelectColor({
                  hex: next.trim().toUpperCase(),
                  presetId: null,
                  collection: null,
                });
              } else {
                setHexError("Enter a valid 6-digit hex color (e.g., #465442).");
              }
            }}
            className="w-full rounded-[4px] border border-border bg-background px-2.5 py-1.5 font-sans text-xs tabular-nums text-foreground focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring"
          />
          <span
            aria-label={`Selected swatch preview ${selectedHex}`}
            className="h-8 w-8 shrink-0 rounded border border-border-strong"
            style={{ backgroundColor: isValidHexColor(selectedHex) ? selectedHex : "transparent" }}
          />
        </div>
        {hexError ? <p className="text-[11px] text-error">{hexError}</p> : null}
      </div>

      <p className="type-caption text-muted-foreground">
        Illustrative swatches only — AI-generated appearance depends on room
        lighting and shading; exact HEX reproduction is not guaranteed.
      </p>
    </div>
  );
}
