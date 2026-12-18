"use client";

import { ComparisonDivider } from "@/components/designer/comparison/comparison-divider";
import type { UseComparisonPositionResult } from "@/components/designer/comparison/use-comparison-position";
import { Button } from "@/components/ui";
import { cn } from "@/lib/cn";

export interface PrivateBeforeAfterSliderProps {
  readonly beforeSrc: string;
  readonly afterSrc: string;
  readonly beforeAlt: string;
  readonly afterAlt: string;
  readonly containerAspectRatio: string;
  readonly controller: UseComparisonPositionResult;
  readonly onBeforeError: () => void;
  readonly onAfterError: () => void;
  readonly beforeLabel?: string;
  readonly afterLabel?: string;
  readonly className?: string;
}

/**
 * Private-image Before & After comparison slider built strictly with native <img>,
 * CSS clip-path driven by `--comparison-pos`, Pointer Capture, and a native <input type="range">.
 * Never routes private signed URLs through Next.js /_next/image shared optimization caches.
 */
export function PrivateBeforeAfterSlider({
  beforeSrc,
  afterSrc,
  beforeAlt,
  afterAlt,
  containerAspectRatio,
  controller,
  onBeforeError,
  onAfterError,
  beforeLabel = "Before (Original)",
  afterLabel = "After (Generated)",
  className,
}: PrivateBeforeAfterSliderProps) {
  const {
    position,
    isDragging,
    viewportRef,
    setPosition,
    resetPosition,
    handlePointerDown,
    handlePointerMove,
    handlePointerUpOrCancel,
    handleLostPointerCapture,
    handleKeyDown,
  } = controller;

  const rounded = Math.round(position);

  return (
    <div className={cn("space-y-3", className)}>
      <div
        ref={viewportRef}
        onPointerDown={handlePointerDown}
        onPointerMove={handlePointerMove}
        onPointerUp={handlePointerUpOrCancel}
        onPointerCancel={handlePointerUpOrCancel}
        onLostPointerCapture={handleLostPointerCapture}
        style={
          {
            aspectRatio: containerAspectRatio,
            "--comparison-pos": `${position}%`,
          } as React.CSSProperties
        }
        className={cn(
          "relative max-h-[70dvh] w-full select-none overflow-hidden rounded-2xl border border-border bg-secondary/60 shadow-[var(--shadow-subtle)]",
          isDragging ? "cursor-grabbing touch-none" : "cursor-ew-resize touch-pan-y",
        )}
      >
        {/* Base generated image (object-contain avoids silent cropping or stretching) */}
        {/* eslint-disable-next-line @next/next/no-img-element */}
        <img
          src={afterSrc}
          alt={afterAlt}
          draggable={false}
          referrerPolicy="no-referrer"
          decoding="async"
          onError={onAfterError}
          className="pointer-events-none absolute inset-0 h-full w-full object-contain"
        />

        {/* Clipped original source layer */}
        <div
          aria-hidden="true"
          className="pointer-events-none absolute inset-0"
          style={{
            clipPath: "inset(0 calc(100% - var(--comparison-pos, 50%)) 0 0)",
          }}
        >
          {/* eslint-disable-next-line @next/next/no-img-element */}
          <img
            src={beforeSrc}
            alt={beforeAlt}
            draggable={false}
            referrerPolicy="no-referrer"
            decoding="async"
            onError={onBeforeError}
            className="h-full w-full object-contain"
          />
        </div>

        {/* Non-obscuring labels */}
        <span className="pointer-events-none absolute top-3 left-3 z-10 rounded-full border border-border bg-surface/95 px-2.5 py-1 font-sans text-[11px] font-semibold tracking-[0.03em] text-foreground shadow-[var(--shadow-subtle)] sm:text-xs">
          {beforeLabel}
        </span>
        <span className="pointer-events-none absolute top-3 right-3 z-10 rounded-full border border-primary bg-primary/95 px-2.5 py-1 font-sans text-[11px] font-semibold tracking-[0.03em] text-primary-foreground shadow-[var(--shadow-subtle)] sm:text-xs">
          {afterLabel}
        </span>

        <ComparisonDivider isDragging={isDragging} />
      </div>

      {/* Native accessible range slider & reset control */}
      <div className="flex flex-col gap-2 rounded-xl border border-border bg-secondary/35 px-3.5 py-2.5 sm:flex-row sm:items-center sm:gap-4">
        <label
          htmlFor="comparison-range-slider"
          className="shrink-0 font-sans text-xs font-medium text-foreground"
        >
          Comparison divider
        </label>

        <input
          id="comparison-range-slider"
          type="range"
          min={0}
          max={100}
          step={1}
          value={rounded}
          aria-label="Comparison divider position showing percentage of original room photograph"
          aria-valuetext={`${rounded}% original photograph, ${100 - rounded}% generated design`}
          onChange={(event) => setPosition(Number(event.target.value))}
          onKeyDown={handleKeyDown}
          className="min-h-8 flex-1 cursor-pointer accent-primary focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring"
        />

        <div className="flex items-center justify-between gap-2 sm:justify-end">
          <span className="type-caption tabular-nums text-muted-foreground">
            {rounded}% / {100 - rounded}%
          </span>
          <Button
            variant="ghost"
            size="sm"
            onClick={resetPosition}
            disabled={rounded === 50}
          >
            Reset to 50%
          </Button>
        </div>
      </div>

      <p className="type-caption text-muted-foreground">
        Drag across the image or use Left/Right Arrow keys (Shift + Arrow for
        10% steps, Home/End for full view). Visual overlay does not guarantee
        pixel-perfect registration.
      </p>
    </div>
  );
}
