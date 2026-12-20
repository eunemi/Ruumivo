"use client";

import Image from "next/image";
import { cn } from "@/lib/cn";
import { formatINR } from "@/lib/format-currency";
import type { FurnitureProduct } from "@/types/furniture";

export interface FurnitureProductCardProps {
  readonly product: FurnitureProduct;
  readonly index?: number;
  readonly isHighlighted?: boolean;
  readonly isPreviewSaved?: boolean;
  readonly onTogglePreviewSave?: (productId: string) => void;
}

/**
 * Hairline-ruled atelier specification row displaying studio imagery, material, INR price,
 * active hotspot accent, and temporary client-only wishlist preview toggle.
 */
export function FurnitureProductCard({
  product,
  index = 0,
  isHighlighted = false,
  isPreviewSaved = false,
  onTogglePreviewSave,
}: FurnitureProductCardProps) {
  const indexLabel = String(index + 1).padStart(2, "0");

  return (
    <article
      data-highlighted={isHighlighted ? "true" : "false"}
      className={cn(
        "flex items-center gap-4 py-4 transition-all duration-200 sm:gap-5 sm:py-5",
        isHighlighted
          ? "border-l-2 border-l-primary bg-background/55 pr-3 pl-4"
          : "border-l-2 border-l-transparent pl-0 hover:bg-background/30",
      )}
    >
      <div className="relative h-20 w-20 shrink-0 overflow-hidden rounded-[4px] border border-border-strong/20 bg-background sm:h-22 sm:w-22">
        <Image
          src={product.imageSrc}
          alt={product.imageAlt}
          fill
          sizes="88px"
          className="object-cover"
        />
      </div>

      <div className="min-w-0 flex-1 space-y-1">
        <div className="flex flex-wrap items-center gap-x-2 gap-y-0.5">
          <span className="type-index text-[10px] text-accent">
            {indexLabel}
          </span>
          <span className="type-index text-[10px] text-primary">
            {product.category}
          </span>
          {isHighlighted ? (
            <span className="type-caption font-medium text-primary">
              · Selected in room
            </span>
          ) : (
            <span className="type-caption text-muted-foreground">
              · Illustrative
            </span>
          )}
        </div>

        <h3 className="font-serif text-xl leading-snug font-normal text-foreground">
          {product.name}
        </h3>

        <p className="type-caption text-muted-foreground">
          {product.material} · {product.color}
        </p>

        <p className="pt-0.5 font-sans text-sm font-semibold tabular-nums text-foreground">
          {formatINR(product.price)}
        </p>
      </div>

      <button
        type="button"
        aria-pressed={isPreviewSaved}
        aria-label={
          isPreviewSaved
            ? `Remove ${product.name} from temporary preview list`
            : `Mark ${product.name} in temporary preview list`
        }
        title="Temporary UI preview only — not saved to an account"
        onClick={() => onTogglePreviewSave?.(product.id)}
        className={cn(
          "inline-flex h-10 w-10 shrink-0 items-center justify-center rounded-full border transition-colors duration-200",
          "focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring",
          isPreviewSaved
            ? "border-primary bg-primary text-primary-foreground"
            : "border-border-strong/40 bg-transparent text-foreground/70 hover:border-foreground hover:text-foreground",
        )}
      >
        <svg
          width="17"
          height="17"
          viewBox="0 0 20 20"
          fill={isPreviewSaved ? "currentColor" : "none"}
          aria-hidden="true"
        >
          <path
            d="M10 17.25C10 17.25 3.25 13.1 3.25 7.9C3.25 5.65 5.05 3.85 7.25 3.85C8.55 3.85 9.45 4.48 10 5.3C10.55 4.48 11.45 3.85 12.75 3.85C14.95 3.85 16.75 5.65 16.75 7.9C16.75 13.1 10 17.25 10 17.25Z"
            stroke="currentColor"
            strokeWidth="1.5"
            strokeLinecap="round"
            strokeLinejoin="round"
          />
        </svg>
      </button>
    </article>
  );
}
