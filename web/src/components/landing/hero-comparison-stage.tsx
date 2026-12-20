"use client";

import Image from "next/image";
import {
  useCallback,
  useEffect,
  useRef,
  useState,
  type KeyboardEvent,
  type PointerEvent,
  type ReactNode,
} from "react";
import { cn } from "@/lib/cn";

export interface HeroComparisonStageProps {
  readonly beforeSrc: string;
  readonly afterSrc: string;
  readonly beforeAlt: string;
  readonly afterAlt: string;
  readonly defaultPosition?: number;
  readonly children?: ReactNode;
}

function clampPercentage(value: number): number {
  return Math.min(100, Math.max(0, value));
}

/**
 * Full-bleed interactive architectural before/after hero canvas.
 * Updates divider geometry directly via DOM/CSS custom property for lag-free dragging
 * and performs a subtle one-time entrance glide on mount (disabled under reduced motion).
 */
export function HeroComparisonStage({
  beforeSrc,
  afterSrc,
  beforeAlt,
  afterAlt,
  defaultPosition = 37,
  children,
}: HeroComparisonStageProps) {
  const stageRef = useRef<HTMLDivElement>(null);
  const posRef = useRef<number>(52);
  const isDraggingRef = useRef(false);
  const hasInteractedRef = useRef(false);
  const glideRafRef = useRef<number | null>(null);

  const [isDragging, setIsDragging] = useState(false);
  const [hasInteracted, setHasInteracted] = useState(false);
  const [ariaValue, setAriaValue] = useState(defaultPosition);

  const writeSplitDom = useCallback((pct: number) => {
    const clamped = clampPercentage(pct);
    posRef.current = clamped;
    const node = stageRef.current;
    if (node) {
      node.style.setProperty("--hero-split", `${clamped}%`);
      node.dataset.beforeHidden = clamped < 12 ? "true" : "false";
      node.dataset.afterHidden = clamped > 88 ? "true" : "false";
    }
    return clamped;
  }, []);

  const applySplit = useCallback(
    (pct: number, syncAria = false) => {
      const clamped = writeSplitDom(pct);
      if (syncAria) {
        setAriaValue(Math.round(clamped));
      }
    },
    [writeSplitDom],
  );

  const stopGlide = useCallback(() => {
    if (glideRafRef.current !== null) {
      window.cancelAnimationFrame(glideRafRef.current);
      glideRafRef.current = null;
    }
  }, []);

  const markInteracted = useCallback(() => {
    stopGlide();
    if (!hasInteractedRef.current) {
      hasInteractedRef.current = true;
      setHasInteracted(true);
    }
  }, [stopGlide]);

  useEffect(() => {
    const prefersReduced =
      window.matchMedia?.("(prefers-reduced-motion: reduce)").matches ?? false;

    if (prefersReduced) {
      writeSplitDom(defaultPosition);
      return undefined;
    }

    const startPct = 52;
    const endPct = clampPercentage(defaultPosition);
    const duration = 1100;
    let startTime = 0;

    writeSplitDom(startPct);

    const tick = (now: number) => {
      if (hasInteractedRef.current) {
        return;
      }
      if (startTime === 0) {
        startTime = now;
      }
      const elapsed = now - startTime;
      const t = Math.min(1, elapsed / duration);
      // Cubic-out architectural settle
      const eased = 1 - Math.pow(1 - t, 3);
      writeSplitDom(startPct + (endPct - startPct) * eased);

      if (t < 1) {
        glideRafRef.current = window.requestAnimationFrame(tick);
      } else {
        glideRafRef.current = null;
        setAriaValue(Math.round(writeSplitDom(endPct)));
      }
    };

    const startTimer = window.setTimeout(() => {
      if (!hasInteractedRef.current) {
        glideRafRef.current = window.requestAnimationFrame(tick);
      }
    }, 320);

    return () => {
      window.clearTimeout(startTimer);
      stopGlide();
    };
  }, [defaultPosition, stopGlide, writeSplitDom]);

  const updateFromClientX = (clientX: number) => {
    const stage = stageRef.current;
    if (!stage) {
      return;
    }
    const rect = stage.getBoundingClientRect();
    if (rect.width <= 0) {
      return;
    }
    const pct = ((clientX - rect.left) / rect.width) * 100;
    applySplit(Math.round(clampPercentage(pct) * 10) / 10, false);
  };

  const handlePointerDown = (event: PointerEvent<HTMLDivElement>) => {
    if (event.button !== 0 && event.pointerType === "mouse") {
      return;
    }
    // Allow interactive buttons/links inside overlay to handle their own clicks cleanly
    if (
      event.target instanceof Element &&
      event.target.closest("a, button")
    ) {
      return;
    }
    markInteracted();
    event.currentTarget.setPointerCapture(event.pointerId);
    isDraggingRef.current = true;
    setIsDragging(true);
    updateFromClientX(event.clientX);
  };

  const handlePointerMove = (event: PointerEvent<HTMLDivElement>) => {
    if (!isDraggingRef.current) {
      return;
    }
    updateFromClientX(event.clientX);
  };

  const handlePointerUp = (event: PointerEvent<HTMLDivElement>) => {
    if (!isDraggingRef.current) {
      return;
    }
    if (event.currentTarget.hasPointerCapture(event.pointerId)) {
      event.currentTarget.releasePointerCapture(event.pointerId);
    }
    isDraggingRef.current = false;
    setIsDragging(false);
    setAriaValue(Math.round(posRef.current));
  };

  const handleSliderKeyDown = (event: KeyboardEvent<HTMLDivElement>) => {
    const step = event.shiftKey ? 10 : 3;
    let next: number | null = null;

    switch (event.key) {
      case "ArrowLeft":
      case "ArrowDown":
        next = posRef.current - step;
        break;
      case "ArrowRight":
      case "ArrowUp":
        next = posRef.current + step;
        break;
      case "Home":
        next = 0;
        break;
      case "End":
        next = 100;
        break;
    }

    if (next !== null) {
      event.preventDefault();
      markInteracted();
      applySplit(next, true);
    }
  };

  return (
    <div
      ref={stageRef}
      onPointerDown={handlePointerDown}
      onPointerMove={handlePointerMove}
      onPointerUp={handlePointerUp}
      onPointerCancel={handlePointerUp}
      data-before-hidden="false"
      data-after-hidden="false"
      style={{ ["--hero-split" as string]: `${defaultPosition}%` }}
      className={cn(
        "group relative aspect-[4/3] w-full touch-none select-none overflow-hidden bg-[#1e211d]",
        "md:aspect-auto md:h-[min(calc(100svh-64px),600px)] md:min-h-[460px]",
        "lg:h-[min(calc(100svh-72px),840px)] lg:min-h-[580px]",
        isDragging ? "cursor-grabbing" : "cursor-ew-resize",
      )}
    >
      {/* Redesigned After room (base full-bleed layer) */}
      <Image
        src={afterSrc}
        alt={afterAlt}
        fill
        priority
        quality={90}
        sizes="100vw"
        draggable={false}
        className="pointer-events-none object-cover object-[50%_58%]"
      />

      {/* Original Before room clipped cleanly to the split axis */}
      <div
        className="pointer-events-none absolute inset-0"
        style={{ clipPath: "inset(0 calc(100% - var(--hero-split)) 0 0)" }}
      >
        <Image
          src={beforeSrc}
          alt={beforeAlt}
          fill
          priority
          quality={90}
          sizes="100vw"
          draggable={false}
          className="object-cover object-[50%_58%]"
        />
      </div>

      {/* Subtle top-edge legibility wash for corner micro-labels only */}
      <div
        aria-hidden="true"
        className="pointer-events-none absolute inset-x-0 top-0 h-20 bg-gradient-to-b from-[#161815]/32 to-transparent"
      />

      {/* Minimal architectural corner labels (fade when divider nears edge) */}
      <div
        aria-hidden="true"
        className="pointer-events-none absolute top-4 left-4 z-10 inline-flex items-center gap-2 rounded-[2px] bg-[#161815]/50 px-2.5 py-1 font-sans text-[10px] font-semibold tracking-[0.16em] text-[#f8f6f0] uppercase backdrop-blur-sm transition-opacity duration-200 group-data-[before-hidden=true]:opacity-0 sm:top-5 sm:left-6 lg:top-6 lg:left-8"
      >
        <span className="h-1.5 w-1.5 rounded-full bg-[#f8f6f0]/70" />
        Before
      </div>

      <div
        aria-hidden="true"
        className="pointer-events-none absolute top-4 right-4 z-10 inline-flex items-center gap-2 rounded-[2px] bg-[#161815]/50 px-2.5 py-1 font-sans text-[10px] font-semibold tracking-[0.16em] text-[#f8f6f0] uppercase backdrop-blur-sm transition-opacity duration-200 group-data-[after-hidden=true]:opacity-0 sm:top-5 sm:right-6 lg:top-6 lg:right-8"
      >
        <span className="h-1.5 w-1.5 rounded-full bg-[#c58b70]" />
        After
      </div>

      {/* Razor-thin vertical reveal rule */}
      <div
        aria-hidden="true"
        className="pointer-events-none absolute inset-y-0 z-10 w-px -translate-x-1/2 bg-[#f8f6f0]/92 shadow-[0_0_0_1px_rgba(22,24,21,0.18)]"
        style={{ left: "var(--hero-split)" }}
      />

      {/* Keyboard-accessible architectural drag handle (positioned cleanly above bottom scrim) */}
      <div
        role="slider"
        tabIndex={0}
        aria-label="Before and after living room transformation comparison"
        aria-valuemin={0}
        aria-valuemax={100}
        aria-valuenow={ariaValue}
        aria-valuetext={`${ariaValue}% original room, ${100 - ariaValue}% redesigned room`}
        onKeyDown={handleSliderKeyDown}
        style={{ left: "var(--hero-split)" }}
        className={cn(
          "absolute top-1/2 z-30 flex h-11 w-11 -translate-x-1/2 -translate-y-1/2 items-center justify-center rounded-full border border-[#161815]/15 bg-[#f8f6f0]/94 text-[#1c1f1b] shadow-[0_12px_32px_-8px_rgba(22,24,21,0.45)] backdrop-blur-md transition-transform duration-200 md:top-[44%] md:h-12 md:w-12",
          isDragging ? "scale-95" : "hover:scale-105",
          "focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#f8f6f0]",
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

        {!hasInteracted ? (
          <span
            aria-hidden="true"
            className="pointer-events-none absolute top-full mt-2.5 hidden rounded-[2px] bg-[#161815]/58 px-2.5 py-1 whitespace-nowrap font-sans text-[10px] font-medium tracking-[0.14em] text-[#f8f6f0] uppercase backdrop-blur-sm transition-opacity duration-300 md:inline-block"
          >
            Drag to compare
          </span>
        ) : null}
      </div>

      {/* Bottom warm-charcoal editorial scrim & overlaid masthead (md+ only) */}
      {children}
    </div>
  );
}
