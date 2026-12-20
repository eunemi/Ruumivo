"use client";

import { useState } from "react";
import { Button } from "@/components/ui";
import { SUPPORTED_PUBLIC_CURRENCIES } from "@/lib/catalogue/constants";
import { cmToMm, mmToCmInput, type ParsedSearchQuery } from "@/lib/catalogue/search";
import type { AvailabilityStatus } from "@/types/attributes-offers";
import type { PublicRoomType, SupportedPublicCurrency } from "@/types/public-catalogue";
import type { PublicFacetOption, PublicSearchFacetsResponse } from "@/types/public-search";

export interface SearchFiltersPanelProps {
  readonly query: ParsedSearchQuery;
  readonly facets: PublicSearchFacetsResponse;
  readonly onUpdate: (next: ParsedSearchQuery) => void;
  readonly onClear: () => void;
}

function toggleList(list: ReadonlyArray<string>, value: string): string[] {
  return list.includes(value) ? list.filter((x) => x !== value) : [...list, value];
}

function FacetChecklist({
  title,
  options,
  onToggle,
}: {
  readonly title: string;
  readonly options: ReadonlyArray<PublicFacetOption>;
  readonly onToggle: (value: string) => void;
}) {
  if (options.length === 0) return null;
  return (
    <fieldset className="space-y-2 border-t border-border pt-4">
      <legend className="type-label text-foreground">{title}</legend>
      <ul className="space-y-1.5">
        {options.map((opt) => (
          <li key={opt.value}>
            <label className="flex cursor-pointer items-center justify-between gap-2 text-sm text-foreground/90">
              <span className="flex min-w-0 items-center gap-2">
                <input
                  type="checkbox"
                  checked={opt.selected}
                  onChange={() => onToggle(opt.value)}
                  className="h-4 w-4 rounded border-border-strong accent-primary focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring"
                />
                <span className="truncate">{opt.label}</span>
              </span>
              <span className="type-caption shrink-0 text-muted-foreground">
                {opt.count}
              </span>
            </label>
          </li>
        ))}
      </ul>
    </fieldset>
  );
}

/**
 * Faceted server-side filter sidebar with dimension conversion (cm -> mm),
 * currency-specific price bounds, and dynamic inherited category attributes.
 */
