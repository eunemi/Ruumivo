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
 * Interactive before-and-after image comparison slider with pointer, touch, and keyboard support.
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
        "relative aspect-[4/3] w-full touch-none select-none overflow-hidden rounded-2xl border border-border bg-secondary shadow-[var(--shadow-subtle)]",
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
        sizes="(min-width: 1280px) 672px, (min-width: 1024px) 52vw, 100vw"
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
          sizes="(min-width: 1280px) 672px, (min-width: 1024px) 52vw, 100vw"
          draggable={false}
          className="object-cover"
        />
      </div>

      {/* Clear Before / After Labels */}
      <span className="pointer-events-none absolute top-3 left-3 z-10 rounded-full border border-border bg-surface px-3 py-1 font-sans text-xs font-semibold tracking-[0.04em] text-foreground uppercase shadow-[var(--shadow-subtle)] sm:top-4 sm:left-4">
        {beforeLabel}
      </span>
      <span className="pointer-events-none absolute top-3 right-3 z-10 rounded-full border border-primary bg-primary px-3 py-1 font-sans text-xs font-semibold tracking-[0.04em] text-primary-foreground uppercase shadow-[var(--shadow-subtle)] sm:top-4 sm:right-4">
        {afterLabel}
      </span>

      {/* Divider line */}
      <div
        aria-hidden="true"
        className="pointer-events-none absolute inset-y-0 z-10 w-0.5 -translate-x-1/2 bg-surface shadow-[var(--shadow-subtle)]"
        style={{ left: `${position}%` }}
      />

      {/* Keyboard-accessible circular drag handle */}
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
          "absolute top-1/2 z-20 flex h-11 w-11 -translate-x-1/2 -translate-y-1/2 items-center justify-center rounded-full border border-border-strong bg-surface text-foreground shadow-[var(--shadow-elevated)] transition-transform duration-150",
          "hover:scale-105 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring",
        )}
      >
        <svg
          width="20"
          height="20"
          viewBox="0 0 20 20"
          fill="none"
          aria-hidden="true"
        >
          <path
            d="M7.5 6L4 10L7.5 14M12.5 6L16 10L12.5 14"
            stroke="currentColor"
            strokeWidth="1.75"
            strokeLinecap="round"
            strokeLinejoin="round"
          />
        </svg>
      </div>
    </div>
  );
}
