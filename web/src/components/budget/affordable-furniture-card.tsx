"use client";

import Link from "next/link";
import { Badge, Button } from "@/components/ui";
import { PotentialSavingsIndicator } from "@/components/budget/potential-savings-indicator";
import { WishlistButton } from "@/components/wishlist/wishlist-button";
import { formatBudgetMoney } from "@/types/budget";
import type { BudgetAlternativeCandidate } from "@/types/budget-alternatives";

export interface AffordableFurnitureCardProps {
  readonly candidate: BudgetAlternativeCandidate;
  readonly productHref?: string;
  readonly archived: boolean;
  readonly busy: boolean;
  readonly onCompare: (candidate: BudgetAlternativeCandidate) => void;
  readonly onPreviewImpact: (candidate: BudgetAlternativeCandidate) => void;
  readonly onSelectReplace: (candidate: BudgetAlternativeCandidate) => void;
}

/**
 * Accessible alternative furniture card backed strictly by eligible catalogue offers.
 * Shows explicit provenance, price freshness, availability, and grounded explanations.
 * Never auto-opens retailer websites or triggers AI room image editing.
 */
export function AffordableFurnitureCard({
  candidate,
  productHref,
  archived,
  busy,
  onCompare,
  onPreviewImpact,
  onSelectReplace,
}: AffordableFurnitureCardProps) {
  const imgUrl = candidate.image?.card_url || candidate.image?.thumbnail_url || candidate.image?.full_url || null;
  const imgAlt = candidate.image?.alt_text || `${candidate.product_name} (${candidate.variant_name})`;
  const dimText =
    candidate.width_mm && candidate.depth_mm
      ? `${candidate.width_mm} × ${candidate.depth_mm}${candidate.height_mm ? ` × ${candidate.height_mm}` : ""} mm`
      : "Dimensions require verification";

  return (
    <article
      className="flex flex-col gap-3 rounded-xl border border-border bg-surface p-3 text-xs"
      aria-label={`${candidate.product_name} — ${candidate.variant_name}`}
    >
      <div className="flex gap-3">
        <div className="h-20 w-20 shrink-0 overflow-hidden rounded-lg border border-border bg-secondary/40">
          {imgUrl ? (
            // eslint-disable-next-line @next/next/no-img-element
            <img
              src={imgUrl}
              alt={imgAlt}
              className="h-full w-full object-cover"
              loading="lazy"
            />
          ) : (
            <div className="flex h-full w-full items-center justify-center p-1 text-center text-[10px] text-muted-foreground">
              No image
            </div>
          )}
        </div>
        <div className="min-w-0 flex-1 space-y-1">
          <div className="flex flex-wrap items-center gap-1.5">
            <h4 className="truncate text-sm font-semibold text-foreground">
              {candidate.product_name}
            </h4>
            <Badge variant={candidate.alternative_kind === "alternative_variant" ? "neutral" : "neutral"}>
              {candidate.alternative_kind === "alternative_variant" ? "Same product variant" : "Different product"}
            </Badge>
          </div>
          <p className="text-muted-foreground">
            Variant: <span className="text-foreground">{candidate.variant_name}</span>
            {candidate.color_name ? ` · ${candidate.color_name}` : ""}
          </p>
          <p className="tabular-nums text-sm font-semibold text-foreground">
            {formatBudgetMoney(candidate.unit_price, candidate.currency)}
            <span className="ml-1 text-[11px] font-normal text-muted-foreground">
              / unit ({candidate.retailer_name})
            </span>
          </p>
          <PotentialSavingsIndicator
            currency={candidate.currency}
            potentialSavings={candidate.budget_impact.potential_savings}
            savingsPercentage={candidate.budget_impact.potential_savings_percentage}
            isProjectionComplete={candidate.budget_impact.is_projection_complete}
          />
        </div>
      </div>

      <div className="flex flex-wrap items-center gap-1.5">
        <Badge variant={candidate.price_freshness === "fresh" ? "success" : "warning"}>
          Price: {candidate.price_freshness}
        </Badge>
        <Badge variant={candidate.availability_status === "in_stock" && candidate.availability_freshness === "fresh" ? "success" : "warning"}>
          {candidate.availability_status.replace(/_/g, " ")} ({candidate.availability_freshness})
        </Badge>
        <Badge variant="neutral" className="tabular-nums">
          Fit index: {candidate.compatibility_score} · Coverage: {candidate.evidence_coverage}
        </Badge>
      </div>

      <p className="text-[11px] text-muted-foreground">
        Dimensions: <span className="text-foreground">{dimText}</span>
        {candidate.requires_dimension_verification ? " — verify physical room fit before purchase." : ""}
      </p>

      <ul className="space-y-0.5 border-t border-border pt-2 text-[11px] text-muted-foreground">
        {candidate.explanations.slice(0, 4).map((exp, idx) => (
          <li key={`${exp.factor}-${idx}`}>
            <span className="font-medium text-foreground capitalize">
              {exp.factor.replace(/_/g, " ")}:
            </span>{" "}
            {exp.detail}
          </li>
        ))}
      </ul>

      <div className="flex flex-wrap gap-2 pt-1">
        <Button
          variant="outline"
          size="sm"
          disabled={busy}
          onClick={() => onCompare(candidate)}
          className="rounded-[4px]"
        >
          Compare furniture
        </Button>
        <Button
          variant="outline"
          size="sm"
          disabled={busy}
          onClick={() => onPreviewImpact(candidate)}
          className="rounded-[4px]"
        >
          Preview budget impact
        </Button>
        {productHref ? (
          <Link
            href={productHref}
            className="inline-flex min-h-[32px] items-center rounded-[4px] border border-border-strong bg-surface px-2.5 text-xs font-medium text-foreground transition-colors hover:bg-secondary focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring"
          >
            View product details
          </Link>
        ) : null}
        <Button
          variant="primary"
          size="sm"
          disabled={archived || busy}
          onClick={() => onSelectReplace(candidate)}
          className="rounded-[4px]"
        >
          Replace budget item
        </Button>
        <WishlistButton
          productId={candidate.product_id}
          productName={candidate.product_name}
          variantId={candidate.variant_id}
          preferredRetailerOfferId={candidate.retailer_offer_id}
        />
      </div>
    </article>
  );
}
