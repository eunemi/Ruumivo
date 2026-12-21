"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useMemo, useState } from "react";
import { CatalogueGridClient } from "@/components/catalogue/catalogue-grid-client";
import { CatalogueSignedImage } from "@/components/catalogue/catalogue-image";
import { ProductImageGallery } from "@/components/catalogue/product-image-gallery";
import { RetailerPriceComparisonPanel } from "@/components/retailer-comparison/retailer-price-comparison-panel";
import { WishlistButton } from "@/components/wishlist/wishlist-button";
import { Badge, Container, Section } from "@/components/ui";
import {
  formatDimensionsMm,
  formatLastChecked,
  formatObservedPrice,
  formatPriceRange,
  getPublicAvailabilityMeta,
  getRoomLabel,
  isSafeHttpsExternalUrl,
} from "@/lib/catalogue/constants";
import {
  groupOffersForVariantCurrency,
  selectDefaultVariant,
} from "@/lib/catalogue/search";
import type { PublicProductCard } from "@/types/public-catalogue";
import type { PublicProductDetailResponse } from "@/types/public-search";

export interface ProductDetailWorkspaceProps {
  readonly product: PublicProductDetailResponse;
  readonly initialVariantId?: string | null;
  readonly relatedProducts: ReadonlyArray<PublicProductCard>;
  readonly relatedBasis?: string;
}

/**
 * Complete Product Detail workspace updating photos, SKU, dimensions, attributes,
 * observed prices, and eligible same-variant retailer offers synchronously.
 */
