"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { Badge, Button, Card } from "@/components/ui";
import { getVerificationBadgeMeta } from "@/lib/admin/brands-retailers-validation";
import { hasAdminPermission, type AdminMeResponse } from "@/types/admin";
import type { BrandItem, BrandListResponse } from "@/types/brands-retailers";

export function BrandListWorkspace({ admin }: { readonly admin: AdminMeResponse }) {
  const canManage = hasAdminPermission(admin.permissions, "catalogue.brands.manage");
  const [items, setItems] = useState<ReadonlyArray<BrandItem>>([]);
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
        const res = await fetch(`/api/admin/brands?${params.toString()}`, { credentials: "same-origin", cache: "no-store", signal: controller.signal });
        if (controller.signal.aborted) return;
        if (!res.ok) {
          setErrorMsg("Unable to load furniture brands.");
          return;
        }
        const data = (await res.json()) as BrandListResponse;
        setItems(data.items);
        setTotal(data.total);
        setTotalPages(data.total_pages);
      } catch {
        if (!controller.signal.aborted) setErrorMsg("Network error loading brands.");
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
          <h1 className="type-h2 text-foreground">Brands</h1>
          <p className="type-body-sm text-muted-foreground">Manage furniture manufacturers and commercial brands ({total} total).</p>
        </div>
        {canManage ? (
          <Link href="/admin/brands/new">
            <Button variant="primary" size="sm">Add Brand</Button>
          </Link>
        ) : null}
      </div>

      <Card padding="md" elevation="sm" className="flex flex-col gap-3 bg-surface sm:flex-row">
        <input type="search" aria-label="Search brands" placeholder="Search by brand name or slug…" value={search} onChange={(e) => { setPage(1); setSearch(e.target.value); }} className="flex-1 rounded-lg border border-border-strong bg-surface px-3 py-2 text-sm text-foreground" />
        <select aria-label="Filter by status" value={activeFilter} onChange={(e) => { setPage(1); setActiveFilter(e.target.value); }} className="rounded-lg border border-border-strong bg-surface px-3 py-2 text-sm text-foreground">
          <option value="">All Statuses</option>
          <option value="true">Active</option>
          <option value="false">Inactive</option>
        </select>
      </Card>

      {errorMsg ? <p role="alert" className="text-sm text-error">{errorMsg}</p> : null}

      {isLoading ? (
        <p className="text-sm text-muted-foreground">Loading brands…</p>
      ) : items.length === 0 ? (
        <Card padding="lg" elevation="sm" className="bg-surface text-sm text-muted-foreground">No brand records found.</Card>
      ) : (
        <Card padding="md" elevation="sm" className="overflow-x-auto bg-surface">
          <table className="w-full min-w-[700px] text-left text-xs">
            <thead>
              <tr className="border-b border-border text-muted-foreground">
                <th className="py-2 pr-3 font-medium">Brand</th>
                <th className="py-2 pr-3 font-medium">Country</th>
                <th className="py-2 pr-3 font-medium">Products</th>
                <th className="py-2 pr-3 font-medium">Verification</th>
                <th className="py-2 pr-3 font-medium">Status</th>
                <th className="py-2 font-medium">Action</th>
              </tr>
            </thead>
            <tbody>
              {items.map((b) => {
                const vm = getVerificationBadgeMeta(b.verification_status);
                return (
                  <tr key={b.id} className="border-b border-border/50 last:border-0">
                    <td className="py-2.5 pr-3">
                      <div className="flex items-center gap-2">
                        {b.logo_url ? (
                          /* eslint-disable-next-line @next/next/no-img-element -- signed URL bypasses shared Next.js image cache */
                          <img src={b.logo_url} alt={`${b.name} logo`} className="h-8 w-8 rounded border border-border object-contain" />
                        ) : null}
                        <div>
                          <p className="font-medium text-foreground">{b.name}</p>
                          <p className="text-muted-foreground">{b.slug}</p>
                        </div>
                      </div>
                    </td>
                    <td className="py-2.5 pr-3 text-muted-foreground">{b.country_code ?? "Unknown"}</td>
                    <td className="py-2.5 pr-3 tabular-nums text-foreground">{b.product_count}</td>
                    <td className="py-2.5 pr-3"><Badge variant={vm.variant}>{vm.label}</Badge></td>
                    <td className="py-2.5 pr-3"><Badge variant={b.is_active ? "success" : "neutral"}>{b.is_active ? "Active" : "Inactive"}</Badge></td>
                    <td className="py-2.5">
                      <Link href={`/admin/brands/${b.id}`} className="font-medium text-primary underline-offset-4 hover:underline">Manage</Link>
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
