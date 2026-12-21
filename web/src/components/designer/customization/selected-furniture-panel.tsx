"use client";

import { Badge, Button } from "@/components/ui";
import { moveManualBox, resizeManualBox } from "@/lib/designer/selection";
import type { CustomizationOperationAvailability } from "@/types/customization";
import type { NormalizedBoundingBox } from "@/types/furniture-recognition";
import type { FurnitureObjectRecommendationItem } from "@/types/furniture-recommendations";
import type { FurnitureSelectionValidationResponse } from "@/types/selection";

export interface SelectedFurniturePanelProps {
  readonly recognizedItem: FurnitureObjectRecommendationItem | null;
  readonly manualBox: NormalizedBoundingBox | null;
  readonly operations: ReadonlyArray<CustomizationOperationAvailability>;
  readonly validationResult: FurnitureSelectionValidationResponse | null;
  readonly validating: boolean;
  readonly canValidateOnServer: boolean;
  readonly isStale: boolean;
  readonly onChangeManualBox: (box: NormalizedBoundingBox | null) => void;
  readonly onValidateSelection: () => void;
}

/**
 * Right sidebar displaying either the selected AI-recognized furniture object metadata
 * OR the user-defined manual rectangular region (with keyboard step controls for WCAG 2.2 AA).
 * Customization operations stay honestly disabled per the approved capability registry.
 */
