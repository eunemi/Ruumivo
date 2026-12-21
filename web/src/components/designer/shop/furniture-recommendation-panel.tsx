"use client";

import { useEffect, useRef } from "react";
import { FurnitureProductCard } from "@/components/catalogue/furniture-product-card";
import { Badge, Button, buttonVariants } from "@/components/ui";
import {
  getExplanationStatusTone,
  getMatchClassificationMeta,
  isWithinSelectedBudget,
} from "@/lib/designer/furniture-recognition";
import type { RankedFurnitureMatch } from "@/types/furniture-recognition";
import type {
  FurnitureObjectRecommendationItem,
  FurnitureSelectionItemInput,
  RecommendationView,
} from "@/types/furniture-recommendations";
import type { PublicProductCard } from "@/types/public-catalogue";

export interface FurnitureRecommendationPanelProps {
  readonly item: FurnitureObjectRecommendationItem | null;
  readonly itemIndex: number | null;
  readonly activeView: RecommendationView;
  readonly isLoadingView: boolean;
  readonly currentSelection: FurnitureSelectionItemInput | null;
  readonly onChangeView: (view: RecommendationView) => void;
  readonly onToggleEstimateSelection: (
    objectId: string,
    match: RankedFurnitureMatch,
  ) => void;
  readonly onPreviewProduct: (
    product: PublicProductCard,
    trigger: HTMLButtonElement | null,
  ) => void;
}

/**
 * Selected-object metadata & multi-view catalogue recommendations panel.
 * Reuses `FurnitureProductCard` and labels results honestly as similar products or alternatives.
 */
