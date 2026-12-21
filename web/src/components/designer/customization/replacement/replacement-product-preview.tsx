"use client";

import { CatalogueSignedImage } from "@/components/catalogue/catalogue-image";
import { Badge } from "@/components/ui";
import { formatPriceRange } from "@/lib/catalogue/constants";
import type { SelectedReplacementCandidate } from "@/components/designer/customization/replacement-product-picker";

export interface ReplacementProductPreviewProps {
  readonly candidate: SelectedReplacementCandidate;
}

/**
 * Approved catalogue reference preview inside the replacement flow.
 * Never claims catalogue display rights grant automatic AI-processing permission.
 */
export function ReplacementProductPreview({ candidate }: ReplacementProductPreviewProps) {
  const { product, variantId, referenceImageId } = candidate;
  const priceLabel = product.price_summary
    ? formatPriceRange(
        product.price_summary.minimum_eligible_price,
        product.price_summary.maximum_eligible_price,
        product.price_summary.currency,
      )
    : "Price unavailable";

  return (
    <div className="flex items-start gap-3 rounded-lg border border-border bg-background/70 p-3">
      <div className="h-16 w-20 shrink-0 overflow-hidden rounded-md bg-secondary">
        <CatalogueSignedImage
          src={product.primary_image?.thumbnail_url ?? product.primary_image?.card_url ?? null}
          alt={product.primary_image?.alt_text ?? product.name}
          placeholderLabel="No img"
        />
      </div>
      <div className="min-w-0 flex-1 space-y-1">
        <p className="truncate font-sans text-sm font-semibold text-foreground">
          {product.name}
        </p>
        <p className="type-caption text-muted-foreground">
          {product.brand?.name ? `${product.brand.name} · ` : ""}
          Variant {variantId.slice(0, 8)}… · {priceLabel}
        </p>
        <div className="flex flex-wrap gap-1.5">
          {referenceImageId ? (
            <Badge variant="neutral">Ref image selected</Badge>
          ) : (
            <Badge variant="warning">Missing approved ref image</Badge>
          )}
          <Badge variant="warning">AI rights checked server-side</Badge>
        </div>
      </div>
    </div>
  );
}
