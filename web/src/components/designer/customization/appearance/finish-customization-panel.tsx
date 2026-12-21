"use client";

import { useState } from "react";
import { AppearanceEditShell } from "@/components/designer/customization/appearance/appearance-edit-shell";
import { MaterialSwatchGrid } from "@/components/designer/customization/appearance/material-swatch-grid";
import {
  FINISH_SWATCH_OPTIONS,
  MATERIAL_COMPATIBLE_FINISHES,
  MATERIAL_SWATCH_OPTIONS,
} from "@/types/appearance";
import type { NormalizedBoundingBox } from "@/types/furniture-recognition";
import type { FurnitureSelectionValidationResponse } from "@/types/selection";

export interface FinishCustomizationPanelProps {
  readonly sessionId: string | null;
  readonly sourceRevisionId: string | null;
  readonly targetLabel: string;
  readonly validationResult: FurnitureSelectionValidationResponse | null;
  readonly manualBox: NormalizedBoundingBox | null;
  readonly enabled: boolean;
  readonly onSelectResultRevision: (revisionId: string) => void;
}

export function FinishCustomizationPanel({
  sessionId,
  sourceRevisionId,
  targetLabel,
  validationResult,
  manualBox,
  enabled,
  onSelectResultRevision,
}: FinishCustomizationPanelProps) {
  const [sourceMaterial, setSourceMaterial] = useState<string>("");
  const [selectedFinish, setSelectedFinish] = useState<string | null>(null);
  const compatible = sourceMaterial
    ? MATERIAL_COMPATIBLE_FINISHES[sourceMaterial] ?? null
    : null;
  const selectedLabel =
    FINISH_SWATCH_OPTIONS.find((f) => f.id === selectedFinish)?.label ?? "None selected";

  return (
    <AppearanceEditShell
      title="Finish Customization"
      operationType="change_finish"
      sessionId={sessionId}
      sourceRevisionId={sourceRevisionId}
      targetLabel={targetLabel}
      selectedValueLabel={selectedLabel}
      validationResult={validationResult}
      manualBox={manualBox}
      enabled={enabled}
      canSubmitValue={selectedFinish !== null}
      buildExtraFields={() =>
        selectedFinish
          ? {
              target_finish_id: selectedFinish,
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
            const allowed = next ? MATERIAL_COMPATIBLE_FINISHES[next] : null;
            if (allowed && selectedFinish && !allowed.includes(selectedFinish)) {
              setSelectedFinish(null);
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
        label="Visual finish options"
        options={FINISH_SWATCH_OPTIONS}
        compatibleIds={compatible}
        selectedId={selectedFinish}
        onSelect={setSelectedFinish}
      />
    </AppearanceEditShell>
  );
}
