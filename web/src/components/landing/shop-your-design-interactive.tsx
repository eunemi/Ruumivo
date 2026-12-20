"use client";

import Image from "next/image";
import { useState, type ReactNode } from "react";
import { FurnitureHotspot } from "@/components/landing/furniture-hotspot";
import { FurnitureProductCard } from "@/components/landing/furniture-product-card";
import { CountUp } from "@/components/react-bits";
import { calculateFurnitureEstimate, formatINR } from "@/lib/format-currency";
import type {
  FurnitureHotspot as FurnitureHotspotData,
  FurnitureProduct,
  ShopRoomVisual,
} from "@/types/furniture";

export interface ShopYourDesignInteractiveProps {
  readonly roomVisual: ShopRoomVisual;
  readonly products: ReadonlyArray<FurnitureProduct>;
  readonly hotspots: ReadonlyArray<FurnitureHotspotData>;
  readonly headingSlot: ReactNode;
  readonly ctaSlot: ReactNode;
}

/**
 * Client boundary coordinating interactive room hotspot pins, popover panels,
 * ledger highlighting, temporary preview saves, and animated INR estimate rollup.
 */
export function ShopYourDesignInteractive({
  roomVisual,
  products,
  hotspots,
  headingSlot,
  ctaSlot,
}: ShopYourDesignInteractiveProps) {
  const [activeHotspotId, setActiveHotspotId] = useState<string | null>(null);
  const [previewSavedIds, setPreviewSavedIds] = useState<ReadonlyArray<string>>(
    [],
  );

  const activeProductId =
    hotspots.find((spot) => spot.id === activeHotspotId)?.productId ?? null;

  const estimatedTotal = calculateFurnitureEstimate(products);

  const handleTogglePreviewSave = (productId: string) => {
    setPreviewSavedIds((prev) =>
      prev.includes(productId)
        ? prev.filter((id) => id !== productId)
        : [...prev, productId],
    );
  };

  return (
    <div className="grid grid-cols-1 gap-10 lg:grid-cols-12 lg:items-start lg:gap-x-12 lg:gap-y-8 xl:gap-x-14">
      {/* Heading: top on mobile/tablet, top-right on desktop */}
      <div className="lg:col-span-5 lg:col-start-8 lg:row-start-1">
        {headingSlot}
      </div>

      {/* Sticky borderless room plate with calibrated hotspot beacons */}
      <div className="lg:sticky lg:top-24 lg:col-span-7 lg:col-start-1 lg:row-span-2 lg:row-start-1">
        <figure className="space-y-3">
          <div className="relative aspect-[1200/896] w-full rounded-[6px] border border-border-strong/25 bg-background">
            <Image
              src={roomVisual.src}
              alt={roomVisual.alt}
              fill
              sizes="(min-width: 1280px) 740px, (min-width: 1024px) 56vw, 100vw"
              className="rounded-[6px] object-contain"
            />

            <span className="pointer-events-none absolute top-3 left-3 z-20 rounded-[2px] bg-foreground/78 px-2.5 py-1 font-sans text-[10px] font-semibold tracking-[0.14em] text-background uppercase backdrop-blur-sm">
              Illustrative Design Preview
            </span>

            {hotspots.map((hotspot) => {
              const matchedProduct = products.find(
                (item) => item.id === hotspot.productId,
              );
              if (!matchedProduct) {
                return null;
              }

              return (
                <FurnitureHotspot
                  key={hotspot.id}
                  hotspot={hotspot}
                  product={matchedProduct}
                  isActive={hotspot.id === activeHotspotId}
                  onSelect={setActiveHotspotId}
                  onClose={() => setActiveHotspotId(null)}
                />
              );
            })}
          </div>

          <figcaption className="flex flex-wrap items-center justify-between gap-2 border-b border-border-strong/25 pb-3">
            <span className="type-caption text-muted-foreground">
              Select any circular marker in the room to inspect sample product
              details.
            </span>
            <span className="type-index text-primary">
              {String(products.length).padStart(2, "0")} Featured Pieces
            </span>
          </figcaption>
        </figure>
      </div>

      {/* Hairline-ruled atelier specification ledger + animated estimate */}
      <div className="space-y-6 lg:col-span-5 lg:col-start-8 lg:row-start-2">
        <div className="divide-y divide-border-strong/30 border-y border-border-strong/30">
          {products.map((product, index) => (
            <FurnitureProductCard
              key={product.id}
              index={index}
              product={product}
              isHighlighted={product.id === activeProductId}
              isPreviewSaved={previewSavedIds.includes(product.id)}
              onTogglePreviewSave={handleTogglePreviewSave}
            />
          ))}
        </div>

        <div className="space-y-2 border-b border-border-strong/30 pb-5">
          <div className="flex items-baseline justify-between gap-4">
            <span className="type-index text-muted-foreground">
              Featured Pieces Estimate
            </span>
            <span
              className="font-serif text-3xl leading-none font-normal text-foreground tabular-nums sm:text-4xl"
              aria-label={`Illustrative estimate ${formatINR(estimatedTotal)}`}
            >
              <CountUp
                to={estimatedTotal}
                from={Math.max(0, estimatedTotal - 18000)}
                prefix="₹"
                separator=","
                duration={1.1}
                easing="expo"
                mode="roll"
              />
            </span>
          </div>
          <p className="type-caption text-muted-foreground">
            Illustrative total for these three featured items only — not a full
            room makeover quote or live retail pricing.
          </p>
        </div>

        {ctaSlot}
      </div>
    </div>
  );
}
