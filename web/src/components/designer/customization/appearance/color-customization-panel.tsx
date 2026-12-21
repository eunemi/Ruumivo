"use client";

import { useState } from "react";
import { AppearanceEditShell } from "@/components/designer/customization/appearance/appearance-edit-shell";
import { ColorPalettePicker } from "@/components/designer/customization/appearance/color-palette-picker";
import { isValidHexColor, type ColorCollection } from "@/types/appearance";
import type { NormalizedBoundingBox } from "@/types/furniture-recognition";
import type { FurnitureSelectionValidationResponse } from "@/types/selection";

export interface ColorCustomizationPanelProps {
  readonly sessionId: string | null;
  readonly sourceRevisionId: string | null;
  readonly targetLabel: string;
  readonly validationResult: FurnitureSelectionValidationResponse | null;
  readonly manualBox: NormalizedBoundingBox | null;
  readonly enabled: boolean;
  readonly onSelectResultRevision: (revisionId: string) => void;
}

export function ColorCustomizationPanel({
  sessionId,
  sourceRevisionId,
  targetLabel,
  validationResult,
  manualBox,
  enabled,
  onSelectResultRevision,
}: ColorCustomizationPanelProps) {
  const [hex, setHex] = useState("#465442");
  const [presetId, setPresetId] = useState<string | null>("deep-olive");
  const [collection, setCollection] = useState<ColorCollection | null>("earthy");

  return (
    <AppearanceEditShell
      title="Color Customization"
      operationType="change_color"
      sessionId={sessionId}
      sourceRevisionId={sourceRevisionId}
      targetLabel={targetLabel}
      selectedValueLabel={hex}
      validationResult={validationResult}
      manualBox={manualBox}
      enabled={enabled}
      canSubmitValue={isValidHexColor(hex)}
      buildExtraFields={() =>
        isValidHexColor(hex)
          ? {
              target_color_hex: hex.toUpperCase(),
              color_collection: collection,
              palette_preset_id: presetId,
            }
          : null
      }
      onSelectResultRevision={onSelectResultRevision}
    >
      <ColorPalettePicker
        selectedHex={hex}
        selectedPresetId={presetId}
        selectedCollection={collection}
        onSelectColor={(sel) => {
          setHex(sel.hex);
          setPresetId(sel.presetId);
          setCollection(sel.collection);
        }}
      />
    </AppearanceEditShell>
  );
}