export function SelectedFurniturePanel({
  recognizedItem,
  manualBox,
  operations,
  validationResult,
  validating,
  canValidateOnServer,
  isStale,
  onChangeManualBox,
  onValidateSelection,
}: SelectedFurniturePanelProps) {
  const hasSelection = Boolean(recognizedItem || manualBox);

  return (
    <div className="space-y-4 rounded-xl border border-border bg-surface p-4">
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-border pb-3">
        <h2 className="type-label text-foreground">Selected Region Details</h2>
        {isStale ? (
          <Badge variant="warning">Stale — re-select</Badge>
        ) : manualBox ? (
          <Badge variant="accent">User-defined region</Badge>
        ) : recognizedItem ? (
          <Badge variant="neutral">AI-recognized object</Badge>
        ) : null}
      </div>

      {!hasSelection ? (
        <p className="type-body-sm text-muted-foreground">
          Select a recognized furniture item from the list or image, or switch to
          &ldquo;Draw Region&rdquo; to mark a rectangular area manually.
        </p>
      ) : manualBox ? (
        <div className="space-y-3">
          <p className="type-caption text-muted-foreground">
            This is a user-defined rectangular region — not an AI-recognized
            furniture category or pixel-accurate segmentation mask.
          </p>
          <dl className="grid grid-cols-2 gap-2 rounded-lg border border-border bg-background/60 p-2.5 text-xs tabular-nums">
            <div>
              <dt className="text-muted-foreground">X / Y</dt>
              <dd className="font-semibold text-foreground">
                {manualBox.x.toFixed(3)}, {manualBox.y.toFixed(3)}
              </dd>
            </div>
            <div>
              <dt className="text-muted-foreground">Width × Height</dt>
              <dd className="font-semibold text-foreground">
                {manualBox.width.toFixed(3)} × {manualBox.height.toFixed(3)}
              </dd>
            </div>
          </dl>

          {/* Accessible keyboard alternative to pointer-based drag/resize */}
          <div className="space-y-1.5">
            <p className="type-caption font-medium text-foreground">
              Keyboard adjust (5% step)
            </p>
            <div className="flex flex-wrap gap-1.5">
              <Button variant="outline" size="sm" onClick={() => onChangeManualBox(moveManualBox(manualBox, -0.05, 0))}>←</Button>
              <Button variant="outline" size="sm" onClick={() => onChangeManualBox(moveManualBox(manualBox, 0.05, 0))}>→</Button>
              <Button variant="outline" size="sm" onClick={() => onChangeManualBox(moveManualBox(manualBox, 0, -0.05))}>↑</Button>
              <Button variant="outline" size="sm" onClick={() => onChangeManualBox(moveManualBox(manualBox, 0, 0.05))}>↓</Button>
              <Button variant="outline" size="sm" onClick={() => onChangeManualBox(resizeManualBox(manualBox, "se", 0.05, 0.05))}>W/H +</Button>
              <Button variant="outline" size="sm" onClick={() => onChangeManualBox(resizeManualBox(manualBox, "se", -0.05, -0.05))}>W/H −</Button>
            </div>
          </div>
        </div>
      ) : recognizedItem ? (
        <div className="space-y-2.5">
          <p className="font-sans text-base font-semibold text-foreground">
            {recognizedItem.object.object_label}
          </p>
          {recognizedItem.object.object_description ? (
            <p className="type-body-sm text-muted-foreground">
              {recognizedItem.object.object_description}
            </p>
          ) : null}
          <dl className="space-y-1 text-xs text-muted-foreground">
            <div>
              <dt className="inline font-semibold text-foreground">Category: </dt>
              <dd className="inline">
                {recognizedItem.object.category_candidates[0] ?? "Unmapped"}
              </dd>
            </div>
            {recognizedItem.object.dominant_colors.length > 0 ? (
              <div>
                <dt className="inline font-semibold text-foreground">Colors: </dt>
                <dd className="inline">
                  {recognizedItem.object.dominant_colors.join(", ")}
                </dd>
              </div>
            ) : null}
            {recognizedItem.object.material_candidates.length > 0 ? (
              <div>
                <dt className="inline font-semibold text-foreground">Materials: </dt>
                <dd className="inline">
                  {recognizedItem.object.material_candidates.join(", ")}
                </dd>
              </div>
            ) : null}
            {recognizedItem.object.finish_candidates.length > 0 ? (
              <div>
                <dt className="inline font-semibold text-foreground">Finishes: </dt>
                <dd className="inline">
                  {recognizedItem.object.finish_candidates.join(", ")}
                </dd>
              </div>
            ) : null}
            {recognizedItem.object.design_style_candidates.length > 0 ? (
              <div>
                <dt className="inline font-semibold text-foreground">Style: </dt>
                <dd className="inline">
                  {recognizedItem.object.design_style_candidates.join(", ")}
                </dd>
              </div>
            ) : null}
          </dl>
          {recognizedItem.object.uncertainty_notes.length > 0 ? (
            <ul className="space-y-1 rounded-md border border-border bg-background/70 p-2 text-xs text-muted-foreground">
              {recognizedItem.object.uncertainty_notes.map((n, i) => (
                <li key={i}>Note: {n}</li>
              ))}
            </ul>
          ) : null}
        </div>
      ) : null}

      {hasSelection ? (
        <div className="space-y-2 border-t border-border pt-3">
          <Button
            variant="secondary"
            size="sm"
            fullWidth
            disabled={!canValidateOnServer || validating}
            onClick={onValidateSelection}
            className="rounded-[4px]"
          >
            {validating ? "Validating…" : "Validate Selection Context"}
          </Button>
          {!canValidateOnServer ? (
            <p className="type-caption text-muted-foreground">
              Start an active customization session to validate selection context
              against the server (triggers zero paid AI calls).
            </p>
          ) : null}
          {validationResult ? (
            <div className="space-y-1 rounded-lg border border-border bg-background/70 p-2.5 text-xs">
              <p className="font-semibold text-foreground">
                {validationResult.valid ? "Selection context valid" : "Selection stale or invalid"}
              </p>
              {validationResult.warnings.map((w, i) => (
                <p key={i} className="text-muted-foreground">• {w}</p>
              ))}
              {validationResult.stale_reasons.map((r, i) => (
                <p key={i} className="text-warning">• {r}</p>
              ))}
            </div>
          ) : null}
        </div>
      ) : null}

      <div className="space-y-2 border-t border-border pt-3">
        <h3 className="type-caption font-semibold text-foreground">
          Customization Actions (Disabled)
        </h3>
        <div className="flex flex-wrap gap-1.5">
          {operations.map((op) => (
            <button
              key={op.operation_type}
              type="button"
              disabled
              aria-disabled="true"
              title={op.reason}
              className="cursor-not-allowed rounded-[4px] border border-border bg-secondary/45 px-2.5 py-1 text-xs font-medium text-muted-foreground"
            >
              {op.label}
            </button>
          ))}
        </div>
      </div>
    </div>
  );
}
