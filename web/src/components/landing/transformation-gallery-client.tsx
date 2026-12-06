"use client";

import { useState } from "react";
import { TransformationCard } from "@/components/landing/transformation-card";
import { TransformationFilters } from "@/components/landing/transformation-filters";
import type { RoomCategory, RoomTransformation } from "@/types/transformation";

export interface TransformationGalleryClientProps {
  readonly items: ReadonlyArray<RoomTransformation>;
  readonly categories: ReadonlyArray<RoomCategory>;
}

/**
 * Isolated client boundary managing room category filtering for transformation cards.
 */
export function TransformationGalleryClient({
  items,
  categories,
}: TransformationGalleryClientProps) {
  const [selectedCategory, setSelectedCategory] =
    useState<RoomCategory>("All Rooms");

  const filteredItems =
    selectedCategory === "All Rooms"
      ? items
      : items.filter((item) => item.roomType === selectedCategory);

  return (
    <div className="space-y-8">
      <TransformationFilters
        categories={categories}
        selectedCategory={selectedCategory}
        onSelectCategory={setSelectedCategory}
      />

      {filteredItems.length > 0 ? (
        <div className="grid grid-cols-1 gap-8 md:grid-cols-2 lg:gap-10">
          {filteredItems.map((item) => (
            <TransformationCard key={item.id} transformation={item} />
          ))}
        </div>
      ) : (
        <p className="type-body text-muted-foreground">
          No transformations available for this room category.
        </p>
      )}
    </div>
  );
}
