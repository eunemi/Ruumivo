"use client";

import { useEffect, useRef, useState, type ReactNode, type RefObject } from "react";
import { ComparisonModeSelector } from "@/components/designer/comparison/comparison-mode-selector";
import { Button, buttonVariants } from "@/components/ui";
import type { ComparisonMode } from "@/types/comparison";

export interface ExpandedComparisonDialogProps {
  readonly open: boolean;
  readonly title: string;
  readonly activeMode: ComparisonMode;
  readonly sourceAvailable: boolean;
  readonly overlaySupported: boolean;
  readonly returnFocusRef: RefObject<HTMLButtonElement | null>;
  readonly onChangeMode: (mode: ComparisonMode) => void;
  readonly onClose: () => void;
  readonly children: ReactNode;
}

/**
 * Accessible expanded viewing dialog with Escape close, focus restoration, mobile safe-area
 * framing, and progressive browser Fullscreen API support when available.
 */
export function ExpandedComparisonDialog({
  open,
  title,
  activeMode,
  sourceAvailable,
  overlaySupported,
  returnFocusRef,
  onChangeMode,
  onClose,
  children,
}: ExpandedComparisonDialogProps) {
  const dialogRef = useRef<HTMLDivElement>(null);
  const closeButtonRef = useRef<HTMLButtonElement>(null);
  const [canUseNativeFullscreen, setCanUseNativeFullscreen] = useState(false);
  const [isNativeFullscreen, setIsNativeFullscreen] = useState(false);

  useEffect(() => {
    if (!open) {
      return;
    }

    const trigger = returnFocusRef.current;
    closeButtonRef.current?.focus();

    let cancelled = false;
    queueMicrotask(() => {
      if (!cancelled && typeof document !== "undefined") {
        setCanUseNativeFullscreen(Boolean(document.fullscreenEnabled));
        setIsNativeFullscreen(Boolean(document.fullscreenElement));
      }
    });

    const handleFullscreenChange = () => {
      setIsNativeFullscreen(Boolean(document.fullscreenElement));
    };

    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        if (document.fullscreenElement) {
          void document.exitFullscreen().catch(() => {});
        }
        onClose();
        trigger?.focus();
        return;
      }
      if (event.key === "Tab" && dialogRef.current) {
        const focusable = Array.from(
          dialogRef.current.querySelectorAll<HTMLElement>(
            'button:not([disabled]), [href], input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])',
          ),
        );
        if (focusable.length === 0) {
          event.preventDefault();
          return;
        }
        const first = focusable[0]!;
        const last = focusable[focusable.length - 1]!;
        const active = document.activeElement;
        if (event.shiftKey && (active === first || !dialogRef.current.contains(active))) {
          event.preventDefault();
          last.focus();
        } else if (!event.shiftKey && active === last) {
          event.preventDefault();
          first.focus();
        }
      }
    };

    document.addEventListener("fullscreenchange", handleFullscreenChange);
    window.addEventListener("keydown", handleKeyDown);
    return () => {
      cancelled = true;
      document.removeEventListener("fullscreenchange", handleFullscreenChange);
      window.removeEventListener("keydown", handleKeyDown);
    };
  }, [onClose, open, returnFocusRef]);

  if (!open) {
    return null;
  }

  const handleClose = () => {
    if (typeof document !== "undefined" && document.fullscreenElement) {
      void document.exitFullscreen().catch(() => {});
    }
    onClose();
    returnFocusRef.current?.focus();
  };

  const handleToggleFullscreen = async () => {
    const node = dialogRef.current;
    if (!node || typeof document === "undefined") {
      return;
    }
    try {
      if (document.fullscreenElement) {
        await document.exitFullscreen();
      } else if (typeof node.requestFullscreen === "function") {
        await node.requestFullscreen();
      }
    } catch {
      // Remain cleanly inside expanded dialog fallback if browser declines fullscreen.
    }
  };

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-foreground/65 p-3 sm:p-6"
      role="presentation"
    >
      <div
        ref={dialogRef}
        role="dialog"
        aria-modal="true"
        aria-labelledby="expanded-comparison-title"
        className="flex max-h-[calc(100dvh-1.5rem)] w-full max-w-6xl flex-col gap-4 overflow-y-auto rounded-2xl border border-border bg-surface p-4 shadow-[var(--shadow-elevated)] sm:max-h-[calc(100dvh-3rem)] sm:p-6"
      >
        <div className="flex flex-col justify-between gap-3 border-b border-border pb-3 sm:flex-row sm:items-center">
          <h3
            id="expanded-comparison-title"
            className="type-h4 text-foreground"
          >
            {title}
          </h3>

          <div className="flex flex-wrap items-center gap-2">
            {canUseNativeFullscreen ? (
              <Button
                variant="outline"
                size="sm"
                onClick={() => void handleToggleFullscreen()}
              >
                {isNativeFullscreen ? "Exit Fullscreen" : "Fullscreen"}
              </Button>
            ) : null}
            <button
              ref={closeButtonRef}
              type="button"
              onClick={handleClose}
              className={buttonVariants({ variant: "secondary", size: "sm" })}
            >
              Close
            </button>
          </div>
        </div>

        <ComparisonModeSelector
          activeMode={activeMode}
          sourceAvailable={sourceAvailable}
          overlaySupported={overlaySupported}
          onChangeMode={onChangeMode}
        />

        <div className="min-w-0 flex-1">{children}</div>
      </div>
    </div>
  );
}