export function ProductDetailWorkspace({
  product,
  initialVariantId,
  relatedProducts,
  relatedBasis,
}: ProductDetailWorkspaceProps) {
  const router = useRouter();
  const initialSelected = useMemo(
    () =>
      selectDefaultVariant(
        product.variants,
        initialVariantId,
        product.default_variant_id,
      ),
    [product.variants, initialVariantId, product.default_variant_id],
  );
  const [selectedVariantId, setSelectedVariantId] = useState<string | null>(
    initialSelected?.id ?? null,
  );

  const activeVariant = useMemo(
    () =>
      selectDefaultVariant(
        product.variants,
        selectedVariantId,
        product.default_variant_id,
      ),
    [product.variants, selectedVariantId, product.default_variant_id],
  );

  const offerGroups = useMemo(
    () => groupOffersForVariantCurrency(product.offers, activeVariant?.id ?? null),
    [product.offers, activeVariant?.id],
  );

  const activeImages =
    activeVariant && activeVariant.images.length > 0
      ? activeVariant.images
      : product.gallery;

  const dimensionsText = formatDimensionsMm(
    activeVariant?.width_mm,
    activeVariant?.depth_mm,
    activeVariant?.height_mm,
  );
  const weightKg =
    activeVariant?.weight_grams && activeVariant.weight_grams > 0
      ? `${(activeVariant.weight_grams / 1000).toFixed(activeVariant.weight_grams % 1000 === 0 ? 0 : 2)} kg`
      : null;

  const handleVariantChange = (variantId: string) => {
    setSelectedVariantId(variantId);
    router.replace(
      `/furniture/product/${encodeURIComponent(product.slug)}?variant=${encodeURIComponent(variantId)}`,
      { scroll: false },
    );
  };

  return (
    <>
      <Section spacing="sm" background="default">
        <Container size="wide" className="space-y-6">
          <nav aria-label="Breadcrumb" className="type-caption text-muted-foreground">
            <ol className="flex flex-wrap items-center gap-2">
              <li>
                <Link href="/furniture" className="hover:text-foreground hover:underline">
                  Furniture
                </Link>
              </li>
              {product.breadcrumbs.map((crumb) => (
                <li key={crumb.id} className="flex items-center gap-2">
                  <span aria-hidden="true">/</span>
                  <Link
                    href={`/furniture/category/${encodeURIComponent(crumb.slug)}`}
                    className="hover:text-foreground hover:underline"
                  >
                    {crumb.name}
                  </Link>
                </li>
              ))}
              <li className="flex items-center gap-2">
                <span aria-hidden="true">/</span>
                <span className="font-medium text-foreground">{product.name}</span>
              </li>
            </ol>
          </nav>

          <div className="grid grid-cols-1 gap-8 lg:grid-cols-12 lg:gap-12">
            <div className="lg:col-span-7">
              <ProductImageGallery
                key={activeVariant?.id ?? "canonical"}
                productName={product.name}
                images={activeImages}
                fallbackNotice={activeVariant?.image_fallback_notice}
              />
            </div>

            <div className="space-y-6 lg:col-span-5">
              <div className="space-y-2.5">
                <div className="flex flex-wrap items-center gap-2 text-xs text-muted-foreground">
                  <Link
                    href={`/furniture/category/${encodeURIComponent(product.category.slug)}`}
                    className="font-medium text-primary hover:underline"
                  >
                    {product.category.name}
                  </Link>
                  {product.brand ? (
                    <>
                      <span aria-hidden="true">·</span>
                      <Link
                        href={`/furniture/brand/${encodeURIComponent(product.brand.slug)}`}
                        className="hover:text-foreground hover:underline"
                      >
                        {product.brand.name}
                      </Link>
                    </>
                  ) : null}
                </div>

                <div className="flex items-start justify-between gap-3">
                  <h1 className="type-h1 text-foreground">{product.name}</h1>
                  <WishlistButton
                    productId={product.id}
                    productName={product.name}
                    variantId={activeVariant?.id ?? null}
                    size="md"
                  />
                </div>

                {product.short_description ? (
                  <p className="type-body-lg text-muted-foreground">
                    {product.short_description}
                  </p>
                ) : null}

                {activeVariant?.sku ? (
                  <p className="type-caption text-muted-foreground">
                    SKU: <span className="font-medium text-foreground">{activeVariant.sku}</span>
                  </p>
                ) : null}
              </div>

              {/* Price Summary scoped to selected variant */}
              <div className="space-y-2 rounded-xl border border-border bg-secondary/45 p-4">
                <p className="type-label text-primary">Observed Price (Selected Variant)</p>
                {activeVariant && activeVariant.price_summaries.length > 0 ? (
                  <div className="space-y-1.5">
                    {activeVariant.price_summaries.map((ps) => (
                      <div
                        key={ps.currency}
                        className="flex flex-wrap items-baseline justify-between gap-2"
                      >
                        <span className="font-sans text-xl font-semibold text-foreground">
                          {formatPriceRange(
                            ps.minimum_eligible_price,
                            ps.maximum_eligible_price,
                            ps.currency,
                          )}
                        </span>
                        <Badge variant={ps.price_freshness === "fresh" ? "success" : "warning"}>
                          {ps.price_freshness === "fresh"
                            ? "Fresh observation"
                            : "Stale — verify on retailer site"}
                        </Badge>
                      </div>
                    ))}
                  </div>
                ) : (
                  <p className="font-sans text-lg font-semibold text-foreground">
                    Price unavailable
                  </p>
                )}
                <p className="type-caption text-muted-foreground">
                  {product.external_checkout_disclosure}
                </p>
              </div>

              {/* Variant selector — only actual eligible active variants */}
              {product.variants.length > 0 ? (
                <div className="space-y-3">
                  <div className="flex items-center justify-between">
                    <h2 className="type-label text-foreground">
                      Select Variant ({product.variants.length})
                    </h2>
                    {activeVariant && !activeVariant.is_purchasable ? (
                      <Badge variant="neutral">No confirmed fresh offer</Badge>
                    ) : null}
                  </div>
                  <div
                    role="radiogroup"
                    aria-label="Product variants"
                    className="grid grid-cols-1 gap-2 sm:grid-cols-2"
                  >
                    {product.variants.map((variant) => {
                      const selected = variant.id === activeVariant?.id;
                      const vDims = formatDimensionsMm(
                        variant.width_mm,
                        variant.depth_mm,
                        variant.height_mm,
                      );
                      return (
                        <button
                          key={variant.id}
                          type="button"
                          role="radio"
                          aria-checked={selected}
                          onClick={() => handleVariantChange(variant.id)}
                          className={`flex items-start gap-2.5 rounded-lg border p-3 text-left transition-colors focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring ${
                            selected
                              ? "border-primary bg-secondary/55 ring-1 ring-primary"
                              : "border-border bg-surface hover:border-border-strong"
                          }`}
                        >
                          {variant.color_hex ? (
                            <span
                              aria-label={variant.color_name ?? variant.variant_name}
                              className="mt-0.5 inline-block h-4 w-4 shrink-0 rounded-full border border-border-strong/60"
                              style={{ backgroundColor: variant.color_hex }}
                            />
                          ) : null}
                          <span className="min-w-0 space-y-0.5">
                            <span className="block truncate text-sm font-medium text-foreground">
                              {variant.variant_name}
                            </span>
                            {variant.color_name || vDims ? (
                              <span className="type-caption block text-muted-foreground">
                                {[variant.color_name, vDims].filter(Boolean).join(" · ")}
                              </span>
                            ) : null}
                          </span>
                        </button>
                      );
                    })}
                  </div>
                </div>
              ) : null}

              {/* Style & Room Compatibility */}
              {product.styles.length > 0 || product.room_types.length > 0 ? (
                <div className="flex flex-wrap gap-1.5">
                  {product.styles.map((style) => (
                    <Link
                      key={style.id}
                      href={`/furniture/style/${encodeURIComponent(style.slug)}`}
                    >
                      <Badge variant="neutral">{style.name}</Badge>
                    </Link>
                  ))}
                  {product.room_types.map((rt) => (
                    <Link
                      key={rt}
                      href={`/furniture/search?room_type=${encodeURIComponent(rt)}`}
                    >
                      <Badge variant="neutral">{getRoomLabel(rt)}</Badge>
                    </Link>
                  ))}
                </div>
              ) : null}
            </div>
          </div>
        </Container>
      </Section>

      {/* Retailer Price Comparison strictly scoped per (variant, currency) */}
      <Section spacing="md" background="secondary" bordered>
        <Container size="wide" className="space-y-6">
          <div className="space-y-2">
            <p className="type-label text-primary">External Retailer Comparison</p>
            <h2 className="type-h2 text-foreground">
              Eligible Offers for {activeVariant?.variant_name ?? "Selected Variant"}
            </h2>
            <p className="type-body-sm max-w-3xl text-muted-foreground">
              Offers are compared strictly within the same variant and currency.
              Ruumivo does not process checkout, guarantee current merchant pricing,
              or include unverified shipping, tax, or assembly charges.
            </p>
          </div>

          {offerGroups.length === 0 ? (
            <div className="rounded-xl border border-border bg-surface p-6 text-center">
              <p className="type-body text-foreground">
                No eligible verified-domain retailer offers exist for this variant right now.
              </p>
            </div>
          ) : (
            <div className="space-y-6">
              {offerGroups.map((group) => (
                <div key={group.currency} className="space-y-3">
                  <h3 className="type-h4 text-foreground">
                    {group.currency} Offers ({group.items.length})
                  </h3>
                  <div className="grid grid-cols-1 gap-3">
                    {group.items.map((entry) => {
                      const o = entry.offer;
                      const avail = getPublicAvailabilityMeta(
                        o.availability_status,
                        o.availability_freshness,
                      );
                      const price = formatObservedPrice(o.current_price, o.currency);
                      const refPrice =
                        o.discount_percentage && o.reference_price
                          ? formatObservedPrice(o.reference_price, o.currency)
                          : null;
                      const priceDate = formatLastChecked(o.price_observed_at);
                      const availDate = formatLastChecked(o.availability_observed_at);
                      const safeUrl = isSafeHttpsExternalUrl(o.product_url);
                      return (
                        <div
                          key={o.id}
                          className="flex flex-col justify-between gap-4 rounded-xl border border-border bg-surface p-4 shadow-[var(--shadow-subtle)] sm:flex-row sm:items-center sm:p-5"
                        >
                          <div className="flex items-start gap-3">
                            {o.retailer.logo_url ? (
                              <div className="flex h-12 w-16 shrink-0 items-center justify-center rounded-lg border border-border bg-secondary/40 p-1">
                                <CatalogueSignedImage
                                  src={o.retailer.logo_url}
                                  alt={o.retailer.logo_alt_text ?? `${o.retailer.name} logo`}
                                  fit="contain"
                                  placeholderLabel={o.retailer.name}
                                />
                              </div>
                            ) : null}
                            <div className="space-y-1">
                              <div className="flex flex-wrap items-center gap-2">
                                <p className="font-sans text-base font-semibold text-foreground">
                                  {o.retailer.name}
                                </p>
                                {entry.is_lowest_observed_for_variant_currency ? (
                                  <Badge variant="success">
                                    Lowest fresh observed ({o.currency})
                                  </Badge>
                                ) : null}
                                <Badge variant={avail.variant}>{avail.label}</Badge>
                              </div>
                              <div className="flex flex-wrap items-baseline gap-2">
                                <span className="font-sans text-lg font-semibold text-foreground">
                                  {price ?? "Price unavailable"}
                                </span>
                                {refPrice ? (
                                  <span className="text-xs text-muted-foreground line-through">
                                    {refPrice}
                                  </span>
                                ) : null}
                                {o.discount_percentage ? (
                                  <Badge variant="accent">
                                    {o.discount_percentage}% off verified
                                  </Badge>
                                ) : null}
                              </div>
                              <p className="type-caption text-muted-foreground">
                                Price checked: {priceDate ?? "Unknown"} · Availability
                                checked: {availDate ?? "Unknown"}
                              </p>
                              {entry.comparison_scope_note ? (
                                <p className="type-caption text-primary">
                                  {entry.comparison_scope_note}
                                </p>
                              ) : null}
                            </div>
                          </div>

                          {safeUrl ? (
                            <a
                              href={o.product_url}
                              target="_blank"
                              rel="noopener noreferrer nofollow ugc"
                              className="inline-flex min-h-10 shrink-0 items-center justify-center gap-1 rounded-[4px] border border-primary bg-primary px-4 py-2 font-sans text-sm font-medium text-primary-foreground transition-colors hover:bg-primary-hover focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring"
                            >
                              View at Retailer ↗
                            </a>
                          ) : null}
                        </div>
                      );
                    })}
                  </div>
                </div>
              ))}
            </div>
          )}

          {activeVariant ? (
            <RetailerPriceComparisonPanel
              key={`${product.slug}:${activeVariant.id}:${offerGroups[0]?.currency ?? "INR"}`}
              slug={product.slug}
              variantId={activeVariant.id}
              currency={offerGroups[0]?.currency ?? "INR"}
            />
          ) : null}
        </Container>
      </Section>

      {/* Description & Grouped Specifications */}
      <Section spacing="md" background="default">
        <Container size="wide" className="grid grid-cols-1 gap-10 lg:grid-cols-12">
          <div className="space-y-4 lg:col-span-5">
            <h2 className="type-h2 text-foreground">Product Details</h2>
            {product.description ? (
              <p className="type-body whitespace-pre-line text-muted-foreground">
                {product.description}
              </p>
            ) : (
              <p className="type-body-sm text-muted-foreground">
                Detailed product description has not been recorded yet.
              </p>
            )}
            {product.manufacturer_model_number ? (
              <p className="type-caption text-muted-foreground">
                Model Number:{" "}
                <span className="font-medium text-foreground">
                  {product.manufacturer_model_number}
                </span>
              </p>
            ) : null}
          </div>

          <div className="space-y-6 lg:col-span-7">
            <h2 className="type-h2 text-foreground">Specifications</h2>

            <div className="space-y-4">
              <div className="overflow-hidden rounded-xl border border-border bg-surface">
                <h3 className="type-label border-b border-border bg-secondary/45 px-4 py-2.5 text-foreground">
                  Dimensions & Weight ({activeVariant?.variant_name ?? "Standard"})
                </h3>
                <dl className="divide-y divide-border text-sm">
                  <div className="flex justify-between gap-4 px-4 py-2.5">
                    <dt className="text-muted-foreground">Dimensions (W × D × H)</dt>
                    <dd className="text-right font-medium text-foreground">
                      {dimensionsText ?? "Not recorded"}
                    </dd>
                  </div>
                  <div className="flex justify-between gap-4 px-4 py-2.5">
                    <dt className="text-muted-foreground">Weight</dt>
                    <dd className="text-right font-medium text-foreground">
                      {weightKg ?? "Not recorded"}
                    </dd>
                  </div>
                </dl>
              </div>

              {activeVariant && activeVariant.attributes.length > 0 ? (
                <div className="overflow-hidden rounded-xl border border-border bg-surface">
                  <h3 className="type-label border-b border-border bg-secondary/45 px-4 py-2.5 text-foreground">
                    Variant Specifications
                  </h3>
                  <dl className="divide-y divide-border text-sm">
                    {activeVariant.attributes.map((spec) => (
                      <div key={spec.code} className="flex justify-between gap-4 px-4 py-2.5">
                        <dt className="text-muted-foreground">{spec.name}</dt>
                        <dd className="text-right font-medium text-foreground">
                          {spec.display_value}
                          {spec.unit ? ` ${spec.unit}` : ""}
                        </dd>
                      </div>
                    ))}
                  </dl>
                </div>
              ) : null}

              {product.specification_groups.map((group) => (
                <div
                  key={group.group_key}
                  className="overflow-hidden rounded-xl border border-border bg-surface"
                >
                  <h3 className="type-label border-b border-border bg-secondary/45 px-4 py-2.5 text-foreground">
                    {group.label}
                  </h3>
                  <dl className="divide-y divide-border text-sm">
                    {group.items.map((spec) => (
                      <div key={spec.code} className="flex justify-between gap-4 px-4 py-2.5">
                        <dt className="text-muted-foreground">{spec.name}</dt>
                        <dd className="text-right font-medium text-foreground">
                          {spec.display_value}
                          {spec.unit ? ` ${spec.unit}` : ""}
                        </dd>
                      </div>
                    ))}
                  </dl>
                </div>
              ))}
            </div>
          </div>
        </Container>
      </Section>

      {/* Deterministic Related Furniture */}
      {relatedProducts.length > 0 ? (
        <Section spacing="md" background="surface" bordered>
          <Container size="wide" className="space-y-6">
            <div className="space-y-1.5">
              <h2 className="type-h2 text-foreground">Related Furniture</h2>
              {relatedBasis ? (
                <p className="type-caption text-muted-foreground">{relatedBasis}</p>
              ) : null}
            </div>
            <CatalogueGridClient
              products={relatedProducts}
              basePath="/furniture"
              query={{ currency: "INR", sort_by: "newest", page: 1, limit: 24 }}
              page={1}
              totalPages={1}
            />
          </Container>
        </Section>
      ) : null}
    </>
  );
}