export function SearchFiltersPanel({
  query,
  facets,
  onUpdate,
  onClear,
}: SearchFiltersPanelProps) {
  const [minPrice, setMinPrice] = useState(query.min_price ?? "");
  const [maxPrice, setMaxPrice] = useState(query.max_price ?? "");
  const [maxWidthCm, setMaxWidthCm] = useState(mmToCmInput(query.max_width_mm));
  const [maxDepthCm, setMaxDepthCm] = useState(mmToCmInput(query.max_depth_mm));
  const [maxHeightCm, setMaxHeightCm] = useState(mmToCmInput(query.max_height_mm));

  const applyRange = (event: React.FormEvent) => {
    event.preventDefault();
    onUpdate({
      ...query,
      min_price: minPrice.trim() || undefined,
      max_price: maxPrice.trim() || undefined,
      max_width_mm: cmToMm(maxWidthCm),
      max_depth_mm: cmToMm(maxDepthCm),
      max_height_mm: cmToMm(maxHeightCm),
      page: 1,
    });
  };

  const toggleAttrValue = (code: string, val: string) => {
    const map = new Map<string, string[]>();
    for (const pair of query.attrs) {
      const idx = pair.indexOf(":");
      if (idx <= 0) continue;
      const k = pair.slice(0, idx);
      const vs = pair.slice(idx + 1).split(",").filter(Boolean);
      map.set(k, vs);
    }
    const updated = toggleList(map.get(code) ?? [], val);
    if (updated.length > 0) map.set(code, updated);
    else map.delete(code);
    const nextAttrs = Array.from(map.entries()).map(([k, vs]) => `${k}:${vs.join(",")}`);
    onUpdate({ ...query, attrs: nextAttrs, page: 1 });
  };

  return (
    <div className="space-y-5">
      <div className="flex items-center justify-between gap-2">
        <h2 className="type-h4 text-foreground">Filters</h2>
        <Button variant="ghost" size="sm" onClick={onClear} className="rounded-[4px]">
          Clear All
        </Button>
      </div>

      {/* Price & Max Dimensions (cm -> canonical mm) */}
      <form onSubmit={applyRange} className="space-y-3 border-t border-border pt-4">
        <label className="flex flex-col gap-1 text-xs font-medium text-muted-foreground">
          <span>Currency</span>
          <select
            value={query.currency}
            onChange={(e) =>
              onUpdate({
                ...query,
                currency: e.target.value as SupportedPublicCurrency,
                min_price: undefined,
                max_price: undefined,
                page: 1,
              })
            }
            className="min-h-9 rounded-[4px] border border-border-strong/60 bg-background px-2.5 text-sm text-foreground"
          >
            {SUPPORTED_PUBLIC_CURRENCIES.map((c) => (
              <option key={c} value={c}>
                {c}
              </option>
            ))}
          </select>
        </label>

        <fieldset className="space-y-1.5">
          <legend className="type-label text-foreground">Price ({query.currency})</legend>
          <div className="grid grid-cols-2 gap-2">
            <input
              type="number"
              min="0"
              step="1"
              placeholder="Min"
              aria-label={`Minimum price in ${query.currency}`}
              value={minPrice}
              onChange={(e) => setMinPrice(e.target.value)}
              className="min-h-9 w-full rounded-[4px] border border-border-strong/60 bg-background px-2.5 text-sm text-foreground"
            />
            <input
              type="number"
              min="0"
              step="1"
              placeholder="Max"
              aria-label={`Maximum price in ${query.currency}`}
              value={maxPrice}
              onChange={(e) => setMaxPrice(e.target.value)}
              className="min-h-9 w-full rounded-[4px] border border-border-strong/60 bg-background px-2.5 text-sm text-foreground"
            />
          </div>
        </fieldset>

        <fieldset className="space-y-1.5">
          <legend className="type-label text-foreground">Max Dimensions (cm)</legend>
          <div className="grid grid-cols-3 gap-2">
            <input
              type="number"
              min="1"
              step="0.5"
              placeholder="W cm"
              aria-label="Maximum width in centimeters"
              value={maxWidthCm}
              onChange={(e) => setMaxWidthCm(e.target.value)}
              className="min-h-9 w-full rounded-[4px] border border-border-strong/60 bg-background px-2 text-xs text-foreground"
            />
            <input
              type="number"
              min="1"
              step="0.5"
              placeholder="D cm"
              aria-label="Maximum depth in centimeters"
              value={maxDepthCm}
              onChange={(e) => setMaxDepthCm(e.target.value)}
              className="min-h-9 w-full rounded-[4px] border border-border-strong/60 bg-background px-2 text-xs text-foreground"
            />
            <input
              type="number"
              min="1"
              step="0.5"
              placeholder="H cm"
              aria-label="Maximum height in centimeters"
              value={maxHeightCm}
              onChange={(e) => setMaxHeightCm(e.target.value)}
              className="min-h-9 w-full rounded-[4px] border border-border-strong/60 bg-background px-2 text-xs text-foreground"
            />
          </div>
          <p className="type-caption text-muted-foreground">
            Converted to mm on the server; unknown dimensions are excluded.
          </p>
        </fieldset>

        <Button type="submit" variant="secondary" size="sm" fullWidth className="rounded-[4px]">
          Apply Ranges
        </Button>
      </form>

      <FacetChecklist
        title="Category"
        options={facets.categories}
        onToggle={(v) =>
          onUpdate({ ...query, categories: toggleList(query.categories, v), page: 1 })
        }
      />
      <FacetChecklist
        title="Brand"
        options={facets.brands}
        onToggle={(v) =>
          onUpdate({ ...query, brands: toggleList(query.brands, v), page: 1 })
        }
      />
      <FacetChecklist
        title="Room Type"
        options={facets.room_types}
        onToggle={(v) =>
          onUpdate({
            ...query,
            room_types: toggleList(query.room_types, v) as PublicRoomType[],
            page: 1,
          })
        }
      />
      <FacetChecklist
        title="Interior Style"
        options={facets.styles}
        onToggle={(v) =>
          onUpdate({ ...query, styles: toggleList(query.styles, v), page: 1 })
        }
      />
      <FacetChecklist
        title="Color"
        options={facets.colors}
        onToggle={(v) =>
          onUpdate({ ...query, colors: toggleList(query.colors, v), page: 1 })
        }
      />
      <FacetChecklist
        title="Availability"
        options={facets.availabilities}
        onToggle={(v) =>
          onUpdate({
            ...query,
            availabilities: toggleList(query.availabilities, v) as AvailabilityStatus[],
            page: 1,
          })
        }
      />
      <FacetChecklist
        title="Eligible Retailer"
        options={facets.retailers}
        onToggle={(v) =>
          onUpdate({ ...query, retailers: toggleList(query.retailers, v), page: 1 })
        }
      />

      {facets.attributes.map((attr) =>
        attr.options.length > 0 ? (
          <FacetChecklist
            key={attr.code}
            title={attr.is_inherited ? `${attr.name} (inherited)` : attr.name}
            options={attr.options}
            onToggle={(v) => toggleAttrValue(attr.code, v)}
          />
        ) : null,
      )}
    </div>
  );
}
