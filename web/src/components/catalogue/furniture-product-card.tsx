"use client";

import Link from "next/link";
import { CatalogueSignedImage } from "@/components/catalogue/catalogue-image";
import { Badge, Button } from "@/components/ui";
import { WishlistButton } from "@/components/wishlist/wishlist-button";
import {
  formatLastChecked,
  formatObservedPrice,
  formatPriceRange,
  getPublicAvailabilityMeta,
  isSafeHttpsExternalUrl,
} from "@/lib/catalogue/constants";
import type { PublicProductCard } from "@/types/public-catalogue";

export interface FurnitureProductCardProps {
  readonly product: PublicProductCard;
  readonly onPreview: (product: PublicProductCard, triggerEl: HTMLButtonElement | null) => void;
  readonly wishlistDefaultId?: string | null;
  readonly wishlistSaved?: boolean;
  readonly wishlistFavoriteItemId?: string | null;
  readonly onWishlistChange?: (productId: string, variantId: string | null, saved: boolean, itemId: string | null) => void;
}

/**
 * Reusable public furniture card displaying strictly verified public-safe data.
 * Integrates server-confirmed Favorites toggling via `WishlistButton` (zero fake states).
 */
export function FurnitureProductCard({
  product,
  onPreview,
  wishlistDefaultId = null,
  wishlistSaved = false,
  wishlistFavoriteItemId = null,
  onWishlistChange,
}: FurnitureProductCardProps) {
  const priceSummary = product.price_summary ?? null;
  const priceText = priceSummary
    ? formatPriceRange(
        priceSummary.minimum_eligible_price,
        priceSummary.maximum_eligible_price,
        priceSummary.currency,
      )
    : "Price unavailable";

  const availabilityMeta = getPublicAvailabilityMeta(
    product.availability_summary.status,
    product.availability_summary.freshness,
  );
  const lastChecked = formatLastChecked(
    priceSummary?.last_observed_at ??
      product.availability_summary.last_observed_at,
  );

  const primaryOffer = product.primary_offer ?? null;
  const verifiedRefPrice =
    primaryOffer?.discount_percentage && primaryOffer.reference_price
      ? formatObservedPrice(primaryOffer.reference_price, primaryOffer.currency)
      : null;
  const canOpenRetailer =
    primaryOffer !== null && isSafeHttpsExternalUrl(primaryOffer.product_url);

  const imageUrl =
    product.primary_image?.card_url ??
    product.primary_image?.thumbnail_url ??
    product.primary_image?.full_url ??
    null;

  return (
    <article className="group flex h-full flex-col overflow-hidden rounded-xl border border-border bg-surface shadow-[var(--shadow-subtle)] transition-colors duration-200 hover:border-border-strong">
      <div className="relative aspect-[4/3] w-full overflow-hidden bg-secondary/60">
        <CatalogueSignedImage
          src={imageUrl}
          alt={product.primary_image?.alt_text ?? product.name}
          width={product.primary_image?.width}
          height={product.primary_image?.height}
          placeholderLabel="Photo coming soon"
          className="transition-transform duration-300 group-hover:scale-[1.02]"
        />
        <div className="absolute top-3 left-3 flex flex-wrap gap-1.5">
          <Badge variant={availabilityMeta.variant}>{availabilityMeta.label}</Badge>
          {primaryOffer?.discount_percentage ? (
            <Badge variant="accent">
              {primaryOffer.discount_percentage}% off verified
            </Badge>
          ) : null}
        </div>
        <div className="absolute top-3 right-3">
          <WishlistButton
            productId={product.id}
            productName={product.name}
            variantId={product.default_variant?.id ?? null}
            preferredRetailerOfferId={primaryOffer?.id ?? null}
            defaultWishlistId={wishlistDefaultId}
            initialSaved={wishlistSaved}
            initialFavoriteItemId={wishlistFavoriteItemId}
            onSavedChange={(saved, itemId) =>
              onWishlistChange?.(product.id, product.default_variant?.id ?? null, saved, itemId)
            }
          />
        </div>
      </div>

      <div className="flex flex-1 flex-col justify-between gap-4 p-4 sm:p-5">
        <div className="space-y-2">
          <div className="flex flex-wrap items-center gap-x-2 gap-y-1 text-xs text-muted-foreground">
            <Link
              href={`/furniture/category/${encodeURIComponent(product.category.slug)}`}
              className="font-medium text-primary hover:underline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring"
            >
              {product.category.name}
            </Link>
            {product.brand ? (
              <>
                <span aria-hidden="true">·</span>
                <Link
                  href={`/furniture/brand/${encodeURIComponent(product.brand.slug)}`}
                  className="hover:text-foreground hover:underline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring"
                >
                  {product.brand.name}
                </Link>
              </>
            ) : null}
          </div>

          <h3 className="type-h4 line-clamp-2 text-foreground">
            <Link
              href={`/furniture/product/${encodeURIComponent(product.slug)}`}
              className="hover:text-primary hover:underline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring"
            >
              {product.name}
            </Link>
          </h3>

          {product.default_variant ? (
            <p className="type-caption flex items-center gap-1.5 text-muted-foreground">
              {product.default_variant.color_hex ? (
                <span
                  aria-hidden="true"
                  className="inline-block h-2.5 w-2.5 rounded-full border border-border-strong/50"
                  style={{ backgroundColor: product.default_variant.color_hex }}
                />
              ) : null}
              <span>
                {product.default_variant.variant_name}
                {product.eligible_variant_count > 1
                  ? ` + ${product.eligible_variant_count - 1} more`
                  : ""}
              </span>
            </p>
          ) : null}
        </div>

        <div className="space-y-3 border-t border-border/80 pt-3">
          <div className="space-y-0.5">
            <div className="flex flex-wrap items-baseline gap-2">
              <p className="font-sans text-base font-semibold text-foreground">
                {priceText}
              </p>
              {verifiedRefPrice ? (
                <p className="font-sans text-xs text-muted-foreground line-through">
                  {verifiedRefPrice}
                </p>
              ) : null}
            </div>
            <p className="type-caption text-muted-foreground">
              {priceSummary
                ? priceSummary.price_freshness === "stale"
                  ? `Observed ${priceSummary.currency} price · stale${lastChecked ? ` (${lastChecked})` : ""}`
                  : `Observed ${priceSummary.currency} price${lastChecked ? ` · checked ${lastChecked}` : ""}`
                : "No eligible price observation yet"}
            </p>
          </div>

          <div className="flex flex-col gap-2 sm:flex-row">
            <Button
              variant="secondary"
              size="sm"
              fullWidth
              className="rounded-[4px]"
              onClick={(event) => onPreview(product, event.currentTarget)}
            >
              Preview
            </Button>
            {canOpenRetailer && primaryOffer ? (
              <a
                href={primaryOffer.product_url}
                target="_blank"
                rel="noopener noreferrer nofollow ugc"
                aria-label={`View ${product.name} at ${primaryOffer.retailer.name} (opens in new tab)`}
                className="inline-flex min-h-9 w-full items-center justify-center gap-1 rounded-[4px] border border-primary bg-primary px-3 py-2 font-sans text-sm font-medium text-primary-foreground transition-colors hover:bg-primary-hover focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring"
              >
                <span>View at Retailer</span>
                <span aria-hidden="true">↗</span>
              </a>
            ) : null}
          </div>
        </div>
      </div>
    </article>
  );
}
