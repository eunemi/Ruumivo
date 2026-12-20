"use client";

import { useEffect, useRef, useState } from "react";
import { CatalogueSignedImage } from "@/components/catalogue/catalogue-image";
import { Button, buttonVariants } from "@/components/ui";
import type { PublicMediaAsset } from "@/types/public-catalogue";

export interface ProductImageGalleryProps {
  readonly productName: string;
  readonly images: ReadonlyArray<PublicMediaAsset>;
  readonly fallbackNotice?: string | null;
}

const FOCUSABLE =
  'a[href], button:not([disabled]), [tabindex]:not([tabindex="-1"])';

/**
 * Accessible product gallery with thumbnails, prev/next controls, mobile touch swipe,
 * zoom toggle, explicit variant fallback disclosure, and fullscreen modal preview.
 */
export function ProductImageGallery({
  productName,
  images,
  fallbackNotice,
}: ProductImageGalleryProps) {
  const [activeIndex, setActiveIndex] = useState(0);
  const [zoomed, setZoomed] = useState(false);
  const [expanded, setExpanded] = useState(false);
  const touchStartXRef = useRef<number | null>(null);
  const expandBtnRef = useRef<HTMLButtonElement>(null);
  const closeBtnRef = useRef<HTMLButtonElement>(null);
  const dialogRef = useRef<HTMLDivElement>(null);

  const safeIndex = images.length === 0 ? 0 : Math.min(activeIndex, images.length - 1);
  const active = images[safeIndex] ?? null;

  const step = (delta: number) => {
    if (images.length <= 1) return;
    setZoomed(false);
    setActiveIndex((prev) => (prev + delta + images.length) % images.length);
  };

  useEffect(() => {
    if (!expanded) return;
    const prevOverflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    closeBtnRef.current?.focus();

    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        event.preventDefault();
        setExpanded(false);
        expandBtnRef.current?.focus();
      } else if (event.key === "ArrowLeft") {
        setActiveIndex((prev) => (images.length > 0 ? (prev - 1 + images.length) % images.length : 0));
      } else if (event.key === "ArrowRight") {
        setActiveIndex((prev) => (images.length > 0 ? (prev + 1) % images.length : 0));
      } else if (event.key === "Tab" && dialogRef.current) {
        const nodes = Array.from(dialogRef.current.querySelectorAll<HTMLElement>(FOCUSABLE));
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

    window.addEventListener("keydown", onKeyDown);
    return () => {
      document.body.style.overflow = prevOverflow;
      window.removeEventListener("keydown", onKeyDown);
    };
  }, [expanded, images.length]);

  const closeModal = () => {
    setExpanded(false);
    setZoomed(false);
    requestAnimationFrame(() => expandBtnRef.current?.focus());
  };

  return (
    <div className="space-y-3">
      {fallbackNotice ? (
        <div
          role="note"
          className="rounded-lg border border-warning-border bg-warning-surface px-4 py-2.5 text-xs font-medium text-warning-foreground"
        >
          {fallbackNotice}
        </div>
      ) : null}

      <div
        className="relative aspect-[4/3] w-full overflow-hidden rounded-xl border border-border bg-secondary/60 shadow-[var(--shadow-subtle)]"
        onTouchStart={(e) => {
          touchStartXRef.current = e.touches[0]?.clientX ?? null;
        }}
        onTouchEnd={(e) => {
          const start = touchStartXRef.current;
          const end = e.changedTouches[0]?.clientX ?? null;
          touchStartXRef.current = null;
          if (start === null || end === null) return;
          const dx = end - start;
          if (Math.abs(dx) >= 48) {
            step(dx < 0 ? 1 : -1);
          }
        }}
      >
        <CatalogueSignedImage
          src={active?.detail_url ?? active?.card_url ?? active?.full_url ?? null}
          alt={active?.alt_text ?? productName}
          width={active?.width}
          height={active?.height}
          placeholderLabel="No approved photograph available"
          className={`transition-transform duration-200 ${zoomed ? "scale-125 cursor-zoom-out" : ""}`}
        />

        {images.length > 1 ? (
          <>
            <button
              type="button"
              onClick={() => step(-1)}
              aria-label="Previous product image"
              className="absolute top-1/2 left-3 -translate-y-1/2 rounded-full border border-border bg-surface/90 px-3 py-2 text-sm font-medium text-foreground shadow-[var(--shadow-subtle)] hover:bg-surface focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring"
            >
              ‹
            </button>
            <button
              type="button"
              onClick={() => step(1)}
              aria-label="Next product image"
              className="absolute top-1/2 right-3 -translate-y-1/2 rounded-full border border-border bg-surface/90 px-3 py-2 text-sm font-medium text-foreground shadow-[var(--shadow-subtle)] hover:bg-surface focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring"
            >
              ›
            </button>
          </>
        ) : null}

        {active ? (
          <div className="absolute right-3 bottom-3 flex gap-2">
            <Button
              variant="secondary"
              size="sm"
              onClick={() => setZoomed((z) => !z)}
              aria-pressed={zoomed}
              className="rounded-[4px] bg-surface/90"
            >
              {zoomed ? "Reset Zoom" : "Zoom"}
            </Button>
            <button
              ref={expandBtnRef}
              type="button"
              onClick={() => setExpanded(true)}
              className={buttonVariants({
                variant: "secondary",
                size: "sm",
                className: "rounded-[4px] bg-surface/90",
              })}
            >
              Fullscreen
            </button>
          </div>
        ) : null}
      </div>

      {images.length > 1 ? (
        <div
          className="flex gap-2 overflow-x-auto pb-1"
          role="list"
          aria-label="Product image thumbnails"
        >
          {images.map((img, idx) => (
            <button
              key={img.id ?? idx}
              type="button"
              onClick={() => {
                setZoomed(false);
                setActiveIndex(idx);
              }}
              aria-label={`View image ${idx + 1} of ${images.length}: ${img.alt_text}`}
              aria-current={idx === safeIndex ? "true" : undefined}
              className={`h-16 w-20 shrink-0 overflow-hidden rounded-lg border transition-colors focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring ${
                idx === safeIndex
                  ? "border-primary ring-1 ring-primary"
                  : "border-border hover:border-border-strong"
              }`}
            >
              <CatalogueSignedImage
                src={img.thumbnail_url ?? img.card_url ?? img.full_url}
                alt={img.alt_text}
                placeholderLabel="Photo"
              />
            </button>
          ))}
        </div>
      ) : null}

      {expanded && active ? (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-foreground/80 p-4 backdrop-blur-sm"
          onClick={(e) => {
            if (e.target === e.currentTarget) closeModal();
          }}
        >
          <div
            ref={dialogRef}
            role="dialog"
            aria-modal="true"
            aria-label={`${productName} fullscreen image viewer`}
            className="relative flex max-h-[92vh] w-full max-w-5xl flex-col gap-3 rounded-2xl border border-border bg-surface p-4 shadow-[var(--shadow-elevated)]"
          >
            <div className="flex items-center justify-between gap-4">
              <p className="type-body-sm truncate text-foreground">
                {active.alt_text} ({safeIndex + 1} / {images.length})
              </p>
              <button
                ref={closeBtnRef}
                type="button"
                onClick={closeModal}
                className={buttonVariants({
                  variant: "outline",
                  size: "sm",
                  className: "rounded-[4px]",
                })}
              >
                Close
              </button>
            </div>
            <div className="relative h-[70vh] w-full overflow-hidden rounded-xl bg-secondary/50">
              <CatalogueSignedImage
                src={active.full_url}
                alt={active.alt_text}
                fit="contain"
                placeholderLabel="Image unavailable"
              />
            </div>
            {images.length > 1 ? (
              <div className="flex justify-center gap-3">
                <Button variant="outline" size="sm" onClick={() => step(-1)}>
                  Previous
                </Button>
                <Button variant="outline" size="sm" onClick={() => step(1)}>
                  Next
                </Button>
              </div>
            ) : null}
          </div>
        </div>
      ) : null}
    </div>
  );
}
