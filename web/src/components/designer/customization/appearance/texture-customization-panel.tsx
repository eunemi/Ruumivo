"use client";

import { useState } from "react";
import { AppearanceEditShell } from "@/components/designer/customization/appearance/appearance-edit-shell";
import { MaterialSwatchGrid } from "@/components/designer/customization/appearance/material-swatch-grid";
import {
  MATERIAL_COMPATIBLE_TEXTURES,
  MATERIAL_SWATCH_OPTIONS,
  TEXTURE_SWATCH_OPTIONS,
} from "@/types/appearance";
import type { NormalizedBoundingBox } from "@/types/furniture-recognition";
import type { FurnitureSelectionValidationResponse } from "@/types/selection";

export interface TextureCustomizationPanelProps {
  readonly sessionId: string | null;
  readonly sourceRevisionId: string | null;
  readonly targetLabel: string;
  readonly validationResult: FurnitureSelectionValidationResponse | null;
  readonly manualBox: NormalizedBoundingBox | null;
  readonly enabled: boolean;
  readonly onSelectResultRevision: (revisionId: string) => void;
}

export function TextureCustomizationPanel({
  sessionId,
  sourceRevisionId,
  targetLabel,
  validationResult,
  manualBox,
  enabled,
  onSelectResultRevision,
}: TextureCustomizationPanelProps) {
  const [sourceMaterial, setSourceMaterial] = useState<string>("");
  const [selectedTexture, setSelectedTexture] = useState<string | null>(null);
  const compatible = sourceMaterial
    ? MATERIAL_COMPATIBLE_TEXTURES[sourceMaterial] ?? null
    : null;
  const selectedLabel =
    TEXTURE_SWATCH_OPTIONS.find((t) => t.id === selectedTexture)?.label ?? "None selected";

  return (
    <AppearanceEditShell
      title="Texture Customization"
      operationType="change_texture"
      sessionId={sessionId}
      sourceRevisionId={sourceRevisionId}
      targetLabel={targetLabel}
      selectedValueLabel={selectedLabel}
      validationResult={validationResult}
      manualBox={manualBox}
      enabled={enabled}
      canSubmitValue={selectedTexture !== null}
      buildExtraFields={() =>
        selectedTexture
          ? {
              target_texture_id: selectedTexture,
              source_material_id: sourceMaterial || null,
            }
          : null
      }
      onSelectResultRevision={onSelectResultRevision}
    >
      <label className="block space-y-1 text-xs">
        <span className="font-medium text-foreground">Optional material context (filters compatibility)</span>
        <select
          value={sourceMaterial}
          onChange={(e) => {
            const next = e.target.value;
            setSourceMaterial(next);
            const allowed = next ? MATERIAL_COMPATIBLE_TEXTURES[next] : null;
            if (allowed && selectedTexture && !allowed.includes(selectedTexture)) {
              setSelectedTexture(null);
            }
          }}
          className="w-full rounded-[4px] border border-border bg-background px-2 py-1.5 text-xs text-foreground focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring"
        >
          <option value="">Any material</option>
          {MATERIAL_SWATCH_OPTIONS.map((m) => (
            <option key={m.id} value={m.id}>
              {m.label}
            </option>
          ))}
        </select>
      </label>
      <MaterialSwatchGrid
        label="Visual texture options"
        options={TEXTURE_SWATCH_OPTIONS}
        compatibleIds={compatible}
        selectedId={selectedTexture}
        onSelect={setSelectedTexture}
      />
    </AppearanceEditShell>
  );
}