export function FurnitureRecommendationPanel({
  item,
  itemIndex,
  activeView,
  isLoadingView,
  currentSelection,
  onChangeView,
  onToggleEstimateSelection,
  onPreviewProduct,
}: FurnitureRecommendationPanelProps) {
  if (!item) {
    return (
      <div className="flex h-full min-h-[260px] flex-col items-center justify-center rounded-xl border border-dashed border-border bg-background/50 p-6 text-center">
        <p className="font-sans text-sm font-semibold text-foreground">
          Select a furniture item
        </p>
        <p className="type-caption mt-1 max-w-xs text-muted-foreground">
          Click a numbered marker on the generated room image or choose an item
          from the list to view similar catalogue alternatives.
        </p>
      </div>
    );
  }

  const obj = item.object;
  return (
    <div className="space-y-4 rounded-xl border border-border bg-background/60 p-4 sm:p-5">
      <div className="space-y-2 border-b border-border pb-3">
        <div className="flex flex-wrap items-center gap-2">
          {itemIndex !== null ? (
            <span className="inline-flex h-6 w-6 items-center justify-center rounded-full bg-primary text-xs font-semibold text-primary-foreground tabular-nums">
              {itemIndex}
            </span>
          ) : null}
          <h3 className="type-h3 text-foreground">{obj.object_label}</h3>
          <Badge variant="neutral">
            {obj.category_candidates[0] ?? "Uncategorized"}
          </Badge>
          {item.hotspot === null ? (
            <Badge variant="warning">No marker on image</Badge>
          ) : null}
        </div>

        {obj.object_description ? (
          <p className="type-body-sm text-muted-foreground">
            {obj.object_description}
          </p>
        ) : null}

        <dl className="flex flex-wrap gap-x-4 gap-y-1.5 text-xs text-muted-foreground">
          {obj.dominant_colors.length > 0 ? (
            <div>
              <dt className="inline font-semibold text-foreground">Color: </dt>
              <dd className="inline">{obj.dominant_colors.join(", ")}</dd>
            </div>
          ) : null}
          {obj.material_candidates.length > 0 ? (
            <div>
              <dt className="inline font-semibold text-foreground">
                Material cues:{" "}
              </dt>
              <dd className="inline">{obj.material_candidates.join(", ")}</dd>
            </div>
          ) : null}
          {obj.design_style_candidates.length > 0 ? (
            <div>
              <dt className="inline font-semibold text-foreground">Style: </dt>
              <dd className="inline">{obj.design_style_candidates.join(", ")}</dd>
            </div>
          ) : null}
        </dl>

        {obj.uncertainty_notes.length > 0 ? (
          <ul className="space-y-1 rounded-lg border border-border/80 bg-surface/80 p-2.5 text-xs text-muted-foreground">
            {obj.uncertainty_notes.map((note, idx) => (
              <li key={idx}>Note: {note}</li>
            ))}
          </ul>
        ) : null}
      </div>

      <div
        role="tablist"
        aria-label="Recommendation views"
        className="flex flex-wrap gap-1.5"
      >
        {item.available_views.map((opt) => {
          const isActive = opt.view === activeView;
          return (
            <button
              key={opt.view}
              role="tab"
              type="button"
              aria-selected={isActive}
              disabled={!opt.enabled || isLoadingView}
              title={opt.disabled_reason ?? undefined}
              onClick={() => onChangeView(opt.view)}
              className={`min-h-9 rounded-full border px-3 py-1 text-xs font-medium transition-colors motion-reduce:transition-none focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring ${
                isActive
                  ? "border-primary bg-primary text-primary-foreground"
                  : opt.enabled
                    ? "border-border bg-surface text-foreground hover:border-border-strong"
                    : "cursor-not-allowed border-border/60 bg-secondary/50 text-muted-foreground opacity-65"
              }`}
            >
              {opt.label}{" "}
              <span className="tabular-nums opacity-80">({opt.count})</span>
            </button>
          );
        })}
      </div>

      <p className="type-caption text-muted-foreground">
        {item.classification_note}
      </p>

      {isLoadingView ? (
        <div role="status" className="grid grid-cols-1 gap-4">
          <div className="h-56 animate-pulse rounded-xl bg-secondary" />
          <span className="sr-only">Updating recommendations…</span>
        </div>
      ) : item.matches.length === 0 ? (
        <div className="rounded-xl border border-dashed border-border bg-surface/70 p-6 text-center">
          <p className="font-sans text-sm font-semibold text-foreground">
            No suitable catalogue matches
          </p>
          <p className="type-caption mt-1 text-muted-foreground">
            {item.no_match_reason ??
              "No published catalogue products currently match this item under your active filters."}
          </p>
        </div>
      ) : (
        <div className="grid grid-cols-1 gap-4">
          {item.matches.map((match) => {
            const clsMeta = getMatchClassificationMeta(
              match.match_classification,
            );
            const withinBudget = isWithinSelectedBudget(match.explanations);
            const isSelectedForEstimate =
              currentSelection !== null &&
              currentSelection.product_id === match.product.id &&
              currentSelection.variant_id === match.variant_id &&
              (currentSelection.retailer_offer_id ?? null) ===
                (match.retailer_offer_id ?? null);

            return (
              <div
                key={`${match.product.id}-${match.variant_id}`}
                className="space-y-2 rounded-xl border border-border bg-surface p-3"
              >
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex flex-wrap gap-1.5">
                    <Badge variant={clsMeta.badgeVariant}>{clsMeta.label}</Badge>
                    {withinBudget ? (
                      <Badge variant="success">Within your selected budget</Badge>
                    ) : null}
                  </div>
                  <Button
                    variant={isSelectedForEstimate ? "primary" : "outline"}
                    size="sm"
                    aria-pressed={isSelectedForEstimate}
                    onClick={() =>
                      onToggleEstimateSelection(obj.object_id, match)
                    }
                    className="rounded-[4px]"
                  >
                    {isSelectedForEstimate
                      ? "Selected for Estimate"
                      : "Select for Estimate"}
                  </Button>
                </div>

                <FurnitureProductCard
                  product={match.product}
                  onPreview={onPreviewProduct}
                />

                <ul
                  aria-label={`Recommendation reasons for ${match.product.name}`}
                  className="flex flex-wrap gap-1.5"
                >
                  {match.explanations.map((exp, idx) => (
                    <li key={`${exp.factor}-${idx}`}>
                      <Badge variant={getExplanationStatusTone(exp.status)}>
                        {exp.detail}
                      </Badge>
                    </li>
                  ))}
                </ul>
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
}

export interface MobileRecommendationDrawerProps {
  readonly open: boolean;
  readonly onClose: () => void;
  readonly title: string;
  readonly children: React.ReactNode;
}

/**
 * Accessible mobile slide-up recommendation drawer (`< lg`) with Escape close and focus handling.
 */
export function MobileRecommendationDrawer({
  open,
  onClose,
  title,
  children,
}: MobileRecommendationDrawerProps) {
  const closeRef = useRef<HTMLButtonElement>(null);

  useEffect(() => {
    if (!open) return;
    closeRef.current?.focus();
    const prev = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    const onKey = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        event.preventDefault();
        onClose();
      }
    };
    window.addEventListener("keydown", onKey);
    return () => {
      document.body.style.overflow = prev;
      window.removeEventListener("keydown", onKey);
    };
  }, [onClose, open]);

  if (!open) {
    return null;
  }

  return (
    <div
      className="fixed inset-0 z-50 flex items-end bg-foreground/55 backdrop-blur-[1px] lg:hidden"
      onClick={(event) => {
        if (event.target === event.currentTarget) {
          onClose();
        }
      }}
    >
      <div
        role="dialog"
        aria-modal="true"
        aria-label={title}
        className="max-h-[84vh] w-full overflow-y-auto rounded-t-2xl border-t border-border bg-surface p-4 shadow-[var(--shadow-elevated)]"
      >
        <div className="sticky top-0 z-10 mb-3 flex items-center justify-between border-b border-border bg-surface/95 pb-3">
          <h3 className="type-h4 text-foreground">{title}</h3>
          <button
            ref={closeRef}
            type="button"
            onClick={onClose}
            className={buttonVariants({
              variant: "outline",
              size: "sm",
              className: "rounded-[4px]",
            })}
          >
            Done
          </button>
        </div>
        {children}
      </div>
    </div>
  );
}
