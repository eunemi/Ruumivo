"use client";

import Image from "next/image";
import { cn } from "@/lib/cn";
import { formatINR } from "@/lib/format-currency";
import type { FurnitureProduct } from "@/types/furniture";

export interface FurnitureProductCardProps {
  readonly product: FurnitureProduct;
  readonly isHighlighted?: boolean;
  readonly isPreviewSaved?: boolean;
  readonly onTogglePreviewSave?: (productId: string) => void;
}

/**
 * Editorial furniture discovery card displaying matched studio imagery, material, INR price,
 * optional hotspot highlight state, and a temporary client-only wishlist preview toggle.
 */
export function FurnitureProductCard({
  product,
  isHighlighted = false,
  isPreviewSaved = false,
  onTogglePreviewSave,
}: FurnitureProductCardProps) {
  return (
    <article
      data-highlighted={isHighlighted ? "true" : "false"}
      className={cn(
        "flex items-center gap-4 rounded-2xl border bg-surface p-3.5 transition-all duration-150 sm:p-4",
        isHighlighted
          ? "border-primary ring-2 ring-primary/25 shadow-[var(--shadow-elevated)]"
          : "border-border shadow-[var(--shadow-subtle)]",
      )}
    >
      <div className="relative h-20 w-20 shrink-0 overflow-hidden rounded-xl border border-border bg-background sm:h-24 sm:w-24">
        <Image
          src={product.imageSrc}
          alt={product.imageAlt}
          fill
          sizes="96px"
          className="object-cover"
        />
      </div>

      <div className="min-w-0 flex-1 space-y-1">
        <div className="flex flex-wrap items-center gap-x-2 gap-y-0.5">
          <span className="type-label text-primary">{product.category}</span>
          <span className="type-caption text-muted-foreground">
            · Illustrative
          </span>
          {isHighlighted ? (
            <span className="rounded-full bg-primary/10 px-2 py-0.5 font-sans text-[11px] font-medium text-primary">
              Selected in room
            </span>
          ) : null}
        </div>

        <h3 className="font-serif text-lg font-medium leading-snug text-foreground">
          {product.name}
        </h3>

        <p className="type-caption text-muted-foreground">
          {product.material} · {product.color}
        </p>

        <p className="pt-0.5 font-sans text-base font-semibold tabular-nums text-foreground">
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
          "inline-flex h-10 w-10 shrink-0 items-center justify-center rounded-full border transition-colors duration-150",
          "focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring",
          isPreviewSaved
            ? "border-primary bg-primary text-primary-foreground"
            : "border-border bg-background text-muted-foreground hover:border-border-strong hover:text-foreground",
        )}
      >
        <svg
          width="18"
          height="18"
          viewBox="0 0 20 20"
          fill={isPreviewSaved ? "currentColor" : "none"}
          aria-hidden="true"
        >
          <path
            d="M10 17.25C10 17.25 3.25 13.1 3.25 7.9C3.25 5.65 5.05 3.85 7.25 3.85C8.55 3.85 9.45 4.48 10 5.3C10.55 4.48 11.45 3.85 12.75 3.85C14.95 3.85 16.75 5.65 16.75 7.9C16.75 13.1 10 17.25 10 17.25Z"
            stroke="currentColor"
            strokeWidth="1.6"
            strokeLinecap="round"
            strokeLinejoin="round"
          />
        </svg>
      </button>
    </article>
  );
}
