"use client";

import Link from "next/link";
import { useEffect, useRef, type RefObject } from "react";
import { RuumivoWordmark } from "@/components/brand/ruumivo-wordmark";
import { CloseIcon } from "@/components/dashboard/dashboard-icons";
import { DashboardNavList } from "@/components/dashboard/dashboard-nav-list";

export interface MobileAppNavigationProps {
  readonly open: boolean;
  readonly onClose: () => void;
  readonly returnFocusRef: RefObject<HTMLButtonElement | null>;
}

/**
 * Accessible slide-over workspace navigation drawer for mobile and tablet viewports.
 * Unmounted when closed so off-screen elements never enter keyboard tab order.
 */
export function MobileAppNavigation({
  open,
  onClose,
  returnFocusRef,
}: MobileAppNavigationProps) {
  const closeButtonRef = useRef<HTMLButtonElement>(null);

  useEffect(() => {
    if (!open) {
      return;
    }

    const previousOverflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    closeButtonRef.current?.focus();

    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        onClose();
        returnFocusRef.current?.focus();
      }
    };

    document.addEventListener("keydown", handleKeyDown);
    return () => {
      document.body.style.overflow = previousOverflow;
      document.removeEventListener("keydown", handleKeyDown);
    };
  }, [open, onClose, returnFocusRef]);

  if (!open) {
    return null;
  }

  return (
    <div
      className="fixed inset-0 z-50 lg:hidden"
      role="dialog"
      aria-modal="true"
      aria-label="Workspace navigation"
    >
      <div
        aria-hidden="true"
        onClick={() => {
          onClose();
          returnFocusRef.current?.focus();
        }}
        className="fixed inset-0 bg-foreground/35 backdrop-blur-[1px]"
      />

      <div className="relative z-10 flex h-full w-[min(86vw,300px)] flex-col overflow-y-auto border-r border-border bg-surface px-4 py-5 shadow-[var(--shadow-elevated)]">
        <div className="mb-6 flex items-center justify-between gap-2">
          <Link
            href="/"
            onClick={onClose}
            aria-label="Ruumivo public homepage"
            className="inline-flex flex-col gap-0.5 rounded-md focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring"
          >
            <RuumivoWordmark size="sm" />
            <span className="type-caption text-muted-foreground">
              Design Workspace
            </span>
          </Link>

          <button
            ref={closeButtonRef}
            type="button"
            onClick={() => {
              onClose();
              returnFocusRef.current?.focus();
            }}
            aria-label="Close workspace navigation"
            className="inline-flex min-h-11 min-w-11 items-center justify-center rounded-lg border border-border bg-background text-foreground transition-colors hover:bg-secondary/70 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring"
          >
            <CloseIcon />
          </button>
        </div>

        <DashboardNavList onNavigate={onClose} />
      </div>
    </div>
  );
}
