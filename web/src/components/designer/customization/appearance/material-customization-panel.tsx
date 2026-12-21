"use client";

import { useState } from "react";
import { AppearanceEditShell } from "@/components/designer/customization/appearance/appearance-edit-shell";
import { MaterialSwatchGrid } from "@/components/designer/customization/appearance/material-swatch-grid";
import { MATERIAL_SWATCH_OPTIONS } from "@/types/appearance";
import type { NormalizedBoundingBox } from "@/types/furniture-recognition";
import type { FurnitureSelectionValidationResponse } from "@/types/selection";

export interface MaterialCustomizationPanelProps {
  readonly sessionId: string | null;
  readonly sourceRevisionId: string | null;
  readonly targetLabel: string;
  readonly validationResult: FurnitureSelectionValidationResponse | null;
  readonly manualBox: NormalizedBoundingBox | null;
  readonly enabled: boolean;
  readonly onSelectResultRevision: (revisionId: string) => void;
}

export function MaterialCustomizationPanel({
  sessionId,
  sourceRevisionId,
  targetLabel,
  validationResult,
  manualBox,
  enabled,
  onSelectResultRevision,
}: MaterialCustomizationPanelProps) {
  const [selectedMaterial, setSelectedMaterial] = useState<string | null>(null);
  const selectedLabel =
    MATERIAL_SWATCH_OPTIONS.find((m) => m.id === selectedMaterial)?.label ?? "None selected";

  return (
    <AppearanceEditShell
      title="Material Customization"
      operationType="change_material"
      sessionId={sessionId}
      sourceRevisionId={sourceRevisionId}
      targetLabel={targetLabel}
      selectedValueLabel={selectedLabel}
      validationResult={validationResult}
      manualBox={manualBox}
      enabled={enabled}
      canSubmitValue={selectedMaterial !== null}
      buildExtraFields={() =>
        selectedMaterial ? { target_material_id: selectedMaterial } : null
      }
      onSelectResultRevision={onSelectResultRevision}
    >
      <MaterialSwatchGrid
        label="Visual material options"
        options={MATERIAL_SWATCH_OPTIONS}
        selectedId={selectedMaterial}
        onSelect={setSelectedMaterial}
      />
      <p className="type-caption text-muted-foreground">
        Visual appearance options only — Ruumivo does not infer physical material
        composition from room photographs.
      </p>
    </AppearanceEditShell>
  );
}
