"use client";

import Link from "next/link";
import { useEffect, useRef, useState } from "react";
import { CatalogueSignedImage } from "@/components/catalogue/catalogue-image";
import { Badge, Button, buttonVariants } from "@/components/ui";
import {
  formatDimensionsMm,
  formatLastChecked,
  formatObservedPrice,
  formatPriceRange,
  getPublicAvailabilityMeta,
  getRoomLabel,
  isSafeHttpsExternalUrl,
} from "@/lib/catalogue/constants";
import type {
  PublicProductCard,
  PublicProductSummaryResponse,
} from "@/types/public-catalogue";

export interface ProductPreviewDialogProps {
  readonly product: PublicProductCard | null;
  readonly onClose: () => void;
}

const FOCUSABLE_SELECTOR =
  'a[href], button:not([disabled]), select:not([disabled]), textarea:not([disabled]), input:not([disabled]), [tabindex]:not([tabindex="-1"])';

/**
 * Accessible lightweight product preview modal loaded from the public read-only API.
 * Enforces Escape closing, Tab/Shift+Tab focus trap, and safe external retailer links.
 */
export function ProductPreviewDialog({
  product,
  onClose,
}: ProductPreviewDialogProps) {
  const dialogRef = useRef<HTMLDivElement>(null);
  const closeButtonRef = useRef<HTMLButtonElement>(null);
  const [attempt, setAttempt] = useState(0);
  const [state, setState] = useState<
    | { readonly kind: "idle" }
    | { readonly kind: "loading" }
    | { readonly kind: "loaded"; readonly data: PublicProductSummaryResponse }
    | { readonly kind: "error"; readonly message: string }
  >({ kind: "idle" });
  const [activeImageIndex, setActiveImageIndex] = useState(0);

  useEffect(() => {
    if (!product) {
      return;
    }

    const controller = new AbortController();
    let cancelled = false;
    const prevOverflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    closeButtonRef.current?.focus();

    async function loadSummary(slug: string) {
      setState({ kind: "loading" });
      setActiveImageIndex(0);
      try {
        const res = await fetch(
          `/api/catalogue/products/${encodeURIComponent(slug)}/summary`,
          { method: "GET", cache: "no-store", signal: controller.signal },
        );
        if (cancelled) return;
        if (!res.ok) {
          setState({
            kind: "error",
            message:
              res.status === 404
                ? "This product is no longer publicly available."
                : "Unable to load product preview right now. Please try again.",
          });
          return;
        }
        const data = (await res.json()) as PublicProductSummaryResponse;
        if (!cancelled) {
          setState({ kind: "loaded", data });
        }
      } catch {
        if (!cancelled && !controller.signal.aborted) {
          setState({
            kind: "error",
            message: "Unable to reach the catalogue preview service.",
          });
        }
      }
    }

    void loadSummary(product.slug);

    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        event.preventDefault();
        onClose();
        return;
      }
      if (event.key === "Tab" && dialogRef.current) {
        const nodes = Array.from(
          dialogRef.current.querySelectorAll<HTMLElement>(FOCUSABLE_SELECTOR),
        ).filter((el) => el.offsetParent !== null);
        if (nodes.length === 0) return;
        const first = nodes[0]!;
        const last = nodes[nodes.length - 1]!;
        if (event.shiftKey && document.activeElement === first) {
          event.preventDefault();
          last.focus();
        } else if (!event.shiftKey && document.activeElement === last) {
          event.preventDefault();
          first.focus();
        }
      }
    };

    window.addEventListener("keydown", handleKeyDown);
    return () => {
      cancelled = true;
      controller.abort();
      document.body.style.overflow = prevOverflow;
      window.removeEventListener("keydown", handleKeyDown);
    };
  }, [product, attempt, onClose]);

  if (!product) {
    return null;
  }

  const loaded = state.kind === "loaded" ? state.data : null;
  const activeImage = loaded?.gallery[activeImageIndex] ?? loaded?.gallery[0] ?? null;

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-foreground/55 p-3 backdrop-blur-[2px] sm:p-6"
      onClick={(event) => {
        if (event.target === event.currentTarget) {
          onClose();
        }
      }}
    >
      <div
        ref={dialogRef}
        role="dialog"
        aria-modal="true"
        aria-labelledby="product-preview-title"
        className="max-h-[92vh] w-full max-w-4xl overflow-y-auto rounded-2xl border border-border bg-surface text-foreground shadow-[var(--shadow-elevated)]"
      >
        <div className="sticky top-0 z-10 flex items-center justify-between gap-4 border-b border-border bg-surface/95 px-5 py-4 backdrop-blur-sm sm:px-6">
          <div className="min-w-0">
            <p className="type-caption text-primary">Product Preview</p>
            <h2
              id="product-preview-title"
              className="type-h4 truncate text-foreground"
            >
              {loaded?.name ?? product.name}
            </h2>
          </div>
          <button
            ref={closeButtonRef}
            type="button"
            onClick={onClose}
            aria-label="Close product preview"
            className={buttonVariants({
              variant: "outline",
              size: "sm",
              className: "shrink-0 rounded-[4px]",
            })}
          >
            Close
          </button>
        </div>

        <div className="p-5 sm:p-6">
          {state.kind === "loading" || state.kind === "idle" ? (
            <div role="status" className="grid grid-cols-1 gap-6 md:grid-cols-2">
              <div className="aspect-[4/3] animate-pulse rounded-xl bg-secondary" />
              <div className="space-y-4">
                <div className="h-5 w-1/3 animate-pulse rounded bg-secondary" />
                <div className="h-8 w-3/4 animate-pulse rounded bg-secondary" />
                <div className="h-20 w-full animate-pulse rounded bg-secondary" />
                <div className="h-24 w-full animate-pulse rounded bg-secondary" />
              </div>
              <span className="sr-only">Loading product details…</span>
            </div>
          ) : state.kind === "error" ? (
            <div role="alert" className="space-y-4 rounded-xl border border-error-border bg-error-surface p-6 text-center">
              <p className="type-body text-error-foreground">{state.message}</p>
              <div className="flex justify-center gap-3">
                <Button
                  variant="primary"
                  size="sm"
                  onClick={() => setAttempt((prev) => prev + 1)}
                  className="rounded-[4px]"
                >
                  Retry
                </Button>
                <Button
                  variant="outline"
                  size="sm"
                  onClick={onClose}
                  className="rounded-[4px]"
                >
                  Close
                </Button>
              </div>
            </div>
          ) : loaded ? (
            <div className="grid grid-cols-1 gap-6 md:grid-cols-12">
              <div className="space-y-3 md:col-span-6">
                <div className="aspect-[4/3] w-full overflow-hidden rounded-xl border border-border bg-secondary/60">
                  <CatalogueSignedImage
                    src={
                      activeImage?.detail_url ??
                      activeImage?.card_url ??
                      activeImage?.full_url ??
                      null
                    }
                    alt={activeImage?.alt_text ?? loaded.name}
                    width={activeImage?.width}
                    height={activeImage?.height}
                    placeholderLabel="No approved photograph available"
                  />
                </div>
                {loaded.gallery.length > 1 ? (
                  <div className="flex flex-wrap gap-2" role="list" aria-label="Product photographs">
                    {loaded.gallery.map((img, idx) => (
                      <button
                        key={img.id ?? idx}
                        type="button"
                        onClick={() => setActiveImageIndex(idx)}
                        aria-label={`View image ${idx + 1}: ${img.alt_text}`}
                        aria-current={idx === activeImageIndex ? "true" : undefined}
                        className={`h-16 w-20 overflow-hidden rounded-lg border transition-colors focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring ${
                          idx === activeImageIndex
                            ? "border-primary ring-1 ring-primary"
                            : "border-border hover:border-border-strong"
                        }`}
                      >
                        <CatalogueSignedImage
                          src={img.thumbnail_url ?? img.card_url ?? img.full_url}
                          alt={img.alt_text}
                          placeholderLabel="Thumb"
                        />
                      </button>
                    ))}
                  </div>
                ) : null}
              </div>

              <div className="space-y-5 md:col-span-6">
                <div className="space-y-2">
                  <div className="flex flex-wrap items-center gap-2 text-xs text-muted-foreground">
                    <Link
                      href={`/furniture/category/${encodeURIComponent(loaded.category.slug)}`}
                      className="font-medium text-primary hover:underline"
                    >
                      {loaded.category.name}
                    </Link>
                    {loaded.brand ? (
                      <>
                        <span aria-hidden="true">·</span>
                        <Link
                          href={`/furniture/brand/${encodeURIComponent(loaded.brand.slug)}`}
                          className="hover:underline"
                        >
                          {loaded.brand.name}
                        </Link>
                      </>
                    ) : null}
                  </div>
                  {loaded.short_description ? (
                    <p className="type-body text-foreground/90">
                      {loaded.short_description}
                    </p>
                  ) : null}
                  {loaded.description ? (
                    <p className="type-body-sm text-muted-foreground">
                      {loaded.description}
                    </p>
                  ) : null}
                </div>

                {loaded.price_summaries.length > 0 ? (
                  <div className="space-y-2 rounded-xl border border-border bg-secondary/45 p-4">
                    <p className="type-label text-primary">Observed Price Summary</p>
                    {loaded.price_summaries.map((summary) => (
                      <div key={summary.currency} className="flex flex-wrap items-baseline justify-between gap-2">
                        <span className="font-sans text-lg font-semibold text-foreground">
                          {formatPriceRange(
                            summary.minimum_eligible_price,
                            summary.maximum_eligible_price,
                            summary.currency,
                          )}
                        </span>
                        <Badge variant={summary.price_freshness === "fresh" ? "success" : "warning"}>
                          {summary.price_freshness === "fresh"
                            ? "Fresh observation"
                            : "Stale — verify on retailer site"}
                        </Badge>
                      </div>
                    ))}
                    <p className="type-caption text-muted-foreground">
                      {loaded.external_checkout_disclosure}
                    </p>
                  </div>
                ) : (
                  <div className="rounded-xl border border-border bg-secondary/45 p-4">
                    <p className="font-sans text-sm font-semibold text-foreground">
                      Price unavailable
                    </p>
                    <p className="type-caption mt-1 text-muted-foreground">
                      No eligible active retailer offer is currently available.
                    </p>
                  </div>
                )}

                {loaded.styles.length > 0 || loaded.room_types.length > 0 ? (
                  <div className="flex flex-wrap gap-1.5">
                    {loaded.styles.map((s) => (
                      <Badge key={s.id} variant="neutral">
                        {s.name}
                      </Badge>
                    ))}
                    {loaded.room_types.map((rt) => (
                      <Badge key={rt} variant="neutral">
                        {getRoomLabel(rt)}
                      </Badge>
                    ))}
                  </div>
                ) : null}

                {loaded.variants.length > 0 ? (
                  <div className="space-y-2">
                    <h3 className="type-label text-foreground">
                      Eligible Variants ({loaded.variants.length})
                    </h3>
                    <ul className="space-y-1.5 text-sm text-muted-foreground">
                      {loaded.variants.slice(0, 5).map((v) => {
                        const dims = formatDimensionsMm(v.width_mm, v.depth_mm, v.height_mm);
                        return (
                          <li key={v.id} className="flex flex-wrap items-center gap-2">
                            {v.color_hex ? (
                              <span
                                aria-hidden="true"
                                className="inline-block h-3 w-3 rounded-full border border-border-strong/50"
                                style={{ backgroundColor: v.color_hex }}
                              />
                            ) : null}
                            <span className="font-medium text-foreground">{v.variant_name}</span>
                            {dims ? <span>· {dims}</span> : null}
                          </li>
                        );
                      })}
                    </ul>
                  </div>
                ) : null}

                {loaded.specifications.length > 0 ? (
                  <div className="space-y-2">
                    <h3 className="type-label text-foreground">Specifications</h3>
                    <dl className="divide-y divide-border rounded-lg border border-border text-sm">
                      {loaded.specifications.map((spec) => (
                        <div key={spec.code} className="flex justify-between gap-4 px-3 py-2">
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

                {loaded.offers.length > 0 ? (
                  <div className="space-y-2.5">
                    <h3 className="type-label text-foreground">
                      Eligible Retailer Offers
                    </h3>
                    <ul className="space-y-2">
                      {loaded.offers.map((offer) => {
                        const avail = getPublicAvailabilityMeta(
                          offer.availability_status,
                          offer.availability_freshness,
                        );
                        const price = formatObservedPrice(offer.current_price, offer.currency);
                        const checked = formatLastChecked(offer.price_observed_at);
                        const safe = isSafeHttpsExternalUrl(offer.product_url);
                        return (
                          <li
                            key={offer.id}
                            className="flex flex-col justify-between gap-3 rounded-lg border border-border bg-background/70 p-3 sm:flex-row sm:items-center"
                          >
                            <div className="space-y-1">
                              <p className="font-sans text-sm font-semibold text-foreground">
                                {offer.retailer.name} · {offer.variant_name}
                              </p>
                              <div className="flex flex-wrap items-center gap-2">
                                <span className="font-sans text-sm font-medium text-foreground">
                                  {price ?? "Price unavailable"}
                                </span>
                                <Badge variant={avail.variant}>{avail.label}</Badge>
                              </div>
                              {checked ? (
                                <p className="type-caption text-muted-foreground">
                                  Last checked {checked}
                                </p>
                              ) : null}
                            </div>
                            {safe ? (
                              <a
                                href={offer.product_url}
                                target="_blank"
                                rel="noopener noreferrer nofollow ugc"
                                aria-label={`View at ${offer.retailer.name} (opens external website in new tab)`}
                                className="inline-flex min-h-9 shrink-0 items-center justify-center gap-1 rounded-[4px] border border-primary bg-primary px-3.5 py-2 font-sans text-xs font-medium text-primary-foreground transition-colors hover:bg-primary-hover focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring"
                              >
                                View at Retailer ↗
                              </a>
                            ) : null}
                          </li>
                        );
                      })}
                    </ul>
                  </div>
                ) : null}
              </div>
            </div>
          ) : null}
        </div>
      </div>
    </div>
  );
}
