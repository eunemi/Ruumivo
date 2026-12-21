"use client";

export interface FurnitureHotspotProps {
  readonly objectId: string;
  readonly index: number;
  readonly label: string;
  readonly hasMatches: boolean;
  readonly isSelected: boolean;
  readonly isChosenForEstimate: boolean;
  readonly x: number;
  readonly y: number;
  readonly onSelect: (objectId: string) => void;
  readonly onKeyNavigate?: (direction: "prev" | "next") => void;
}

/**
 * Accessible interactive furniture hotspot button positioned over the AI-generated room image.
 * Uses a 44×44px minimum touch target around a crisp numbered dot so markers remain easy to tap
 * without obscuring excessive room content. Selection uses number + ring + aria-pressed (not color alone).
 */
export function FurnitureHotspot({
  objectId,
  index,
  label,
  hasMatches,
  isSelected,
  isChosenForEstimate,
  x,
  y,
  onSelect,
  onKeyNavigate,
}: FurnitureHotspotProps) {
  const statusHint = isChosenForEstimate
    ? "selected for estimate"
    : hasMatches
      ? "similar catalogue items available"
      : "no eligible matches yet";

  return (
    <button
      type="button"
      data-object-id={objectId}
      aria-pressed={isSelected}
      aria-label={`Item ${index}: ${label}. ${statusHint}.`}
      onClick={() => onSelect(objectId)}
      onKeyDown={(event) => {
        if (event.key === "ArrowRight" || event.key === "ArrowDown") {
          event.preventDefault();
          onKeyNavigate?.("next");
        } else if (event.key === "ArrowLeft" || event.key === "ArrowUp") {
          event.preventDefault();
          onKeyNavigate?.("prev");
        }
      }}
      style={{
        left: `${x}px`,
        top: `${y}px`,
        transform: "translate(-50%, -50%)",
        zIndex: isSelected ? 30 : 20,
      }}
      className="group absolute flex h-11 w-11 items-center justify-center rounded-full focus-visible:outline-2 focus-visible:outline-offset-0 focus-visible:outline-ring"
    >
      <span
        aria-hidden="true"
        className={`flex h-7 w-7 items-center justify-center rounded-full border-2 font-sans text-xs font-semibold tabular-nums shadow-[var(--shadow-subtle)] transition-transform duration-150 motion-reduce:transition-none ${
          isSelected
            ? "scale-110 border-surface bg-primary text-primary-foreground ring-2 ring-primary/50"
            : isChosenForEstimate
              ? "border-surface bg-success text-primary-foreground group-hover:scale-105"
              : "border-primary bg-surface/95 text-foreground group-hover:scale-105 group-hover:bg-primary group-hover:text-primary-foreground"
        }`}
      >
        {index}
      </span>
      {isSelected ? (
        <span
          aria-hidden="true"
          className="pointer-events-none absolute top-full mt-0.5 max-w-[140px] truncate rounded-md border border-border bg-surface/95 px-2 py-0.5 text-[11px] font-medium text-foreground shadow-[var(--shadow-subtle)]"
        >
          {label}
        </span>
      ) : null}
    </button>
  );
}
