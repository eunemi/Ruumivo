"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useRef, useState } from "react";
import { CatalogueNoticeState } from "@/components/catalogue/catalogue-states";
import { FurnitureProductCard } from "@/components/catalogue/furniture-product-card";
import { FurnitureSearchBar } from "@/components/catalogue/furniture-search-bar";
import { ProductPreviewDialog } from "@/components/catalogue/product-preview-dialog";
import { SearchFiltersPanel } from "@/components/catalogue/search-filters-panel";
import { useWishlistMembership } from "@/components/wishlist/use-wishlist-membership";
import { buildWishlistMembershipKey } from "@/types/wishlist";
import { Badge, Button, buttonVariants } from "@/components/ui";
import {
  buildSearchUrlParams,
  SEARCH_SORT_OPTIONS,
  type ParsedSearchQuery,
} from "@/lib/catalogue/search";
import type { PublicCatalogueSort, PublicProductCard } from "@/types/public-catalogue";
import type { PublicSearchResponse } from "@/types/public-search";

export interface SearchResultsViewProps {
  readonly query: ParsedSearchQuery;
  readonly result: PublicSearchResponse;
}

/**
 * Interactive search workspace pairing desktop filter sidebar, accessible mobile
 * filter drawer (Escape + focus restore), URL-synced sorting/pagination, and cards.
 */
