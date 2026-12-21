"use client";

import type { WishlistItemPriority, WishlistPriceStatus, WishlistSort } from "@/types/wishlist";

export interface WishlistFilterValues {
  readonly q: string;
  readonly priority: WishlistItemPriority | "";
  readonly priceStatus: WishlistPriceStatus | "";
  readonly sort: WishlistSort;
}

export interface WishlistFiltersProps {
  readonly value: WishlistFilterValues;
  readonly onChange: (next: WishlistFilterValues) => void;
}

export function WishlistFilters({ value, onChange }: WishlistFiltersProps) {
  return (
    <div className="flex flex-wrap items-end gap-2 rounded-xl border border-border bg-surface p-3 text-xs">
      <label className="min-w-[180px] flex-1 space-y-1">
        <span className="block font-medium text-muted-foreground">Search saved items</span>
        <input
          type="search"
          value={value.q}
          placeholder="Name, brand, or private note"
          onChange={(e) => onChange({ ...value, q: e.target.value })}
          className="w-full rounded-[4px] border border-border bg-background px-2.5 py-1.5 text-xs text-foreground focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring"
        />
      </label>

      <label className="space-y-1">
        <span className="block font-medium text-muted-foreground">Priority</span>
        <select
          value={value.priority}
          onChange={(e) =>
            onChange({ ...value, priority: e.target.value as WishlistItemPriority | "" })
          }
          className="rounded-[4px] border border-border bg-background px-2 py-1.5 text-xs text-foreground"
        >
          <option value="">All</option>
          <option value="high">High</option>
          <option value="normal">Normal</option>
          <option value="low">Low</option>
        </select>
      </label>

      <label className="space-y-1">
        <span className="block font-medium text-muted-foreground">Price status</span>
        <select
          value={value.priceStatus}
          onChange={(e) =>
            onChange({ ...value, priceStatus: e.target.value as WishlistPriceStatus | "" })
          }
          className="rounded-[4px] border border-border bg-background px-2 py-1.5 text-xs text-foreground"
        >
          <option value="">All</option>
          <option value="decreased">Price decreased</option>
          <option value="increased">Price increased</option>
          <option value="unchanged">Unchanged</option>
          <option value="confirmation_required">Needs confirmation</option>
          <option value="comparison_unavailable">Unavailable</option>
        </select>
      </label>

      <label className="space-y-1">
        <span className="block font-medium text-muted-foreground">Sort by</span>
        <select
          value={value.sort}
          onChange={(e) => onChange({ ...value, sort: e.target.value as WishlistSort })}
          className="rounded-[4px] border border-border bg-background px-2 py-1.5 text-xs text-foreground"
        >
          <option value="recently_saved">Recently saved</option>
          <option value="oldest_saved">Oldest saved</option>
          <option value="product_name">Product name</option>
          <option value="price_asc">Price: low to high</option>
          <option value="price_desc">Price: high to low</option>
        </select>
      </label>
    </div>
  );
}
