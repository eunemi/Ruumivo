"use client";

export interface ShoppingProgressIndicatorProps {
  readonly purchasedQuantity: number;
  readonly totalQuantity: number;
  readonly percentage: string | null;
}

/**
 * Quantity-based purchase completion bar (never confused with expenditure percentage).
 */
export function ShoppingProgressIndicator({
  purchasedQuantity,
  totalQuantity,
  percentage,
}: ShoppingProgressIndicatorProps) {
  const numPct = percentage !== null ? Math.min(100, Math.max(0, Number(percentage) || 0)) : 0;

  return (
    <div className="space-y-1.5 text-xs">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <span className="font-medium text-foreground">
          Quantity-based purchase completion
        </span>
        <span className="tabular-nums text-muted-foreground">
          {totalQuantity === 0
            ? "No included items"
            : `${purchasedQuantity} / ${totalQuantity} units (${percentage ?? "0.00"}%)`}
        </span>
      </div>
      <div
        role="progressbar"
        aria-label="Quantity-based purchase completion"
        aria-valuemin={0}
        aria-valuemax={100}
        aria-valuenow={Math.round(numPct)}
        className="h-2.5 w-full overflow-hidden rounded-full bg-secondary"
      >
        <div
          className="h-full rounded-full bg-primary transition-[width] duration-300 motion-reduce:transition-none"
          style={{ width: `${numPct}%` }}
        />
      </div>
    </div>
  );
}
