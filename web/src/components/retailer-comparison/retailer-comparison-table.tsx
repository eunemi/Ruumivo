"use client";

import { RetailerOfferCard } from "@/components/retailer-comparison/retailer-offer-card";
import type { ComparedRetailerOffer } from "@/types/retailer-comparison";

export interface RetailerComparisonTableProps {
  readonly offers: ReadonlyArray<ComparedRetailerOffer>;
  readonly onViewHistory?: (offer: ComparedRetailerOffer) => void;
  readonly onSelectOffer?: (offer: ComparedRetailerOffer) => void;
}

export function RetailerComparisonTable({
  offers,
  onViewHistory,
  onSelectOffer,
}: RetailerComparisonTableProps) {
  if (offers.length === 0) {
    return (
      <div className="rounded-xl border border-dashed border-border bg-background/60 p-5 text-center text-xs text-muted-foreground">
        No eligible verified-domain retailer offers are recorded for this variant and currency.
      </div>
    );
  }
  return (
    <div className="grid gap-3 md:grid-cols-2">
      {offers.map((offer) => (
        <RetailerOfferCard
          key={offer.offer_id}
          offer={offer}
          onViewHistory={onViewHistory}
          onSelectOffer={onSelectOffer}
        />
      ))}
    </div>
  );
}