export function SearchResultsView({ query, result }: SearchResultsViewProps) {
  const router = useRouter();
  const [drawerOpen, setDrawerOpen] = useState(false);
  const [previewProduct, setPreviewProduct] = useState<PublicProductCard | null>(null);
  const mobileFilterBtnRef = useRef<HTMLButtonElement>(null);
  const previewTriggerRef = useRef<HTMLButtonElement | null>(null);
  const wishlist = useWishlistMembership(
    result.items.map((entry) => ({
      productId: entry.product.id,
      variantId: entry.product.default_variant?.id ?? null,
    })),
  );

  useEffect(() => {
    if (!drawerOpen) return;
    const prev = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        setDrawerOpen(false);
        mobileFilterBtnRef.current?.focus();
      }
    };
    window.addEventListener("keydown", onKey);
    return () => {
      document.body.style.overflow = prev;
      window.removeEventListener("keydown", onKey);
    };
  }, [drawerOpen]);

  const navigate = (next: ParsedSearchQuery) => {
    const qs = buildSearchUrlParams(next).toString();
    router.push(`/furniture/search${qs ? `?${qs}` : ""}`);
  };

  const clearAll = () => {
    router.push(
      query.q ? `/furniture/search?q=${encodeURIComponent(query.q)}` : "/furniture/search",
    );
  };

  const buildPageHref = (pageNum: number) => {
    const qs = buildSearchUrlParams({ ...query, page: pageNum }).toString();
    return `/furniture/search${qs ? `?${qs}` : ""}`;
  };

  const activeChips: string[] = [
    ...query.categories.map((v) => `Category: ${v}`),
    ...query.brands.map((v) => `Brand: ${v}`),
    ...query.styles.map((v) => `Style: ${v}`),
    ...query.room_types.map((v) => `Room: ${v.replace(/_/g, " ")}`),
    ...query.colors.map((v) => `Color: ${v}`),
    ...query.retailers.map((v) => `Retailer: ${v}`),
    ...query.availabilities.map((v) => `Availability: ${v.replace(/_/g, " ")}`),
    ...(query.min_price ? [`Min: ${query.currency} ${query.min_price}`] : []),
    ...(query.max_price ? [`Max: ${query.currency} ${query.max_price}`] : []),
    ...(query.max_width_mm ? [`W ≤ ${query.max_width_mm / 10} cm`] : []),
    ...(query.max_depth_mm ? [`D ≤ ${query.max_depth_mm / 10} cm`] : []),
    ...(query.max_height_mm ? [`H ≤ ${query.max_height_mm / 10} cm`] : []),
    ...query.attrs.map((v) => v.replace(":", ": ")),
  ];

  return (
    <div className="space-y-6">
      <FurnitureSearchBar key={query.q ?? ""} initialQuery={query.q ?? ""} />

      <div className="grid grid-cols-1 gap-8 lg:grid-cols-12">
        <aside
          aria-label="Furniture search filters"
          className="hidden lg:col-span-3 lg:block"
        >
          <div className="sticky top-24 rounded-xl border border-border bg-surface p-5 shadow-[var(--shadow-subtle)]">
            <SearchFiltersPanel
              query={query}
              facets={result.facets}
              onUpdate={navigate}
              onClear={clearAll}
            />
          </div>
        </aside>

        <div className="space-y-5 lg:col-span-9">
          <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-border bg-surface px-4 py-3 shadow-[var(--shadow-subtle)]">
            <div className="flex items-center gap-3">
              <button
                ref={mobileFilterBtnRef}
                type="button"
                onClick={() => setDrawerOpen(true)}
                className={buttonVariants({
                  variant: "outline",
                  size: "sm",
                  className: "rounded-[4px] lg:hidden",
                })}
              >
                Filters{activeChips.length > 0 ? ` (${activeChips.length})` : ""}
              </button>
              <p className="type-body-sm text-foreground" aria-live="polite">
                <span className="font-semibold">{result.pagination.total}</span>{" "}
                {result.pagination.total === 1 ? "product" : "products"}
                {result.query ? ` for “${result.query}”` : ""}
              </p>
            </div>

            <label className="flex items-center gap-2 text-xs font-medium text-muted-foreground">
              <span>Sort</span>
              <select
                value={result.sort_by}
                onChange={(e) =>
                  navigate({
                    ...query,
                    sort_by: e.target.value as PublicCatalogueSort,
                    page: 1,
                  })
                }
                className="min-h-9 rounded-[4px] border border-border-strong/60 bg-background px-2.5 text-sm text-foreground"
              >
                {SEARCH_SORT_OPTIONS.map((opt) => (
                  <option key={opt.value} value={opt.value}>
                    {opt.label}
                  </option>
                ))}
              </select>
            </label>
          </div>

          {activeChips.length > 0 ? (
            <div className="flex flex-wrap items-center gap-2">
              {activeChips.map((chip) => (
                <Badge key={chip} variant="neutral">
                  {chip}
                </Badge>
              ))}
              <Button variant="ghost" size="sm" onClick={clearAll}>
                Clear Filters
              </Button>
            </div>
          ) : null}

          {result.items.length === 0 ? (
            <CatalogueNoticeState
              tone="empty"
              eyebrow="No Results"
              title="No matching furniture found"
              description="Try adjusting your search terms, removing strict variant/offer constraints, or clearing filters."
              secondaryHref="/furniture"
              secondaryLabel="Browse All Furniture"
            />
          ) : (
            <div className="grid grid-cols-1 gap-5 sm:grid-cols-2 xl:grid-cols-3">
              {result.items.map((entry) => {
                const membership =
                  wishlist.byKey[
                    buildWishlistMembershipKey(
                      entry.product.id,
                      entry.product.default_variant?.id ?? null,
                    )
                  ];
                return (
                  <div key={entry.product.id} className="flex flex-col gap-1.5">
                    <FurnitureProductCard
                      product={entry.product}
                      onPreview={(p, el) => {
                        previewTriggerRef.current = el;
                        setPreviewProduct(p);
                      }}
                      wishlistDefaultId={wishlist.defaultWishlistId}
                      wishlistSaved={membership?.is_in_favorites ?? false}
                      wishlistFavoriteItemId={membership?.favorite_item_id ?? null}
                      onWishlistChange={(pid, vid, saved, itemId) =>
                        wishlist.setOptimisticSaved(pid, vid, saved, itemId)
                      }
                    />
                    {entry.matched_variant_name ? (
                      <p className="type-caption px-1 text-muted-foreground">
                        Matching variant: {entry.matched_variant_name}
                      </p>
                    ) : null}
                  </div>
                );
              })}
            </div>
          )}

          {result.pagination.total_pages > 1 ? (
            <nav aria-label="Search pagination" className="flex items-center justify-center gap-3 pt-2">
              {result.pagination.page > 1 ? (
                <Link
                  href={buildPageHref(result.pagination.page - 1)}
                  className={buttonVariants({ variant: "outline", size: "sm", className: "rounded-[4px]" })}
                >
                  Previous
                </Link>
              ) : (
                <span className="inline-flex min-h-9 items-center rounded-[4px] border border-border px-3.5 text-sm text-muted-foreground opacity-60">
                  Previous
                </span>
              )}
              <span className="type-caption text-foreground">
                Page {result.pagination.page} of {result.pagination.total_pages}
              </span>
              {result.pagination.page < result.pagination.total_pages ? (
                <Link
                  href={buildPageHref(result.pagination.page + 1)}
                  className={buttonVariants({ variant: "outline", size: "sm", className: "rounded-[4px]" })}
                >
                  Next
                </Link>
              ) : (
                <span className="inline-flex min-h-9 items-center rounded-[4px] border border-border px-3.5 text-sm text-muted-foreground opacity-60">
                  Next
                </span>
              )}
            </nav>
          ) : null}
        </div>
      </div>

      {drawerOpen ? (
        <div
          className="fixed inset-0 z-50 flex justify-end bg-foreground/55 backdrop-blur-[2px] lg:hidden"
          onClick={(e) => {
            if (e.target === e.currentTarget) {
              setDrawerOpen(false);
              mobileFilterBtnRef.current?.focus();
            }
          }}
        >
          <div
            role="dialog"
            aria-modal="true"
            aria-label="Filter furniture results"
            className="h-full w-full max-w-xs overflow-y-auto border-l border-border bg-surface p-5 shadow-[var(--shadow-elevated)]"
          >
            <div className="mb-4 flex justify-end">
              <Button
                variant="outline"
                size="sm"
                onClick={() => {
                  setDrawerOpen(false);
                  mobileFilterBtnRef.current?.focus();
                }}
              >
                Done
              </Button>
            </div>
            <SearchFiltersPanel
              query={query}
              facets={result.facets}
              onUpdate={(next) => {
                setDrawerOpen(false);
                navigate(next);
              }}
              onClear={() => {
                setDrawerOpen(false);
                clearAll();
              }}
            />
          </div>
        </div>
      ) : null}

      <ProductPreviewDialog
        product={previewProduct}
        onClose={() => {
          setPreviewProduct(null);
          requestAnimationFrame(() => previewTriggerRef.current?.focus());
        }}
      />
    </div>
  );
}
