"use client";

import { useCallback, useEffect, useRef, useState, type KeyboardEvent, type PointerEvent } from "react";
import {
  clampComparisonPosition,
  computePositionFromClientX,
  DEFAULT_COMPARISON_POSITION,
  stepComparisonPosition,
} from "@/lib/designer/comparison";

export interface UseComparisonPositionResult {
  readonly position: number;
  readonly isDragging: boolean;
  readonly viewportRef: React.RefObject<HTMLDivElement | null>;
  readonly setPosition: (next: number) => void;
  readonly resetPosition: () => void;
  readonly handlePointerDown: (event: PointerEvent<HTMLDivElement>) => void;
  readonly handlePointerMove: (event: PointerEvent<HTMLDivElement>) => void;
  readonly handlePointerUpOrCancel: (event: PointerEvent<HTMLDivElement>) => void;
  readonly handleLostPointerCapture: () => void;
  readonly handleKeyDown: (event: KeyboardEvent<HTMLInputElement>) => void;
}

/**
 * Manages normalized [0..100] divider position with native Pointer Capture,
 * direct CSS custom property updates during active dragging (avoiding unnecessary image rerenders),
 * lost-capture/cancel/unmount cleanup, and keyboard stepping support.
 */
export function useComparisonPosition(
  initialPosition = DEFAULT_COMPARISON_POSITION,
): UseComparisonPositionResult {
  const [position, setPositionState] = useState<number>(() =>
    clampComparisonPosition(initialPosition),
  );
  const [isDragging, setIsDragging] = useState(false);

  const viewportRef = useRef<HTMLDivElement | null>(null);
  const activePointerIdRef = useRef<number | null>(null);
  const latestPosRef = useRef<number>(clampComparisonPosition(initialPosition));

  const applyCssVar = useCallback((pct: number) => {
    latestPosRef.current = pct;
    const node = viewportRef.current;
    if (node) {
      node.style.setProperty("--comparison-pos", `${pct}%`);
    }
  }, []);

  useEffect(() => {
    applyCssVar(position);
  }, [applyCssVar, position]);

  // Clean up pointer capture tracking on unmount.
  useEffect(() => {
    return () => {
      activePointerIdRef.current = null;
    };
  }, []);

  const setPosition = useCallback(
    (next: number) => {
      const clamped = clampComparisonPosition(next);
      applyCssVar(clamped);
      setPositionState(clamped);
    },
    [applyCssVar],
  );

  const resetPosition = useCallback(() => {
    setPosition(DEFAULT_COMPARISON_POSITION);
  }, [setPosition]);

  const updateFromClientX = useCallback(
    (clientX: number, commitState: boolean) => {
      const viewport = viewportRef.current;
      if (!viewport) {
        return;
      }
      const rect = viewport.getBoundingClientRect();
      if (rect.width <= 0) {
        return;
      }
      const next = computePositionFromClientX(clientX, rect.left, rect.width);
      applyCssVar(next);
      if (commitState) {
        setPositionState(next);
      }
    },
    [applyCssVar],
  );

  const handlePointerDown = useCallback(
    (event: PointerEvent<HTMLDivElement>) => {
      if (event.pointerType === "mouse" && event.button !== 0) {
        return;
      }
      // Allow clicking interactive child controls (e.g. reset button) without hijacking.
      if (
        event.target instanceof HTMLElement &&
        event.target.closest("button")
      ) {
        return;
      }
      try {
        event.currentTarget.setPointerCapture(event.pointerId);
      } catch {
        // Ignore synthetic environments lacking pointer capture support.
      }
      activePointerIdRef.current = event.pointerId;
      setIsDragging(true);
      updateFromClientX(event.clientX, false);
    },
    [updateFromClientX],
  );

  const handlePointerMove = useCallback(
    (event: PointerEvent<HTMLDivElement>) => {
      if (activePointerIdRef.current !== event.pointerId) {
        return;
      }
      updateFromClientX(event.clientX, false);
    },
    [updateFromClientX],
  );

  const finishDrag = useCallback((element?: HTMLElement, pointerId?: number) => {
    if (
      element &&
      pointerId !== undefined &&
      typeof element.hasPointerCapture === "function"
    ) {
      try {
        if (element.hasPointerCapture(pointerId)) {
          element.releasePointerCapture(pointerId);
        }
      } catch {
        // Ignore already-released pointer captures cleanly.
      }
    }
    activePointerIdRef.current = null;
    setIsDragging(false);
    setPositionState(latestPosRef.current);
  }, []);

  const handlePointerUpOrCancel = useCallback(
    (event: PointerEvent<HTMLDivElement>) => {
      if (activePointerIdRef.current !== event.pointerId) {
        return;
      }
      finishDrag(event.currentTarget, event.pointerId);
    },
    [finishDrag],
  );

  const handleLostPointerCapture = useCallback(() => {
    if (activePointerIdRef.current !== null) {
      finishDrag();
    }
  }, [finishDrag]);

  const handleKeyDown = useCallback(
    (event: KeyboardEvent<HTMLInputElement>) => {
      const next = stepComparisonPosition(
        latestPosRef.current,
        event.key,
        event.shiftKey,
      );
      if (next === null) {
        return;
      }
      event.preventDefault();
      setPosition(next);
    },
    [setPosition],
  );

  return {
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
  };
}
