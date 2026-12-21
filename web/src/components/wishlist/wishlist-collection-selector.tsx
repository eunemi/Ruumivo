"use client";

import type { WishlistResponse } from "@/types/wishlist";

export interface WishlistCollectionSelectorProps {
  readonly id: string;
  readonly label: string;
  readonly collections: ReadonlyArray<WishlistResponse>;
  readonly value: string;
  readonly excludeId?: string;
  readonly disabled?: boolean;
  readonly onChange: (wishlistId: string) => void;
}

export function WishlistCollectionSelector({
  id,
  label,
  collections,
  value,
  excludeId,
  disabled = false,
  onChange,
}: WishlistCollectionSelectorProps) {
  const options = excludeId
    ? collections.filter((c) => c.id !== excludeId)
    : collections;

  return (
    <label htmlFor={id} className="block space-y-1 text-xs">
      <span className="font-medium text-muted-foreground">{label}</span>
      <select
        id={id}
        disabled={disabled || options.length === 0}
        value={value}
        onChange={(e) => onChange(e.target.value)}
        className="w-full rounded-[4px] border border-border bg-background px-2.5 py-1.5 text-xs text-foreground focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring"
      >
        {options.length === 0 ? (
          <option value="">No other collections</option>
        ) : (
          options.map((col) => (
            <option key={col.id} value={col.id}>
              {col.name} ({col.item_count})
            </option>
          ))
        )}
      </select>
    </label>
  );
}
