"use client";

import { Badge } from "@/components/ui";
import { getPurchaseStatusLabel, type PurchaseStatus } from "@/types/shopping-list";

export interface PurchaseStatusControlProps {
  readonly status: PurchaseStatus;
  readonly purchasedQuantity: number;
  readonly requestedQuantity: number;
}

export function PurchaseStatusControl({
  status,
  purchasedQuantity,
  requestedQuantity,
}: PurchaseStatusControlProps) {
  const variant =
    status === "purchased"
      ? "success"
      : status === "partially_purchased"
        ? "accent"
        : status === "excluded"
          ? "warning"
          : "neutral";

  return (
    <div className="flex flex-wrap items-center gap-1.5">
      <Badge variant={variant}>{getPurchaseStatusLabel(status)}</Badge>
      <span className="tabular-nums text-[11px] text-muted-foreground">
        {purchasedQuantity}/{requestedQuantity}
      </span>
    </div>
  );
}
