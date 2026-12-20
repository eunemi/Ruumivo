"use client";

import { useEffect, useState } from "react";
import { Badge, Button, Card } from "@/components/ui";
import {
  getAvailabilityLabel,
  getFreshnessMeta,
  getOfferStatusMeta,
} from "@/lib/admin/attributes-offers-validation";
import { hasAdminPermission, type AdminMeResponse } from "@/types/admin";
import {
  SUPPORTED_CURRENCIES,
  type RetailerOffer,
  type RetailerOfferListResponse,
} from "@/types/attributes-offers";

export function OffersManagementWorkspace({ admin }: { readonly admin: AdminMeResponse }) {
  const canManage = hasAdminPermission(admin.permissions, "catalogue.offers.manage");

  const [items, setItems] = useState<ReadonlyArray<RetailerOffer>>([]);
  const [total, setTotal] = useState(0);
  const [page, setPage] = useState(1);
  const [totalPages, setTotalPages] = useState(0);
  const [search, setSearch] = useState("");
  const [currency, setCurrency] = useState("");
  const [availability, setAvailability] = useState("");
  const [freshness, setFreshness] = useState("");
  const [offerStatus, setOfferStatus] = useState("");
  const [isLoading, setIsLoading] = useState(true);
  const [refreshTick, setRefreshTick] = useState(0);
  const [feedback, setFeedback] = useState<{ readonly type: "success" | "error"; readonly text: string } | null>(null);

  useEffect(() => {
    const controller = new AbortController();
    void (async () => {
      setIsLoading(true);
      try {
        const params = new URLSearchParams({ page: String(page), limit: "20" });
        if (search.trim()) params.set("search", search.trim());
        if (currency) params.set("currency", currency);
        if (availability) params.set("availability_status", availability);
        if (freshness) params.set("freshness", freshness);
        if (offerStatus) params.set("offer_status", offerStatus);
        const res = await fetch(`/api/admin/offers?${params.toString()}`, {
          credentials: "same-origin",
          cache: "no-store",
          signal: controller.signal,
        });
        if (controller.signal.aborted) return;
        if (res.ok) {
          const data = (await res.json()) as RetailerOfferListResponse;
          setItems(data.items);
          setTotal(data.total);
          setTotalPages(data.total_pages);
        } else {
          setFeedback({ type: "error", text: "Unable to load retailer offers." });
        }
      } catch {
        if (!controller.signal.aborted) setFeedback({ type: "error", text: "Network error loading offers." });
      } finally {
        if (!controller.signal.aborted) setIsLoading(false);
      }
    })();
    return () => controller.abort();
  }, [page, search, currency, availability, freshness, offerStatus, refreshTick]);

  async function handleLifecycle(offer: RetailerOffer, action: "deactivate" | "reactivate") {
    setFeedback(null);
    const res = await fetch(`/api/admin/offers/${offer.id}/${action}`, {
      method: "POST",
      credentials: "same-origin",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ expected_updated_at: offer.updated_at }),
    });
    if (!res.ok) {
      const body = (await res.json().catch(() => ({}))) as { error?: { message?: string } };
      setFeedback({ type: "error", text: body.error?.message ?? "Lifecycle transition failed." });
      return;
    }
    setFeedback({ type: "success", text: `Offer ${action === "reactivate" ? "reactivated" : "deactivated"}.` });
    setRefreshTick((t) => t + 1);
  }

  return (
    <div className="space-y-6">
      <div className="space-y-1">
        <h1 className="type-h2 text-foreground">Retailer Offers & Availability</h1>
        <p className="type-body-sm text-muted-foreground">
          Observed external merchant listings ({total} total). Price freshness: 24h; availability freshness: 12h. Retailer directory management arrives in PART 13.8.
        </p>
      </div>

      {feedback ? (
        <div role={feedback.type === "error" ? "alert" : "status"} className={`rounded-lg border px-3 py-2 text-xs ${feedback.type === "error" ? "border-error/30 bg-error-surface text-error" : "border-success/30 bg-success-surface text-success"}`}>
          {feedback.text}
        </div>
      ) : null}

      <Card padding="md" elevation="sm" className="grid gap-3 bg-surface sm:grid-cols-2 lg:grid-cols-5">
        <input type="search" aria-label="Search offers" placeholder="Product, variant, or ext ID…" value={search} onChange={(e) => { setPage(1); setSearch(e.target.value); }} className="rounded-lg border border-border-strong bg-surface px-3 py-2 text-sm text-foreground" />
        <select aria-label="Filter by currency" value={currency} onChange={(e) => { setPage(1); setCurrency(e.target.value); }} className="rounded-lg border border-border-strong bg-surface px-3 py-2 text-sm text-foreground">
          <option value="">All Currencies</option>
          {SUPPORTED_CURRENCIES.map((c) => <option key={c} value={c}>{c}</option>)}
        </select>
        <select aria-label="Filter by availability" value={availability} onChange={(e) => { setPage(1); setAvailability(e.target.value); }} className="rounded-lg border border-border-strong bg-surface px-3 py-2 text-sm text-foreground">
          <option value="">All Availability</option>
          <option value="in_stock">In Stock</option>
          <option value="out_of_stock">Out of Stock</option>
          <option value="preorder">Preorder</option>
          <option value="unknown">Unknown</option>
        </select>
        <select aria-label="Filter by freshness" value={freshness} onChange={(e) => { setPage(1); setFreshness(e.target.value); }} className="rounded-lg border border-border-strong bg-surface px-3 py-2 text-sm text-foreground">
          <option value="">All Freshness</option>
          <option value="fresh">Fresh</option>
          <option value="stale">Stale</option>
          <option value="unknown">Unknown</option>
        </select>
        <select aria-label="Filter by offer status" value={offerStatus} onChange={(e) => { setPage(1); setOfferStatus(e.target.value); }} className="rounded-lg border border-border-strong bg-surface px-3 py-2 text-sm text-foreground">
          <option value="">All Statuses</option>
          <option value="active">Active</option>
          <option value="inactive">Inactive</option>
          <option value="expired">Expired</option>
        </select>
      </Card>

      {isLoading ? (
        <p className="text-sm text-muted-foreground">Loading offers…</p>
      ) : items.length === 0 ? (
        <Card padding="lg" elevation="sm" className="bg-surface text-sm text-muted-foreground">
          No retailer offers recorded yet.
        </Card>
      ) : (
        <Card padding="md" elevation="sm" className="overflow-x-auto bg-surface">
          <table className="w-full min-w-[820px] text-left text-xs">
            <thead>
              <tr className="border-b border-border text-muted-foreground">
                <th className="py-2 pr-3 font-medium">Product / Variant</th>
                <th className="py-2 pr-3 font-medium">Retailer</th>
                <th className="py-2 pr-3 font-medium">Observed Price</th>
                <th className="py-2 pr-3 font-medium">Availability</th>
                <th className="py-2 pr-3 font-medium">Freshness</th>
                <th className="py-2 pr-3 font-medium">Status</th>
                <th className="py-2 font-medium">Action</th>
              </tr>
            </thead>
            <tbody>
              {items.map((o) => {
                const pFresh = getFreshnessMeta(o.price_freshness);
                const statusMeta = getOfferStatusMeta(o.offer_status);
                return (
                  <tr key={o.id} className="border-b border-border/50 last:border-0">
                    <td className="py-2.5 pr-3">
                      <p className="font-medium text-foreground">{o.product_name ?? "—"}</p>
                      <p className="text-muted-foreground">{o.variant_name ?? o.external_product_identifier}</p>
                    </td>
                    <td className="py-2.5 pr-3 text-foreground">{o.retailer_name ?? o.retailer_id}</td>
                    <td className="py-2.5 pr-3 tabular-nums text-foreground">
                      {o.current_price ? `${o.currency} ${o.current_price}` : "Unknown"}
                      {o.discount_percentage ? (
                        <span className="ml-1 text-success">(-{o.discount_percentage}% verified)</span>
                      ) : null}
                    </td>
                    <td className="py-2.5 pr-3 text-muted-foreground">{getAvailabilityLabel(o.availability_status)}</td>
                    <td className="py-2.5 pr-3"><Badge variant={pFresh.variant}>{pFresh.label}</Badge></td>
                    <td className="py-2.5 pr-3"><Badge variant={statusMeta.variant}>{statusMeta.label}</Badge></td>
                    <td className="py-2.5">
                      {canManage ? (
                        o.offer_status === "active" ? (
                          <Button variant="ghost" size="sm" onClick={() => void handleLifecycle(o, "deactivate")}>Deactivate</Button>
                        ) : (
                          <Button variant="secondary" size="sm" onClick={() => void handleLifecycle(o, "reactivate")}>Activate</Button>
                        )
                      ) : (
                        <span className="text-muted-foreground">Read-only</span>
                      )}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </Card>
      )}

      {totalPages > 1 ? (
        <div className="flex items-center justify-between text-xs text-muted-foreground">
          <Button variant="secondary" size="sm" disabled={page <= 1} onClick={() => setPage((p) => p - 1)}>Previous</Button>
          <span>Page {page} of {totalPages}</span>
          <Button variant="secondary" size="sm" disabled={page >= totalPages} onClick={() => setPage((p) => p + 1)}>Next</Button>
        </div>
      ) : null}
    </div>
  );
}
