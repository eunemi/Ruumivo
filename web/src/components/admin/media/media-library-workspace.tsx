"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { Badge, Button, Card } from "@/components/ui";
import {
  formatBytes,
  getImageRoleLabel,
  getRightsStatusMeta,
} from "@/lib/admin/media-validation";
import type { AdminMeResponse } from "@/types/admin";
import { IMAGE_ROLES, type MediaLibraryItem, type MediaLibraryListResponse } from "@/types/media";

export function MediaLibraryWorkspace({ admin }: { readonly admin: AdminMeResponse }) {
  const [items, setItems] = useState<ReadonlyArray<MediaLibraryItem>>([]);
  const [total, setTotal] = useState(0);
  const [totalPages, setTotalPages] = useState(0);
  const [page, setPage] = useState(1);
  const [search, setSearch] = useState("");
  const [entityType, setEntityType] = useState("");
  const [imageRole, setImageRole] = useState("");
  const [rightsStatus, setRightsStatus] = useState("");
  const [mediaStatus, setMediaStatus] = useState("");
  const [isLoading, setIsLoading] = useState(true);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [selected, setSelected] = useState<MediaLibraryItem | null>(null);

  useEffect(() => {
    const controller = new AbortController();
    void (async () => {
      setIsLoading(true);
      setErrorMsg(null);
      try {
        const params = new URLSearchParams({ page: String(page), limit: "24" });
        if (search.trim()) params.set("search", search.trim());
        if (entityType) params.set("entity_type", entityType);
        if (imageRole) params.set("image_role", imageRole);
        if (rightsStatus) params.set("rights_status", rightsStatus);
        if (mediaStatus) params.set("media_status", mediaStatus);
        const res = await fetch(`/api/admin/media?${params.toString()}`, {
          credentials: "same-origin",
          cache: "no-store",
          signal: controller.signal,
        });
        if (controller.signal.aborted) return;
        if (!res.ok) {
          setErrorMsg("Unable to load catalogue media library.");
          return;
        }
        const data = (await res.json()) as MediaLibraryListResponse;
        setItems(data.items);
        setTotal(data.total);
        setTotalPages(data.total_pages);
      } catch {
        if (!controller.signal.aborted) setErrorMsg("Network error loading media library.");
      } finally {
        if (!controller.signal.aborted) setIsLoading(false);
      }
    })();
    return () => controller.abort();
  }, [page, search, entityType, imageRole, rightsStatus, mediaStatus]);

  return (
    <div className="space-y-6">
      <div className="space-y-1">
        <h1 className="type-h2 text-foreground">Media Library</h1>
        <p className="type-body-sm text-muted-foreground">
          Authorized catalogue media records ({total} total). Roles: {admin.roles.join(", ") || "—"}.
        </p>
      </div>

      <Card padding="md" elevation="sm" className="grid gap-3 bg-surface sm:grid-cols-2 lg:grid-cols-5">
        <input
          type="search"
          aria-label="Search by product or category name"
          placeholder="Search product or category…"
          value={search}
          onChange={(e) => {
            setPage(1);
            setSearch(e.target.value);
          }}
          className="rounded-lg border border-border-strong bg-surface px-3 py-2 text-sm text-foreground placeholder:text-muted-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
        />
        <select aria-label="Filter by entity type" value={entityType} onChange={(e) => { setPage(1); setEntityType(e.target.value); }} className="rounded-lg border border-border-strong bg-surface px-3 py-2 text-sm text-foreground">
          <option value="">All Entities</option>
          <option value="product">Products</option>
          <option value="category">Categories</option>
        </select>
        <select aria-label="Filter by image role" value={imageRole} onChange={(e) => { setPage(1); setImageRole(e.target.value); }} className="rounded-lg border border-border-strong bg-surface px-3 py-2 text-sm text-foreground">
          <option value="">All Roles</option>
          {IMAGE_ROLES.map((r) => (
            <option key={r} value={r}>{getImageRoleLabel(r)}</option>
          ))}
        </select>
        <select aria-label="Filter by rights status" value={rightsStatus} onChange={(e) => { setPage(1); setRightsStatus(e.target.value); }} className="rounded-lg border border-border-strong bg-surface px-3 py-2 text-sm text-foreground">
          <option value="">All Rights Statuses</option>
          <option value="pending_verification">Pending Verification</option>
          <option value="licensed">Licensed</option>
          <option value="manufacturer_authorized">Manufacturer Authorized</option>
          <option value="owned">Owned</option>
          <option value="restricted">Restricted</option>
          <option value="rejected">Rejected</option>
        </select>
        <select aria-label="Filter by media readiness" value={mediaStatus} onChange={(e) => { setPage(1); setMediaStatus(e.target.value); }} className="rounded-lg border border-border-strong bg-surface px-3 py-2 text-sm text-foreground">
          <option value="">All Media States</option>
          <option value="ready">Ready</option>
          <option value="unavailable">Unavailable</option>
        </select>
      </Card>

      {errorMsg ? (
        <p role="alert" className="rounded-lg border border-error/30 bg-error-surface px-3 py-2 text-sm text-error">
          {errorMsg}
        </p>
      ) : null}

      {isLoading ? (
        <p className="text-sm text-muted-foreground">Loading authorized catalogue media…</p>
      ) : items.length === 0 ? (
        <Card padding="lg" elevation="sm" className="bg-surface text-sm text-muted-foreground">
          No catalogue media records match the current filters.
        </Card>
      ) : (
        <ul className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
          {items.map((item) => {
            const rights = getRightsStatusMeta(item.rights_status);
            const href = item.entity_type === "product" ? `/admin/products/${item.entity_id}/edit` : "/admin/categories";
            return (
              <li key={`${item.entity_type}-${item.id}`} className="flex flex-col gap-2 rounded-xl border border-border bg-surface p-3">
                <button
                  type="button"
                  onClick={() => setSelected(item)}
                  className="overflow-hidden rounded-lg border border-border bg-secondary/40 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                  aria-label={`View details for ${item.entity_name}`}
                >
                  {item.thumbnail_url ? (
                    /* eslint-disable-next-line @next/next/no-img-element -- signed URL bypasses shared Next.js image cache */
                    <img
                      src={item.thumbnail_url}
                      alt={item.alt_text ?? item.entity_name}
                      className="aspect-square w-full object-contain"
                    />
                  ) : (
                    <div className="flex aspect-square items-center justify-center text-xs text-muted-foreground">
                      No preview
                    </div>
                  )}
                </button>
                <div className="space-y-1">
                  <p className="truncate text-sm font-medium text-foreground">{item.entity_name}</p>
                  <div className="flex flex-wrap gap-1">
                    <Badge variant="neutral">{item.entity_type === "product" ? getImageRoleLabel(item.image_role) : "Category"}</Badge>
                    <Badge variant={rights.variant}>{rights.label}</Badge>
                  </div>
                  <p className="text-[11px] text-muted-foreground tabular-nums">
                    {item.width ?? "—"} × {item.height ?? "—"} px · {formatBytes(item.size_bytes)}
                  </p>
                  <Link href={href} className="inline-block text-xs font-medium text-primary underline-offset-4 hover:underline">
                    Open {item.entity_type === "product" ? "Product Editor" : "Categories"}
                  </Link>
                </div>
              </li>
            );
          })}
        </ul>
      )}

      {totalPages > 1 ? (
        <div className="flex items-center justify-between text-xs text-muted-foreground">
          <Button variant="secondary" size="sm" disabled={page <= 1} onClick={() => setPage((p) => p - 1)}>
            Previous
          </Button>
          <span>Page {page} of {totalPages}</span>
          <Button variant="secondary" size="sm" disabled={page >= totalPages} onClick={() => setPage((p) => p + 1)}>
            Next
          </Button>
        </div>
      ) : null}

      {selected ? (
        <div role="dialog" aria-modal="true" aria-label={`Media detail: ${selected.entity_name}`} className="fixed inset-0 z-50 flex items-center justify-center bg-black/70 p-4">
          <div className="w-full max-w-2xl space-y-3 rounded-2xl bg-surface p-5 shadow-xl">
            <div className="flex items-start justify-between">
              <div>
                <h2 className="type-h4 text-foreground">{selected.entity_name}</h2>
                <p className="text-xs text-muted-foreground">{selected.alt_text ?? "No alt text"}</p>
              </div>
              <Button variant="secondary" size="sm" onClick={() => setSelected(null)}>Close</Button>
            </div>
            {selected.preview_url ? (
              /* eslint-disable-next-line @next/next/no-img-element -- signed URL bypasses shared Next.js image cache */
              <img src={selected.preview_url} alt={selected.alt_text ?? selected.entity_name} className="max-h-[60vh] w-full rounded-lg object-contain" />
            ) : null}
          </div>
        </div>
      ) : null}
    </div>
  );
}
