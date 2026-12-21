"use client";

import { Badge, Button } from "@/components/ui";
import { PotentialSavingsIndicator } from "@/components/budget/potential-savings-indicator";
import { LowestRecordedPriceIndicator } from "@/components/retailer-comparison/lowest-recorded-price-indicator";
import { PriceFreshnessIndicator } from "@/components/retailer-comparison/price-freshness-indicator";
import { formatBudgetMoney } from "@/types/budget";
import type { ComparedRetailerOffer } from "@/types/retailer-comparison";

export interface RetailerOfferCardProps {
  readonly offer: ComparedRetailerOffer;
  readonly onViewHistory?: (offer: ComparedRetailerOffer) => void;
  readonly onSelectOffer?: (offer: ComparedRetailerOffer) => void;
}

export function RetailerOfferCard({
  offer,
  onViewHistory,
  onSelectOffer,
}: RetailerOfferCardProps) {
  const safeUrl =
    offer.retailer_url_verified && offer.product_url.startsWith("https://");

  return (
    <article className="space-y-2.5 rounded-xl border border-border bg-surface p-3.5 text-xs">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div className="space-y-1">
          <div className="flex flex-wrap items-center gap-1.5">
            <h4 className="text-sm font-semibold text-foreground">{offer.retailer_name}</h4>
            {offer.is_lowest_recorded_price ? (
              <LowestRecordedPriceIndicator currency={offer.currency} />
            ) : null}
            {!offer.is_comparable_to_baseline ? (
              <Badge variant="warning">Not comparable to baseline</Badge>
            ) : null}
          </div>
          <PriceFreshnessIndicator
            priceFreshness={offer.price_freshness}
            availabilityFreshness={offer.availability_freshness}
          />
        </div>
        <div className="text-right tabular-nums">
          <p className="text-base font-semibold text-foreground">
            {formatBudgetMoney(offer.recorded_unit_price, offer.currency)}
          </p>
          <p className="text-[11px] text-muted-foreground">
            Subtotal (×{offer.requested_quantity}): {formatBudgetMoney(offer.known_offer_subtotal, offer.currency)}
          </p>
        </div>
      </div>

      <p className="text-[11px] text-muted-foreground tabular-nums">
        Delivered total:{" "}
        <strong className="text-foreground">
          {offer.comparable_delivered_total !== null
            ? formatBudgetMoney(offer.comparable_delivered_total, offer.currency)
            : "Incomplete (charges unknown)"}
        </strong>{" "}
        · Availability: {offer.availability_status.replace(/_/g, " ")}
      </p>

      {offer.potential_savings_vs_baseline !== null ? (
        <PotentialSavingsIndicator
          currency={offer.currency}
          potentialSavings={offer.potential_savings_vs_baseline}
          savingsPercentage={offer.potential_savings_percentage}
        />
      ) : null}

      {offer.warnings.length > 0 ? (
        <ul className="space-y-0.5 text-[11px] text-muted-foreground">
          {offer.warnings.slice(0, 3).map((w, i) => (
            <li key={i}>• {w}</li>
          ))}
        </ul>
      ) : null}

      <div className="flex flex-wrap gap-1.5 border-t border-border pt-2">
        {safeUrl ? (
          <a
            href={offer.product_url}
            target="_blank"
            rel="noopener noreferrer nofollow ugc"
            className="inline-flex min-h-8 items-center rounded-[4px] border border-primary bg-primary px-2.5 text-xs font-medium text-primary-foreground hover:bg-primary-hover"
          >
            View at Retailer ↗
          </a>
        ) : null}
        {onViewHistory ? (
          <Button variant="outline" size="sm" onClick={() => onViewHistory(offer)} className="rounded-[4px]">
            View price history
          </Button>
        ) : null}
        {onSelectOffer && offer.is_comparable_to_baseline ? (
          <Button variant="outline" size="sm" onClick={() => onSelectOffer(offer)} className="rounded-[4px]">
            Select retailer offer
          </Button>
        ) : null}
      </div>
    </article>
  );
}
