"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { Badge, Button, Card } from "@/components/ui";
import { getVerificationBadgeMeta } from "@/lib/admin/brands-retailers-validation";
import { hasAdminPermission, type AdminMeResponse } from "@/types/admin";
import type { RetailerItem, RetailerListResponse } from "@/types/brands-retailers";

export function RetailerListWorkspace({ admin }: { readonly admin: AdminMeResponse }) {
  const canManage = hasAdminPermission(admin.permissions, "catalogue.retailers.manage");
  const [items, setItems] = useState<ReadonlyArray<RetailerItem>>([]);
  const [total, setTotal] = useState(0);
  const [page, setPage] = useState(1);
  const [totalPages, setTotalPages] = useState(0);
  const [search, setSearch] = useState("");
  const [activeFilter, setActiveFilter] = useState("");
  const [isLoading, setIsLoading] = useState(true);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  useEffect(() => {
    const controller = new AbortController();
    void (async () => {
      setIsLoading(true);
      setErrorMsg(null);
      try {
        const params = new URLSearchParams({ page: String(page), limit: "20" });
        if (search.trim()) params.set("search", search.trim());
        if (activeFilter) params.set("is_active", activeFilter);
        const res = await fetch(`/api/admin/retailers?${params.toString()}`, { credentials: "same-origin", cache: "no-store", signal: controller.signal });
        if (controller.signal.aborted) return;
        if (!res.ok) {
          setErrorMsg("Unable to load retailers.");
          return;
        }
        const data = (await res.json()) as RetailerListResponse;
        setItems(data.items);
        setTotal(data.total);
        setTotalPages(data.total_pages);
      } catch {
        if (!controller.signal.aborted) setErrorMsg("Network error loading retailers.");
      } finally {
        if (!controller.signal.aborted) setIsLoading(false);
      }
    })();
    return () => controller.abort();
  }, [page, search, activeFilter]);

  return (
    <div className="space-y-6">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-end sm:justify-between">
        <div>
          <h1 className="type-h2 text-foreground">Retailers</h1>
          <p className="type-body-sm text-muted-foreground">Manage external merchants and approved destination domains ({total} total). Affiliate integrations remain disabled.</p>
        </div>
        {canManage ? (
          <Link href="/admin/retailers/new">
            <Button variant="primary" size="sm">Add Retailer</Button>
          </Link>
        ) : null}
      </div>

      <Card padding="md" elevation="sm" className="flex flex-col gap-3 bg-surface sm:flex-row">
        <input type="search" aria-label="Search retailers" placeholder="Search by retailer name or slug…" value={search} onChange={(e) => { setPage(1); setSearch(e.target.value); }} className="flex-1 rounded-lg border border-border-strong bg-surface px-3 py-2 text-sm text-foreground" />
        <select aria-label="Filter by status" value={activeFilter} onChange={(e) => { setPage(1); setActiveFilter(e.target.value); }} className="rounded-lg border border-border-strong bg-surface px-3 py-2 text-sm text-foreground">
          <option value="">All Statuses</option>
          <option value="true">Active</option>
          <option value="false">Inactive</option>
        </select>
      </Card>

      {errorMsg ? <p role="alert" className="text-sm text-error">{errorMsg}</p> : null}

      {isLoading ? (
        <p className="text-sm text-muted-foreground">Loading retailers…</p>
      ) : items.length === 0 ? (
        <Card padding="lg" elevation="sm" className="bg-surface text-sm text-muted-foreground">No retailer records found.</Card>
      ) : (
        <Card padding="md" elevation="sm" className="overflow-x-auto bg-surface">
          <table className="w-full min-w-[780px] text-left text-xs">
            <thead>
              <tr className="border-b border-border text-muted-foreground">
                <th className="py-2 pr-3 font-medium">Retailer</th>
                <th className="py-2 pr-3 font-medium">Verification</th>
                <th className="py-2 pr-3 font-medium">Domains</th>
                <th className="py-2 pr-3 font-medium">Offers (Eligible/Total)</th>
                <th className="py-2 pr-3 font-medium">Status</th>
                <th className="py-2 font-medium">Action</th>
              </tr>
            </thead>
            <tbody>
              {items.map((r) => {
                const vm = getVerificationBadgeMeta(r.verification_status);
                return (
                  <tr key={r.id} className="border-b border-border/50 last:border-0">
                    <td className="py-2.5 pr-3">
                      <p className="font-medium text-foreground">{r.name}</p>
                      <p className="text-muted-foreground">{r.slug}</p>
                    </td>
                    <td className="py-2.5 pr-3"><Badge variant={vm.variant}>{vm.label}</Badge></td>
                    <td className="py-2.5 pr-3 tabular-nums text-foreground">{r.approved_domain_count}</td>
                    <td className="py-2.5 pr-3 tabular-nums text-foreground">{r.eligible_offer_count} / {r.offer_count}</td>
                    <td className="py-2.5 pr-3"><Badge variant={r.is_active ? "success" : "neutral"}>{r.is_active ? "Active" : "Inactive"}</Badge></td>
                    <td className="py-2.5">
                      <Link href={`/admin/retailers/${r.id}`} className="font-medium text-primary underline-offset-4 hover:underline">Manage</Link>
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
