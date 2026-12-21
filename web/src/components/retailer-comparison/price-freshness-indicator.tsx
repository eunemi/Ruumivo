"use client";

import { Badge } from "@/components/ui";
import type { PriceFreshness } from "@/types/budget";

export interface PriceFreshnessIndicatorProps {
  readonly priceFreshness: PriceFreshness;
  readonly availabilityFreshness?: PriceFreshness;
}

export function PriceFreshnessIndicator({
  priceFreshness,
  availabilityFreshness,
}: PriceFreshnessIndicatorProps) {
  const pLabel =
    priceFreshness === "fresh"
      ? "Recently recorded price"
      : priceFreshness === "stale"
        ? "Stale recorded price"
        : "Price freshness unknown";

  const aLabel =
    availabilityFreshness === "fresh"
      ? "Recently recorded availability"
      : availabilityFreshness === "stale"
        ? "Stale availability"
        : availabilityFreshness === "unknown"
          ? "Availability unknown"
          : null;

  return (
    <div className="flex flex-wrap gap-1.5">
      <Badge variant={priceFreshness === "fresh" ? "success" : "warning"}>{pLabel}</Badge>
      {aLabel ? (
        <Badge variant={availabilityFreshness === "fresh" ? "success" : "warning"}>{aLabel}</Badge>
      ) : null}
    </div>
  );
}
