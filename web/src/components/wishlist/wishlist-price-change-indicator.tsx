"use client";

import { Badge } from "@/components/ui";
import { formatBudgetMoney } from "@/types/budget";
import type { WishlistPriceComparison } from "@/types/wishlist";

export interface WishlistPriceChangeIndicatorProps {
  readonly comparison: WishlistPriceComparison;
}

/**
 * Accessible non-color price comparison indicator distinguishing retailer-specific
 * snapshots from lowest eligible catalogue offers.
 */
export function WishlistPriceChangeIndicator({
  comparison,
}: WishlistPriceChangeIndicatorProps) {
  const basisLabel =
    comparison.comparison_basis === "retailer_offer"
      ? "Same retailer"
      : comparison.comparison_basis === "lowest_eligible_catalogue"
        ? "Lowest eligible offer"
        : "Unavailable";

  const deltaText =
    comparison.price_delta !== null && comparison.current_currency
      ? formatBudgetMoney(
          comparison.price_delta.startsWith("-")
            ? comparison.price_delta.slice(1)
            : comparison.price_delta,
          comparison.current_currency,
        )
      : null;

  switch (comparison.price_status) {
    case "decreased":
      return (
        <Badge variant="success" className="tabular-nums">
          ↓ Price decreased{deltaText ? ` ${deltaText}` : ""} · {basisLabel}
        </Badge>
      );
    case "increased":
      return (
        <Badge variant="warning" className="tabular-nums">
          ↑ Price increased{deltaText ? ` ${deltaText}` : ""} · {basisLabel}
        </Badge>
      );
    case "unchanged":
      return (
        <Badge variant="neutral">
          = Price unchanged · {basisLabel}
        </Badge>
      );
    case "confirmation_required":
      return (
        <Badge variant="warning">
          ? Price requires confirmation · {basisLabel}
        </Badge>
      );
    default:
      return (
        <Badge variant="neutral">
          Price comparison unavailable
        </Badge>
      );
  }
}
