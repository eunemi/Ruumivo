"use client";

import { useMemo, useRef, useState, type KeyboardEvent } from "react";
import { FormError } from "@/components/auth/form-error";
import { FormStatus } from "@/components/auth/form-status";
import { StyleSelectionCard } from "@/components/designer/style-selection-card";
import { STYLE_CATEGORY_FILTERS } from "@/lib/designer/constants";
import { cn } from "@/lib/cn";
import type { DesignerStyleOption, StyleCategory } from "@/types/designer";

export interface InteriorStyleSelectorProps {
  readonly activeStyles: ReadonlyArray<DesignerStyleOption>;
  readonly historicalSavedStyle: DesignerStyleOption | null;
  readonly stylesLoadError: string | null;
  readonly selectedStyleId: string | null;
  readonly disabled: boolean;
  readonly fieldError?: string;
  readonly onSelectStyle: (styleId: string) => void;
}

/**
 * Filterable interior style catalog displaying ONLY active database records for new generations.
 * Historical inactive styles are surfaced read-only without allowing re-selection.
 */
export function InteriorStyleSelector({
  activeStyles,
  historicalSavedStyle,
  stylesLoadError,
  selectedStyleId,
  disabled,
  fieldError,
  onSelectStyle,
}: InteriorStyleSelectorProps) {
  const [categoryFilter, setCategoryFilter] = useState<"all" | StyleCategory>(
    "all",
  );
  const cardRefs = useRef<Array<HTMLButtonElement | null>>([]);

  const visibleStyles = useMemo(() => {
    if (categoryFilter === "all") {
      return activeStyles;
    }
    return activeStyles.filter((style) => style.category === categoryFilter);
  }, [activeStyles, categoryFilter]);

  const handleRadioKeyDown = (
    event: KeyboardEvent<HTMLButtonElement>,
    index: number,
  ) => {
    if (visibleStyles.length === 0) {
      return;
    }
    let nextIndex: number | null = null;
    if (event.key === "ArrowRight" || event.key === "ArrowDown") {
      nextIndex = (index + 1) % visibleStyles.length;
    } else if (event.key === "ArrowLeft" || event.key === "ArrowUp") {
      nextIndex = (index - 1 + visibleStyles.length) % visibleStyles.length;
    } else if (event.key === "Home") {
      nextIndex = 0;
    } else if (event.key === "End") {
      nextIndex = visibleStyles.length - 1;
    }

    if (nextIndex === null) {
      return;
    }
    event.preventDefault();
    const nextStyle = visibleStyles[nextIndex];
    if (nextStyle) {
      onSelectStyle(nextStyle.id);
      cardRefs.current[nextIndex]?.focus();
    }
  };

  const selectedVisibleIndex = visibleStyles.findIndex(
    (style) => style.id === selectedStyleId,
  );

  return (
    <div className="space-y-4">
      <div className="flex flex-col justify-between gap-3 sm:flex-row sm:items-end">
        <div className="space-y-1">
          <h3 className="type-h4 text-foreground">Interior Style</h3>
          <p className="type-caption text-muted-foreground">
            Choose one active style from the Ruumivo catalog.
          </p>
        </div>

        <div
          role="group"
          aria-label="Filter styles by category"
          className="flex flex-wrap gap-1.5"
        >
          {STYLE_CATEGORY_FILTERS.map((filter) => {
            const isActive = categoryFilter === filter.value;
            return (
              <button
                key={filter.value}
                type="button"
                aria-pressed={isActive}
                onClick={() => setCategoryFilter(filter.value)}
                className={cn(
                  "min-h-9 rounded-full border px-3 py-1.5 font-sans text-xs font-medium transition-colors",
                  "focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring",
                  isActive
                    ? "border-primary bg-primary text-primary-foreground"
                    : "border-border bg-surface text-foreground hover:bg-secondary/70",
                )}
              >
                {filter.label}
              </button>
            );
          })}
        </div>
      </div>

      {historicalSavedStyle ? (
        <FormStatus
          tone="warning"
          title={`Saved style "${historicalSavedStyle.name}" is inactive`}
          message="This historical style is preserved for viewing older designs, but cannot be selected for new generations. Choose an active style below."
        />
      ) : null}

      {stylesLoadError ? (
        <FormError message={stylesLoadError} />
      ) : activeStyles.length === 0 ? (
        <FormStatus
          tone="info"
          title="No active interior styles loaded"
          message="Active styles are read from public.interior_styles in Supabase. Apply database migrations and seed data to populate selectable styles."
        />
      ) : visibleStyles.length === 0 ? (
        <p className="type-body-sm rounded-xl border border-border bg-secondary/40 px-4 py-3 text-muted-foreground">
          No active styles are available in the {categoryFilter} category.
        </p>
      ) : (
        <div
          role="radiogroup"
          aria-label="Interior styles"
          className="grid gap-3 sm:grid-cols-2"
        >
          {visibleStyles.map((style, index) => (
            <StyleSelectionCard
              key={style.id}
              style={style}
              selected={style.id === selectedStyleId}
              tabIndex={
                selectedVisibleIndex >= 0
                  ? selectedVisibleIndex === index
                    ? 0
                    : -1
                  : index === 0
                    ? 0
                    : -1
              }
              disabled={disabled}
              onSelect={() => onSelectStyle(style.id)}
              onKeyDown={(event) => handleRadioKeyDown(event, index)}
              buttonRef={(el) => {
                cardRefs.current[index] = el;
              }}
            />
          ))}
        </div>
      )}

      {fieldError ? <FormError message={fieldError} /> : null}
    </div>
  );
}
