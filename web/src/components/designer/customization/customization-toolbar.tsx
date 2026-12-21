"use client";

import { Badge } from "@/components/ui";
import type { CustomizationOperationAvailability } from "@/types/customization";

export interface CustomizationToolbarProps {
  readonly operations: ReadonlyArray<CustomizationOperationAvailability>;
}

/**
 * Honest capability toolbar displaying future room-customization operations as disabled
 * with explicit reasons (never renders functional-looking controls for unsupported actions).
 */
export function CustomizationToolbar({ operations }: CustomizationToolbarProps) {
  return (
    <section
      aria-labelledby="customization-ops-heading"
      className="space-y-3 rounded-xl border border-border bg-background/60 p-4 sm:p-5"
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 id="customization-ops-heading" className="type-label text-foreground">
          Planned Customization Operations
        </h2>
        <Badge variant="warning">Execution Disabled</Badge>
      </div>
      <p className="type-caption text-muted-foreground">
        Operations are gated by the approved AI provider capability registry.
        Mandatory architectural elements (walls, doors, windows, ceiling,
        flooring geometry, fixed utilities, camera perspective) remain locked.
      </p>
      <ul className="grid grid-cols-1 gap-2 sm:grid-cols-2">
        {operations.map((op) => (
          <li
            key={op.operation_type}
            className="flex flex-col justify-between gap-1 rounded-lg border border-border/80 bg-surface/70 p-3 opacity-80"
          >
            <div className="flex items-center justify-between gap-2">
              <button
                type="button"
                disabled
                aria-disabled="true"
                className="cursor-not-allowed text-left font-sans text-sm font-semibold text-foreground"
              >
                {op.label}
              </button>
              <Badge variant="neutral">Disabled</Badge>
            </div>
            <p className="type-caption text-muted-foreground">{op.reason}</p>
          </li>
        ))}
      </ul>
    </section>
  );
}
