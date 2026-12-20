"use client";

import Image from "next/image";
import {
  useRef,
  useState,
  type KeyboardEvent,
  type PointerEvent,
} from "react";
import { cn } from "@/lib/cn";

export interface BeforeAfterSliderProps {
  readonly beforeSrc: string;
  readonly afterSrc: string;
  readonly beforeAlt: string;
  readonly afterAlt: string;
  readonly beforeLabel?: string;
  readonly afterLabel?: string;
  readonly defaultPosition?: number;
  readonly ariaLabel?: string;
  readonly priority?: boolean;
  readonly className?: string;
}

function clampPercentage(value: number): number {
  return Math.min(100, Math.max(0, value));
}

/**
 * Interactive architectural before-and-after plate slider with pointer, touch, and keyboard support.
 */
export function BeforeAfterSlider({
  beforeSrc,
  afterSrc,
  beforeAlt,
  afterAlt,
  beforeLabel = "Before",
  afterLabel = "After",
  defaultPosition = 50,
  ariaLabel = "Before and after room transformation comparison",
  priority = false,
  className,
}: BeforeAfterSliderProps) {
  const [position, setPosition] = useState<number>(() =>
    clampPercentage(defaultPosition),
  );
  const [isDragging, setIsDragging] = useState(false);
  const containerRef = useRef<HTMLDivElement>(null);

  const updateFromClientX = (clientX: number) => {
    const container = containerRef.current;
    if (!container) {
      return;
    }

    const rect = container.getBoundingClientRect();
    if (rect.width <= 0) {
      return;
    }

    const nextPercentage = ((clientX - rect.left) / rect.width) * 100;
    setPosition(Math.round(clampPercentage(nextPercentage) * 10) / 10);
  };

  const handlePointerDown = (event: PointerEvent<HTMLDivElement>) => {
    if (event.button !== 0 && event.pointerType === "mouse") {
      return;
    }
    event.currentTarget.setPointerCapture(event.pointerId);
    setIsDragging(true);
    updateFromClientX(event.clientX);
  };

  const handlePointerMove = (event: PointerEvent<HTMLDivElement>) => {
    if (!isDragging) {
      return;
    }
    updateFromClientX(event.clientX);
  };

  const handlePointerUp = (event: PointerEvent<HTMLDivElement>) => {
    if (!isDragging) {
      return;
    }
    if (event.currentTarget.hasPointerCapture(event.pointerId)) {
      event.currentTarget.releasePointerCapture(event.pointerId);
    }
    setIsDragging(false);
  };

  const handleSliderKeyDown = (event: KeyboardEvent<HTMLDivElement>) => {
    const step = event.shiftKey ? 10 : 2;

    switch (event.key) {
      case "ArrowLeft":
      case "ArrowDown":
        event.preventDefault();
        setPosition((prev) => clampPercentage(prev - step));
        break;
      case "ArrowRight":
      case "ArrowUp":
        event.preventDefault();
        setPosition((prev) => clampPercentage(prev + step));
        break;
      case "Home":
        event.preventDefault();
        setPosition(0);
        break;
      case "End":
        event.preventDefault();
        setPosition(100);
        break;
    }
  };

  const roundedPosition = Math.round(position);

  return (
    <div
      ref={containerRef}
      onPointerDown={handlePointerDown}
      onPointerMove={handlePointerMove}
      onPointerUp={handlePointerUp}
      onPointerCancel={handlePointerUp}
      className={cn(
        "group relative aspect-[4/3] w-full touch-none select-none overflow-hidden rounded-[6px] border border-border bg-secondary",
        isDragging ? "cursor-grabbing" : "cursor-ew-resize",
        className,
      )}
    >
      {/* Redesigned After layer (base) */}
      <Image
        src={afterSrc}
        alt={afterAlt}
        fill
        priority={priority}
        sizes="(min-width: 1280px) 740px, (min-width: 1024px) 56vw, 100vw"
        draggable={false}
        className="pointer-events-none object-cover"
      />

      {/* Original Before layer clipped horizontally without reflow */}
      <div
        className="pointer-events-none absolute inset-0"
        style={{ clipPath: `inset(0 ${100 - position}% 0 0)` }}
      >
        <Image
          src={beforeSrc}
          alt={beforeAlt}
          fill
          priority={priority}
          sizes="(min-width: 1280px) 740px, (min-width: 1024px) 56vw, 100vw"
          draggable={false}
          className="object-cover"
        />
      </div>

      {/* Subtle architectural vignette along bottom edge for caption legibility */}
      <div
        aria-hidden="true"
        className="pointer-events-none absolute inset-x-0 bottom-0 h-20 bg-gradient-to-t from-foreground/45 via-foreground/15 to-transparent"
      />

      {/* Museum-plate corner captions */}
      <span className="pointer-events-none absolute bottom-3 left-3 z-10 inline-flex items-center gap-1.5 rounded-[3px] bg-foreground/78 px-2.5 py-1 font-sans text-[10px] font-semibold tracking-[0.14em] text-background uppercase backdrop-blur-sm sm:bottom-4 sm:left-4">
        <span className="h-1.5 w-1.5 rounded-full bg-background/70" aria-hidden="true" />
        {beforeLabel}
      </span>
      <span className="pointer-events-none absolute right-3 bottom-3 z-10 inline-flex items-center gap-1.5 rounded-[3px] bg-primary/92 px-2.5 py-1 font-sans text-[10px] font-semibold tracking-[0.14em] text-primary-foreground uppercase backdrop-blur-sm sm:right-4 sm:bottom-4">
        <span className="h-1.5 w-1.5 rounded-full bg-accent" aria-hidden="true" />
        {afterLabel}
      </span>

      {/* Razor-thin architectural divider line */}
      <div
        aria-hidden="true"
        className="pointer-events-none absolute inset-y-0 z-10 w-px -translate-x-1/2 bg-background/95 shadow-[0_0_0_1px_rgba(34,37,33,0.18)]"
        style={{ left: `${position}%` }}
      />

      {/* Tactile circular brass/ivory drag handle */}
      <div
        role="slider"
        tabIndex={0}
        aria-label={ariaLabel}
        aria-valuemin={0}
        aria-valuemax={100}
        aria-valuenow={roundedPosition}
        aria-valuetext={`${roundedPosition}% ${beforeLabel.toLowerCase()} room, ${100 - roundedPosition}% ${afterLabel.toLowerCase()} redesign`}
        onKeyDown={handleSliderKeyDown}
        style={{ left: `${position}%` }}
        className={cn(
          "absolute top-1/2 z-20 flex h-11 w-11 -translate-x-1/2 -translate-y-1/2 items-center justify-center rounded-full border border-foreground/20 bg-background/95 text-foreground shadow-[0_8px_28px_-6px_rgba(34,37,33,0.32)] backdrop-blur-md transition-transform duration-200",
          "group-hover:scale-105 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring",
        )}
      >
        <svg
          width="18"
          height="18"
          viewBox="0 0 20 20"
          fill="none"
          aria-hidden="true"
        >
          <path
            d="M7.5 6L4 10L7.5 14M12.5 6L16 10L12.5 14"
            stroke="currentColor"
            strokeWidth="1.5"
            strokeLinecap="round"
            strokeLinejoin="round"
          />
        </svg>
      </div>
    </div>
  );
}
