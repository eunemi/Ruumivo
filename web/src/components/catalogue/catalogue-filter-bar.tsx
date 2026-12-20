"use client";

import { useRouter } from "next/navigation";
import { Badge, Button } from "@/components/ui";
import {
  getBudgetLabel,
  getRoomLabel,
  INR_BUDGET_PRESETS,
  PUBLIC_SORT_OPTIONS,
  ROOM_TYPE_LABELS,
  SUPPORTED_PUBLIC_CURRENCIES,
} from "@/lib/catalogue/constants";
import { buildCatalogueSearchParams, type ParsedCatalogueQuery } from "@/lib/catalogue/query";
import type {
  PublicBudgetRangeKey,
  PublicCatalogueSort,
  PublicCategorySummary,
  PublicRoomType,
  PublicRoomTypeSummary,
  SupportedPublicCurrency,
} from "@/types/public-catalogue";

export interface CatalogueFilterBarProps {
  readonly basePath: string;
  readonly query: ParsedCatalogueQuery;
  readonly total: number;
  readonly categories?: ReadonlyArray<PublicCategorySummary>;
  readonly availableRoomTypes?: ReadonlyArray<PublicRoomTypeSummary>;
  readonly lockCategory?: boolean;
  readonly lockStyle?: boolean;
  readonly lockBrand?: boolean;
}

function flattenCategories(
  nodes: ReadonlyArray<PublicCategorySummary>,
): ReadonlyArray<{ readonly slug: string; readonly label: string }> {
  const out: Array<{ slug: string; label: string }> = [];
  for (const node of nodes) {
    const prefix = node.depth > 1 ? `${"— ".repeat(node.depth - 1)}` : "";
    out.push({ slug: node.slug, label: `${prefix}${node.name}` });
    if (node.children.length > 0) {
      out.push(...flattenCategories(node.children));
    }
  }
  return out;
}

/**
 * URL-synchronized filter, currency, budget & sorting toolbar preserving browser history.
 */
