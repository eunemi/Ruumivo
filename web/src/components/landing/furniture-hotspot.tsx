"use client";

import { useEffect, useRef } from "react";
import { cn } from "@/lib/cn";
import { formatINR } from "@/lib/format-currency";
import type { FurnitureHotspot as FurnitureHotspotData, FurnitureProduct } from "@/types/furniture";

export interface FurnitureHotspotProps {
  readonly hotspot: FurnitureHotspotData;
  readonly product: FurnitureProduct;
  readonly isActive: boolean;
  readonly onSelect: (hotspotId: string) => void;
  readonly onClose: () => void;
}

/**
 * Interactive percentage-positioned hotspot marker with an accessible product popover.
 */
export function FurnitureHotspot({
  hotspot,
  product,
  isActive,
  onSelect,
  onClose,
}: FurnitureHotspotProps) {
  const wrapperRef = useRef<HTMLDivElement>(null);
  const triggerRef = useRef<HTMLButtonElement>(null);
  const popoverId = `${hotspot.id}-popover`;

  useEffect(() => {
    if (!isActive) {
      return;
    }

    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        onClose();
        triggerRef.current?.focus();
      }
    };

    const handlePointerDown = (event: PointerEvent) => {
      if (
        wrapperRef.current &&
        event.target instanceof Node &&
        !wrapperRef.current.contains(event.target)
      ) {
        onClose();
      }
    };

    window.addEventListener("keydown", handleKeyDown);
    document.addEventListener("pointerdown", handlePointerDown);
    return () => {
      window.removeEventListener("keydown", handleKeyDown);
      document.removeEventListener("pointerdown", handlePointerDown);
    };
  }, [isActive, onClose]);

  const horizontalPositionClass =
    hotspot.xPercent >= 65
      ? "right-0"
      : hotspot.xPercent <= 35
        ? "left-0"
        : "left-1/2 -translate-x-1/2";

  const verticalPlacement =
    hotspot.popoverPlacement ?? (hotspot.yPercent >= 60 ? "top" : "bottom");

  const verticalPositionClass =
    verticalPlacement === "top" ? "bottom-full mb-2" : "top-full mt-2";

  return (
    <div
      ref={wrapperRef}
      style={{ left: `${hotspot.xPercent}%`, top: `${hotspot.yPercent}%` }}
      className={cn(
        "absolute -translate-x-1/2 -translate-y-1/2",
        isActive ? "z-30" : "z-10",
      )}
    >
      <button
        ref={triggerRef}
        type="button"
        aria-label={hotspot.label}
        aria-expanded={isActive}
        aria-controls={popoverId}
        onClick={() => (isActive ? onClose() : onSelect(hotspot.id))}
        className={cn(
          "group flex h-10 w-10 items-center justify-center rounded-full transition-transform duration-150",
          "focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring",
          isActive && "scale-105",
        )}
      >
        <span
          aria-hidden="true"
          className={cn(
            "flex h-6 w-6 items-center justify-center rounded-full border-2 shadow-[var(--shadow-elevated)] transition-colors duration-150",
            isActive
              ? "border-surface bg-primary ring-4 ring-primary/25"
              : "border-primary bg-surface group-hover:bg-secondary",
          )}
        >
          <span
            className={cn(
              "h-2 w-2 rounded-full transition-colors duration-150",
              isActive ? "bg-surface" : "bg-primary",
            )}
          />
        </span>
      </button>

      {isActive ? (
        <div
          id={popoverId}
          role="region"
          aria-label={`${product.name} preview details`}
          className={cn(
            "absolute z-40 w-44 rounded-xl border border-border bg-surface p-3.5 text-left shadow-[var(--shadow-elevated)] sm:w-60",
            horizontalPositionClass,
            verticalPositionClass,
          )}
        >
          <div className="flex items-start justify-between gap-2">
            <div>
              <p className="type-label text-primary">{product.category}</p>
              <p className="font-serif text-base font-medium leading-snug text-foreground">
                {product.name}
              </p>
            </div>
            <button
              type="button"
              onClick={() => {
                onClose();
                triggerRef.current?.focus();
              }}
              aria-label={`Close ${product.name} preview`}
              className="inline-flex h-7 w-7 shrink-0 items-center justify-center rounded-md text-muted-foreground transition-colors hover:bg-secondary hover:text-foreground focus-visible:outline-2 focus-visible:outline-offset-1 focus-visible:outline-ring"
            >
              <svg
                width="14"
                height="14"
                viewBox="0 0 14 14"
                fill="none"
                aria-hidden="true"
              >
                <path
                  d="M3.5 3.5L10.5 10.5M10.5 3.5L3.5 10.5"
                  stroke="currentColor"
                  strokeWidth="1.5"
                  strokeLinecap="round"
                />
              </svg>
            </button>
          </div>

          <p className="mt-1.5 font-sans text-sm font-semibold tabular-nums text-foreground">
            {formatINR(product.price)}
          </p>
          <p className="mt-1 type-caption text-muted-foreground">
            {product.material} · {product.color}
          </p>
          <p className="mt-1.5 type-caption text-muted-foreground">
            Illustrative preview item
          </p>
        </div>
      ) : null}
    </div>
  );
}
