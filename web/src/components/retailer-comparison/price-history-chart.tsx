"use client";

import { formatBudgetMoney } from "@/types/budget";
import type { OfferPriceHistoryResponse } from "@/types/retailer-comparison";

export interface PriceHistoryChartProps {
  readonly history: OfferPriceHistoryResponse;
}

/**
 * Pure accessible SVG + table view of real stored offer price observations.
 * Zero chart libraries; never interpolates missing observations or invents history.
 */
export function PriceHistoryChart({ history }: PriceHistoryChartProps) {
  const priced = history.points.filter((p) => p.recorded_price !== null);
  if (!history.has_sufficient_history || priced.length < 2) {
    return (
      <div className="rounded-xl border border-dashed border-border bg-background/60 p-4 text-xs text-muted-foreground">
        {history.unavailable_reason || "Insufficient verified observations to display price history."}
      </div>
    );
  }

  const nums = priced.map((p) => Number(p.recorded_price));
  const minVal = Math.min(...nums);
  const maxVal = Math.max(...nums);
  const span = Math.max(1, maxVal - minVal);
  const width = 320;
  const height = 100;
  const pad = 10;

  const coords = priced
    .map((p, idx) => {
      const x = pad + (idx / Math.max(1, priced.length - 1)) * (width - pad * 2);
      const val = Number(p.recorded_price);
      const y = height - pad - ((val - minVal) / span) * (height - pad * 2);
      return `${x.toFixed(1)},${y.toFixed(1)}`;
    })
    .join(" ");

  return (
    <div className="space-y-3 rounded-xl border border-border bg-surface p-4 text-xs">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <p className="font-semibold text-foreground">
          Recorded Price History — {history.retailer_name}
        </p>
        <div className="flex flex-wrap gap-3 tabular-nums text-[11px] text-muted-foreground">
          <span>
            Historical lowest:{" "}
            <strong className="text-foreground">
              {formatBudgetMoney(history.historical_lowest_recorded_price, history.currency)}
            </strong>
          </span>
          <span>
            Current:{" "}
            <strong className="text-foreground">
              {formatBudgetMoney(history.current_recorded_price, history.currency)}
            </strong>
          </span>
        </div>
      </div>

      <svg
        role="img"
        aria-label={`Price trend across ${priced.length} recorded observations for ${history.retailer_name}`}
        viewBox={`0 0 ${width} ${height}`}
        className="h-28 w-full rounded-lg border border-border bg-background/60"
      >
        <polyline
          fill="none"
          stroke="currentColor"
          strokeWidth={2}
          className="text-primary"
          points={coords}
        />
      </svg>

      <div className="overflow-x-auto">
        <table className="w-full min-w-[360px] text-left text-[11px]">
          <thead className="border-b border-border text-muted-foreground">
            <tr>
              <th scope="col" className="py-1.5 font-medium">Observed</th>
              <th scope="col" className="py-1.5 font-medium">Price ({history.currency})</th>
              <th scope="col" className="py-1.5 font-medium">Availability</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-border tabular-nums">
            {history.points.slice(-8).map((pt) => (
              <tr key={pt.observation_id}>
                <td className="py-1.5 text-muted-foreground">{pt.observed_at.slice(0, 10)}</td>
                <td className="py-1.5 text-foreground">
                  {formatBudgetMoney(pt.recorded_price, pt.currency)}
                </td>
                <td className="py-1.5 text-muted-foreground">
                  {pt.availability_status.replace(/_/g, " ")}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p className="text-[11px] text-muted-foreground">{history.disclosure}</p>
    </div>
  );
}
