"use client";

import { Badge } from "@/components/ui";

export interface LowestRecordedPriceIndicatorProps {
  readonly currency: string;
}

/**
 * Displayed ONLY when an offer is eligible, comparable, and freshly observed.
 * Never claims internet-wide lowest pricing or live retailer checkout prices.
 */
export function LowestRecordedPriceIndicator({
  currency,
}: LowestRecordedPriceIndicatorProps) {
  return (
    <Badge variant="success">
      Lowest fresh recorded price ({currency})
    </Badge>
  );
}
