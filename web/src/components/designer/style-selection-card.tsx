"use client";

import Image from "next/image";
import type { KeyboardEvent } from "react";
import { Badge } from "@/components/ui";
import { cn } from "@/lib/cn";
import type { DesignerStyleOption } from "@/types/designer";

export interface StyleSelectionCardProps {
  readonly style: DesignerStyleOption;
  readonly selected: boolean;
  readonly tabIndex: number;
  readonly disabled: boolean;
  readonly onSelect: () => void;
  readonly onKeyDown: (event: KeyboardEvent<HTMLButtonElement>) => void;
  readonly buttonRef?: (element: HTMLButtonElement | null) => void;
}

/**
 * Keyboard-accessible interior style card with non-color selection state (ring + label + check).
 */
export function StyleSelectionCard({
  style,
  selected,
  tabIndex,
  disabled,
  onSelect,
  onKeyDown,
  buttonRef,
}: StyleSelectionCardProps) {
  return (
    <button
      ref={buttonRef}
      type="button"
      role="radio"
      aria-checked={selected}
      tabIndex={tabIndex}
      disabled={disabled}
      onClick={onSelect}
      onKeyDown={onKeyDown}
      className={cn(
        "group flex flex-col overflow-hidden rounded-xl border text-left transition-colors",
        "focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring",
        "disabled:cursor-not-allowed disabled:opacity-60",
        selected
          ? "border-primary bg-secondary/75 ring-2 ring-primary/40"
          : "border-border bg-surface hover:border-border-strong hover:bg-secondary/35",
      )}
    >
      <div className="relative aspect-[16/10] w-full overflow-hidden border-b border-border bg-secondary/70">
        {style.previewImageSrc ? (
          <Image
            src={style.previewImageSrc}
            alt={`${style.name} interior style preview`}
            fill
            sizes="(max-width: 640px) 100vw, (max-width: 1024px) 50vw, 240px"
            className="object-cover transition-transform duration-300 group-hover:scale-[1.02]"
          />
        ) : (
          <div className="flex h-full w-full flex-col justify-between bg-secondary/80 p-3">
            <span className="type-caption font-medium text-muted-foreground">
              {style.category}
            </span>
            <span className="font-serif text-base font-medium text-foreground">
              {style.name}
            </span>
          </div>
        )}

        {selected ? (
          <span className="absolute right-2 top-2 inline-flex items-center gap-1 rounded-full bg-primary px-2.5 py-0.5 font-sans text-[11px] font-semibold text-primary-foreground shadow-[var(--shadow-subtle)]">
            <svg
              width="12"
              height="12"
              viewBox="0 0 16 16"
              fill="none"
              aria-hidden="true"
            >
              <path
                d="M3.5 8.5L6.5 11.5L12.5 5"
                stroke="currentColor"
                strokeWidth="2"
                strokeLinecap="round"
                strokeLinejoin="round"
              />
            </svg>
            Selected
          </span>
        ) : null}
      </div>

      <div className="flex flex-1 flex-col gap-1.5 p-3.5">
        <div className="flex flex-wrap items-center justify-between gap-1.5">
          <span className="font-serif text-base font-medium leading-snug text-foreground">
            {style.name}
          </span>
          <Badge variant="neutral" className="text-[11px]">
            {style.category}
          </Badge>
        </div>
        <p className="type-caption line-clamp-2 text-muted-foreground">
          {style.description}
        </p>
      </div>
    </button>
  );
}
