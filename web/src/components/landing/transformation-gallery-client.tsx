"use client";

import { AnimatePresence, motion, useReducedMotion } from "motion/react";
import { useState } from "react";
import { TransformationCard } from "@/components/landing/transformation-card";
import { TransformationFilters } from "@/components/landing/transformation-filters";
import type { RoomCategory, RoomTransformation } from "@/types/transformation";

export interface TransformationGalleryClientProps {
  readonly items: ReadonlyArray<RoomTransformation>;
  readonly categories: ReadonlyArray<RoomCategory>;
}

/**
 * Isolated client boundary managing room category filtering with calm motion transitions.
 */
export function TransformationGalleryClient({
  items,
  categories,
}: TransformationGalleryClientProps) {
  const [selectedCategory, setSelectedCategory] =
    useState<RoomCategory>("All Rooms");
  const prefersReduced = useReducedMotion();

  const filteredItems =
    selectedCategory === "All Rooms"
      ? items
      : items.filter((item) => item.roomType === selectedCategory);

  return (
    <div className="space-y-10">
      <div className="flex flex-wrap items-end justify-between gap-4 border-b border-border">
        <TransformationFilters
          categories={categories}
          selectedCategory={selectedCategory}
          onSelectCategory={setSelectedCategory}
        />
        <span className="type-index hidden pb-3.5 text-muted-foreground sm:inline-block">
          {String(filteredItems.length).padStart(2, "0")} Plates
        </span>
      </div>

      {filteredItems.length > 0 ? (
        <div
          className={
            filteredItems.length === 1
              ? "grid grid-cols-1 lg:max-w-3xl"
              : "grid grid-cols-1 gap-x-10 gap-y-14 md:grid-cols-2"
          }
        >
          <AnimatePresence mode="popLayout">
            {filteredItems.map((item, idx) => (
              <motion.div
                key={item.id}
                layout={!prefersReduced}
                initial={prefersReduced ? false : { opacity: 0, y: 14 }}
                animate={{ opacity: 1, y: 0 }}
                exit={prefersReduced ? { opacity: 0 } : { opacity: 0, y: -8 }}
                transition={{
                  duration: prefersReduced ? 0 : 0.36,
                  ease: [0.22, 1, 0.36, 1],
                }}
              >
                <TransformationCard transformation={item} index={idx} />
              </motion.div>
            ))}
          </AnimatePresence>
        </div>
      ) : (
        <p className="type-body text-muted-foreground">
          No transformations available for this room category.
        </p>
      )}
    </div>
  );
}
