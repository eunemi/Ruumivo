"use client";

import Link from "next/link";
import { useRef, useState } from "react";
import { FurnitureProductCard } from "@/components/catalogue/furniture-product-card";
import { ProductPreviewDialog } from "@/components/catalogue/product-preview-dialog";
import { useWishlistMembership } from "@/components/wishlist/use-wishlist-membership";
import { buildWishlistMembershipKey } from "@/types/wishlist";
import { buttonVariants } from "@/components/ui";
import { buildCatalogueSearchParams, type ParsedCatalogueQuery } from "@/lib/catalogue/query";
import type { PublicProductCard } from "@/types/public-catalogue";

export interface CatalogueGridClientProps {
  readonly products: ReadonlyArray<PublicProductCard>;
  readonly basePath: string;
  readonly query: ParsedCatalogueQuery;
  readonly page: number;
  readonly totalPages: number;
  readonly includeRouteFacet?: boolean;
}

/**
 * Interactive product grid managing the accessible preview dialog and focus restoration.
 */
export function CatalogueGridClient({
  products,
  basePath,
  query,
  page,
  totalPages,
  includeRouteFacet = true,
}: CatalogueGridClientProps) {
  const [selected, setSelected] = useState<PublicProductCard | null>(null);
  const lastTriggerRef = useRef<HTMLButtonElement | null>(null);
  const wishlist = useWishlistMembership(
    products.map((p) => ({
      productId: p.id,
      variantId: p.default_variant?.id ?? null,
    })),
  );

  const openPreview = (
    product: PublicProductCard,
    triggerEl: HTMLButtonElement | null,
  ) => {
    lastTriggerRef.current = triggerEl;
    setSelected(product);
  };

  const closePreview = () => {
    setSelected(null);
    const trigger = lastTriggerRef.current;
    if (trigger && trigger.isConnected) {
      requestAnimationFrame(() => trigger.focus());
    }
  };

  const buildPageHref = (targetPage: number) => {
    const params = buildCatalogueSearchParams(
      { ...query, page: targetPage },
      { includeRouteFacet },
    );
    const qs = params.toString();
    return `${basePath}${qs ? `?${qs}` : ""}#catalogue-grid`;
  };

  return (
    <>
      <div className="grid grid-cols-1 gap-5 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4">
        {products.map((product) => {
          const entry =
            wishlist.byKey[
              buildWishlistMembershipKey(product.id, product.default_variant?.id ?? null)
            ];
          return (
            <FurnitureProductCard
              key={product.id}
              product={product}
              onPreview={openPreview}
              wishlistDefaultId={wishlist.defaultWishlistId}
              wishlistSaved={entry?.is_in_favorites ?? false}
              wishlistFavoriteItemId={entry?.favorite_item_id ?? null}
              onWishlistChange={(pid, vid, saved, itemId) =>
                wishlist.setOptimisticSaved(pid, vid, saved, itemId)
              }
            />
          );
        })}
      </div>

      {totalPages > 1 ? (
        <nav
          aria-label="Catalogue pagination"
          className="mt-8 flex items-center justify-center gap-3"
        >
          {page > 1 ? (
            <Link
              href={buildPageHref(page - 1)}
              className={buttonVariants({
                variant: "outline",
                size: "sm",
                className: "rounded-[4px]",
              })}
            >
              Previous
            </Link>
          ) : (
            <span className="inline-flex min-h-9 items-center rounded-[4px] border border-border px-3.5 text-sm text-muted-foreground opacity-60">
              Previous
            </span>
          )}

          <span className="type-caption px-2 text-foreground">
            Page {page} of {totalPages}
          </span>

          {page < totalPages ? (
            <Link
              href={buildPageHref(page + 1)}
              className={buttonVariants({
                variant: "outline",
                size: "sm",
                className: "rounded-[4px]",
              })}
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

      <ProductPreviewDialog product={selected} onClose={closePreview} />
    </>
  );
}