export function CatalogueFilterBar({
  basePath,
  query,
  total,
  categories = [],
  availableRoomTypes = [],
  lockCategory = false,
  lockStyle = false,
  lockBrand = false,
}: CatalogueFilterBarProps) {
  const router = useRouter();
  const flatCats = flattenCategories(categories);
  const roomOptions: ReadonlyArray<{ readonly value: PublicRoomType; readonly label: string }> =
    availableRoomTypes.length > 0
      ? availableRoomTypes.map((r) => ({ value: r.room_type, label: r.label }))
      : (Object.entries(ROOM_TYPE_LABELS) as Array<[PublicRoomType, string]>).map(
          ([value, label]) => ({ value, label }),
        );

  const navigate = (patch: Partial<ParsedCatalogueQuery>) => {
    const merged: ParsedCatalogueQuery = {
      ...query,
      ...patch,
      page: patch.page ?? 1,
    };
    if (merged.currency !== "INR") {
      (merged as { budget_range?: PublicBudgetRangeKey }).budget_range = undefined;
    }
    const params = buildCatalogueSearchParams(merged, {
      includeRouteFacet: !(lockCategory || lockStyle || lockBrand),
    });
    const qs = params.toString();
    router.push(`${basePath}${qs ? `?${qs}` : ""}#catalogue-grid`, { scroll: false });
  };

  const hasFilters = Boolean(
    (!lockCategory && query.category) ||
      (!lockBrand && query.brand) ||
      (!lockStyle && query.style) ||
      query.room_type ||
      query.budget_range ||
      query.currency !== "INR",
  );

  return (
    <div className="space-y-4 rounded-xl border border-border bg-surface p-4 shadow-[var(--shadow-subtle)] sm:p-5">
      <div className="flex flex-col gap-3 lg:flex-row lg:items-end lg:justify-between">
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:flex lg:flex-wrap lg:items-end">
          {!lockCategory && flatCats.length > 0 ? (
            <label className="flex flex-col gap-1 text-xs font-medium text-muted-foreground">
              <span>Category</span>
              <select
                value={query.category ?? ""}
                onChange={(e) =>
                  navigate({ category: e.target.value || undefined })
                }
                className="min-h-10 rounded-[4px] border border-border-strong/60 bg-background px-3 text-sm text-foreground focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring"
              >
                <option value="">All Categories</option>
                {flatCats.map((c) => (
                  <option key={c.slug} value={c.slug}>
                    {c.label}
                  </option>
                ))}
              </select>
            </label>
          ) : null}

          <label className="flex flex-col gap-1 text-xs font-medium text-muted-foreground">
            <span>Room Type</span>
            <select
              value={query.room_type ?? ""}
              onChange={(e) =>
                navigate({
                  room_type: (e.target.value || undefined) as PublicRoomType | undefined,
                })
              }
              className="min-h-10 rounded-[4px] border border-border-strong/60 bg-background px-3 text-sm text-foreground focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring"
            >
              <option value="">All Rooms</option>
              {roomOptions.map((r) => (
                <option key={r.value} value={r.value}>
                  {r.label}
                </option>
              ))}
            </select>
          </label>

          <label className="flex flex-col gap-1 text-xs font-medium text-muted-foreground">
            <span>Currency</span>
            <select
              value={query.currency}
              onChange={(e) =>
                navigate({
                  currency: e.target.value as SupportedPublicCurrency,
                  budget_range: undefined,
                })
              }
              className="min-h-10 rounded-[4px] border border-border-strong/60 bg-background px-3 text-sm text-foreground focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring"
            >
              {SUPPORTED_PUBLIC_CURRENCIES.map((c) => (
                <option key={c} value={c}>
                  {c}
                </option>
              ))}
            </select>
          </label>

          {query.currency === "INR" ? (
            <label className="flex flex-col gap-1 text-xs font-medium text-muted-foreground">
              <span>Budget (INR)</span>
              <select
                value={query.budget_range ?? ""}
                onChange={(e) =>
                  navigate({
                    budget_range: (e.target.value || undefined) as
                      | PublicBudgetRangeKey
                      | undefined,
                  })
                }
                className="min-h-10 rounded-[4px] border border-border-strong/60 bg-background px-3 text-sm text-foreground focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring"
              >
                <option value="">Any Budget</option>
                {INR_BUDGET_PRESETS.map((b) => (
                  <option key={b.key} value={b.key}>
                    {b.label}
                  </option>
                ))}
              </select>
            </label>
          ) : null}
        </div>

        <div className="flex flex-wrap items-end justify-between gap-3 lg:justify-end">
          <label className="flex flex-col gap-1 text-xs font-medium text-muted-foreground">
            <span>Sort By</span>
            <select
              value={query.sort_by}
              onChange={(e) =>
                navigate({ sort_by: e.target.value as PublicCatalogueSort })
              }
              className="min-h-10 rounded-[4px] border border-border-strong/60 bg-background px-3 text-sm text-foreground focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring"
            >
              {PUBLIC_SORT_OPTIONS.map((opt) => (
                <option key={opt.value} value={opt.value}>
                  {opt.label}
                </option>
              ))}
            </select>
          </label>

          <p className="type-caption pb-2.5 text-muted-foreground" aria-live="polite">
            {total} {total === 1 ? "product" : "products"}
          </p>
        </div>
      </div>

      {hasFilters ? (
        <div className="flex flex-wrap items-center gap-2 border-t border-border/80 pt-3">
          <span className="type-caption text-muted-foreground">Active:</span>
          {!lockCategory && query.category ? (
            <Badge variant="neutral">Category: {query.category}</Badge>
          ) : null}
          {!lockBrand && query.brand ? (
            <Badge variant="neutral">Brand: {query.brand}</Badge>
          ) : null}
          {!lockStyle && query.style ? (
            <Badge variant="neutral">Style: {query.style}</Badge>
          ) : null}
          {query.room_type ? (
            <Badge variant="neutral">Room: {getRoomLabel(query.room_type)}</Badge>
          ) : null}
          {query.currency !== "INR" ? (
            <Badge variant="neutral">Currency: {query.currency}</Badge>
          ) : null}
          {query.budget_range ? (
            <Badge variant="primary">
              {getBudgetLabel(query.budget_range)}
            </Badge>
          ) : null}
          <Button
            variant="ghost"
            size="sm"
            onClick={() => router.push(`${basePath}#catalogue-grid`, { scroll: false })}
            className="ml-auto rounded-[4px]"
          >
            Clear Filters
          </Button>
        </div>
      ) : null}
    </div>
  );
}
