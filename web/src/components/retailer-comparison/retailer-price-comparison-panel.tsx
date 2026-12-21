"use client";

import { useEffect, useState } from "react";
import { RetailerComparisonTable } from "@/components/retailer-comparison/retailer-comparison-table";
import { PriceHistoryChart } from "@/components/retailer-comparison/price-history-chart";
import { Button } from "@/components/ui";
import type { BudgetCurrency } from "@/types/budget";
import type {
  ComparedRetailerOffer,
  OfferPriceHistoryResponse,
  RetailerComparisonSort,
  VariantPriceComparisonResponse,
} from "@/types/retailer-comparison";

export interface RetailerPriceComparisonPanelProps {
  readonly slug: string;
  readonly variantId: string;
  readonly currency?: BudgetCurrency;
  readonly quantity?: number;
}

/**
 * Self-contained exact-variant retailer comparison panel (PDP / recommendation reuse).
 * Loads server-verified data from `/api/catalogue/products/.../price-comparison`.
 */
export function RetailerPriceComparisonPanel({
  slug,
  variantId,
  currency = "INR",
  quantity = 1,
}: RetailerPriceComparisonPanelProps) {
  const [sortBy, setSortBy] = useState<RetailerComparisonSort>("lowest_recorded_price");
  const [data, setData] = useState<VariantPriceComparisonResponse | null>(null);
  const [history, setHistory] = useState<OfferPriceHistoryResponse | null>(null);
  const [statusMsg, setStatusMsg] = useState<string | null>(null);

  useEffect(() => {
    const controller = new AbortController();
    const qs = new URLSearchParams({
      currency,
      quantity: String(quantity),
      sort_by: sortBy,
    });
    fetch(
      `/api/catalogue/products/${encodeURIComponent(slug)}/variants/${encodeURIComponent(variantId)}/price-comparison?${qs.toString()}`,
      { cache: "no-store", signal: controller.signal },
    )
      .then(async (res) => {
        if (controller.signal.aborted) return;
        if (res.status === 503) {
          setStatusMsg("Retailer comparison awaits live catalogue database wiring.");
          return;
        }
        if (!res.ok) {
          setStatusMsg("Could not load retailer offer comparison.");
          return;
        }
        const payload = (await res.json()) as VariantPriceComparisonResponse;
        if (controller.signal.aborted) return;
        setStatusMsg(null);
        setData(payload);
      })
      .catch(() => {
        if (!controller.signal.aborted) {
          setStatusMsg("Unable to reach the comparison service.");
        }
      });
    return () => {
      controller.abort();
    };
  }, [currency, quantity, slug, sortBy, variantId]);

  const handleViewHistory = async (offer: ComparedRetailerOffer) => {
    try {
      const res = await fetch(
        `/api/catalogue/offers/${encodeURIComponent(offer.offer_id)}/price-history`,
        { cache: "no-store" },
      );
      if (res.ok) {
        setHistory((await res.json()) as OfferPriceHistoryResponse);
      }
    } catch {
      // Leave chart unchanged cleanly.
    }
  };

  return (
    <section
      aria-label="Compare verified retailer offers"
      className="space-y-3 rounded-2xl border border-border bg-surface/60 p-4 text-xs"
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <p className="type-caption text-primary">Exact-Variant Retailer Comparison</p>
          <h3 className="type-h4 text-foreground">Compare Eligible Retailer Offers</h3>
        </div>
        <select
          aria-label="Sort retailer offers"
          value={sortBy}
          onChange={(e) => setSortBy(e.target.value as RetailerComparisonSort)}
          className="rounded-[4px] border border-border bg-background px-2.5 py-1.5 text-xs text-foreground"
        >
          <option value="lowest_recorded_price">Lowest recorded price</option>
          <option value="lowest_delivered_total">Lowest known delivered total</option>
          <option value="most_recently_observed">Most recently observed</option>
          <option value="fresh_in_stock">Fresh in-stock first</option>
          <option value="retailer_name">Retailer name</option>
        </select>
      </div>

      {statusMsg ? (
        <p className="text-muted-foreground">{statusMsg}</p>
      ) : data ? (
        <>
          <p className="text-[11px] text-muted-foreground">{data.scope_disclosure}</p>
          <RetailerComparisonTable
            offers={data.offers}
            onViewHistory={(o) => void handleViewHistory(o)}
          />
          {history ? (
            <div className="space-y-2">
              <div className="flex justify-end">
                <Button variant="outline" size="sm" onClick={() => setHistory(null)} className="rounded-[4px]">
                  Hide price history
                </Button>
              </div>
              <PriceHistoryChart history={history} />
            </div>
          ) : null}
        </>
      ) : (
        <p className="text-muted-foreground">Loading eligible retailer offers...</p>
      )}
    </section>
  );
}
