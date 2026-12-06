"use client";

import Image from "next/image";
import { useState, type ReactNode } from "react";
import { FurnitureHotspot } from "@/components/landing/furniture-hotspot";
import { FurnitureProductCard } from "@/components/landing/furniture-product-card";
import { Badge } from "@/components/ui";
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
 * Isolated client boundary managing room hotspot selection, popover visibility,
 * product card highlighting, and temporary local wishlist preview state.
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
    <div className="grid grid-cols-1 gap-8 lg:grid-cols-[minmax(0,55fr)_minmax(0,45fr)] lg:items-start lg:gap-x-12 lg:gap-y-8 xl:gap-x-14">
      {/* Heading: top on Mobile/Tablet, top-right on Desktop */}
      <div className="lg:col-start-2 lg:row-start-1">{headingSlot}</div>

      {/* Room Visual + Hotspots: below heading on Mobile/Tablet, 55% left column on Desktop */}
      <div className="lg:col-start-1 lg:row-start-1 lg:row-span-2">
        <div className="rounded-2xl border border-border bg-surface p-3 shadow-[var(--shadow-subtle)] sm:p-4">
          <div className="relative aspect-[1200/896] w-full rounded-xl bg-background">
            <Image
              src={roomVisual.src}
              alt={roomVisual.alt}
              fill
              sizes="(min-width: 1280px) 672px, (min-width: 1024px) 52vw, 100vw"
              className="rounded-xl object-contain"
            />

            <div className="pointer-events-none absolute top-3 left-3 z-20">
              <Badge variant="neutral">Illustrative Design Preview</Badge>
            </div>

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

          <p className="mt-3 type-caption text-muted-foreground">
            Select any circular marker in the room to inspect sample product
            details. Items and prices are illustrative examples.
          </p>
        </div>
      </div>

      {/* Product Cards, Illustrative Estimate, & CTA: below room on Mobile/Tablet, bottom-right on Desktop */}
      <div className="space-y-6 lg:col-start-2 lg:row-start-2">
        <div className="space-y-3.5">
          {products.map((product) => (
            <FurnitureProductCard
              key={product.id}
              product={product}
              isHighlighted={product.id === activeProductId}
              isPreviewSaved={previewSavedIds.includes(product.id)}
              onTogglePreviewSave={handleTogglePreviewSave}
            />
          ))}
        </div>

        <div className="rounded-2xl border border-border bg-surface p-4 shadow-[var(--shadow-subtle)] sm:p-5">
          <div className="flex items-baseline justify-between gap-4">
            <span className="type-body-sm font-medium text-foreground">
              Featured Products Estimate
            </span>
            <span className="font-serif text-2xl font-semibold tabular-nums text-foreground">
              {formatINR(estimatedTotal)}
            </span>
          </div>
          <p className="mt-1.5 type-caption text-muted-foreground">
            Illustrative total for these three featured items only — not a full
            room makeover quote or live retail pricing.
          </p>
        </div>

        {ctaSlot}
      </div>
    </div>
  );
}
