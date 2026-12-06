"use client";

import { cn } from "@/lib/cn";
import type { RoomCategory } from "@/types/transformation";

export interface TransformationFiltersProps {
  readonly categories: ReadonlyArray<RoomCategory>;
  readonly selectedCategory: RoomCategory;
  readonly onSelectCategory: (category: RoomCategory) => void;
}

/**
 * Accessible room category filter pills for the transformation gallery.
 */
export function TransformationFilters({
  categories,
  selectedCategory,
  onSelectCategory,
}: TransformationFiltersProps) {
  return (
    <div
      role="group"
      aria-label="Filter transformations by room category"
      className="flex flex-wrap items-center gap-2.5"
    >
      {categories.map((category) => {
        const isSelected = category === selectedCategory;

        return (
          <button
            key={category}
            type="button"
            aria-pressed={isSelected}
            onClick={() => onSelectCategory(category)}
            className={cn(
              "min-h-10 rounded-full border px-4 py-2 font-sans text-sm font-medium transition-colors duration-150",
              "focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring",
              isSelected
                ? "border-primary bg-primary text-primary-foreground"
                : "border-border bg-surface text-foreground hover:border-border-strong hover:bg-secondary/70",
            )}
          >
            {category}
          </button>
        );
      })}
    </div>
  );
}
