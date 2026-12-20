"use client";

import { motion, useReducedMotion } from "motion/react";
import { cn } from "@/lib/cn";
import type { RoomCategory } from "@/types/transformation";

export interface TransformationFiltersProps {
  readonly categories: ReadonlyArray<RoomCategory>;
  readonly selectedCategory: RoomCategory;
  readonly onSelectCategory: (category: RoomCategory) => void;
}

/**
 * Editorial underlined room category tabs with animated active indicator bar.
 */
export function TransformationFilters({
  categories,
  selectedCategory,
  onSelectCategory,
}: TransformationFiltersProps) {
  const prefersReduced = useReducedMotion();

  return (
    <div
      role="group"
      aria-label="Filter transformations by room category"
      className="flex flex-wrap items-center gap-x-6 gap-y-1 sm:gap-x-8"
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
              "relative min-h-11 py-3 font-sans text-sm font-medium tracking-[0.015em] transition-colors duration-200",
              "focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring",
              isSelected
                ? "text-foreground"
                : "text-muted-foreground hover:text-foreground",
            )}
          >
            {category}
            {isSelected ? (
              <motion.span
                layoutId={
                  prefersReduced ? undefined : "transformation-active-tab"
                }
                transition={{
                  type: "spring",
                  stiffness: 380,
                  damping: 34,
                }}
                aria-hidden="true"
                className="absolute right-0 -bottom-px left-0 h-[2px] bg-primary"
              />
            ) : null}
          </button>
        );
      })}
    </div>
  );
}
