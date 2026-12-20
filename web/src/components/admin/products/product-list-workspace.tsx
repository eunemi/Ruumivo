"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { Badge, Button, Card } from "@/components/ui";
import { getPublicationStatusMeta } from "@/lib/admin/product-validation";
import { hasAdminPermission, type AdminMeResponse } from "@/types/admin";
import type {
  ProductListResponse,
  ProductLookupOptions,
  ProductStats,
  ProductSummary,
} from "@/types/products";

export interface ProductListWorkspaceProps {
  readonly admin: AdminMeResponse;
}

export function ProductListWorkspace({ admin }: ProductListWorkspaceProps) {
  const canCreate = hasAdminPermission(admin.permissions, "catalogue.products.create");
  const canUpdateDraft = hasAdminPermission(admin.permissions, "catalogue.products.update_draft");
  const canUpdatePublished = hasAdminPermission(admin.permissions, "catalogue.products.update_published");

  const [items, setItems] = useState<ReadonlyArray<ProductSummary>>([]);
  const [stats, setStats] = useState<ProductStats | null>(null);
  const [options, setOptions] = useState<ProductLookupOptions | null>(null);
  const [total, setTotal] = useState(0);
  const [totalPages, setTotalPages] = useState(0);

  const [page, setPage] = useState(1);
  const [search, setSearch] = useState("");
  const [statusFilter, setStatusFilter] = useState("");
  const [categoryId, setCategoryId] = useState("");
  const [brandId, setBrandId] = useState("");
  const [sortBy, setSortBy] = useState<"updated_at" | "created_at" | "name" | "published_at">("updated_at");
  const [sortOrder, setSortOrder] = useState<"asc" | "desc">("desc");
  const [refreshTick, setRefreshTick] = useState(0);

  const [isLoading, setIsLoading] = useState(true);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  useEffect(() => {
    const controller = new AbortController();
    void (async () => {
      try {
        const res = await fetch("/api/admin/products/options", {
          credentials: "same-origin",
          cache: "no-store",
          signal: controller.signal,
        });
        if (!controller.signal.aborted && res.ok) {
          setOptions((await res.json()) as ProductLookupOptions);
        }
      } catch {
        // Non-fatal: filter dropdowns fall back to empty options cleanly.
      }
    })();
    return () => controller.abort();
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    void (async () => {
      try {
        const params = new URLSearchParams({
          page: String(page),
          limit: "20",
          sort_by: sortBy,
          sort_order: sortOrder,
        });
        if (search.trim()) params.set("search", search.trim());
        if (statusFilter) params.set("publication_status", statusFilter);
        if (categoryId) params.set("category_id", categoryId);
        if (brandId) params.set("brand_id", brandId);

        const res = await fetch(`/api/admin/products?${params.toString()}`, {
          credentials: "same-origin",
          cache: "no-store",
          signal: controller.signal,
        });
        if (controller.signal.aborted) return;
        if (res.status === 401) {
          setErrorMsg("Your session has expired. Please sign in again.");
          return;
        }
        if (!res.ok) {
          const body = (await res.json().catch(() => ({}))) as { error?: { message?: string } };
          setErrorMsg(body.error?.message ?? "Unable to load furniture products.");
          return;
        }
        const data = (await res.json()) as ProductListResponse;
        if (controller.signal.aborted) return;
        setErrorMsg(null);
        setItems(data.items);
        setStats(data.stats);
        setTotal(data.total);
        setTotalPages(data.total_pages);
      } catch {
        if (!controller.signal.aborted) {
          setErrorMsg("Unable to reach the product catalogue service right now.");
        }
      } finally {
        if (!controller.signal.aborted) setIsLoading(false);
      }
    })();
    return () => controller.abort();
  }, [page, search, statusFilter, categoryId, brandId, sortBy, sortOrder, refreshTick]);

  return (
    <div className="space-y-6">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-end sm:justify-between">
        <div className="space-y-1">
          <h1 className="type-h2 text-foreground">Furniture Products</h1>
          <p className="type-body-sm text-muted-foreground">
            Create, organize, and manage your furniture catalogue.
          </p>
        </div>
        {canCreate ? (
          <Link href="/admin/products/new">
            <Button variant="primary" size="sm">
              Add Product
            </Button>
          </Link>
        ) : null}
      </div>

      {/* Actual database summary metrics */}
      <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
        {[
          { label: "Total Products", value: stats?.total_products },
          { label: "Draft", value: stats?.draft_products },
          { label: "Published", value: stats?.published_products },
          { label: "Archived", value: stats?.archived_products },
        ].map((metric) => (
          <Card key={metric.label} padding="sm" elevation="sm" className="bg-surface">
            <p className="text-xs text-muted-foreground">{metric.label}</p>
            <p className="mt-1 text-xl font-semibold text-foreground tabular-nums">
              {isLoading ? "…" : metric.value ?? "—"}
            </p>
          </Card>
        ))}
      </div>

      {/* Search, Filters & Sort */}
      <Card padding="md" elevation="sm" className="grid gap-3 bg-surface sm:grid-cols-2 lg:grid-cols-5">
        <input
          type="search"
          aria-label="Search products"
          placeholder="Search name, slug, SKU, model…"
          value={search}
          onChange={(e) => {
            setSearch(e.target.value);
            setPage(1);
          }}
          className="w-full rounded-lg border border-border-strong bg-surface px-3 py-2 text-sm text-foreground placeholder:text-muted-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
        />
        <select
          aria-label="Filter by publication status"
          value={statusFilter}
          onChange={(e) => {
            setStatusFilter(e.target.value);
            setPage(1);
          }}
          className="rounded-lg border border-border-strong bg-surface px-3 py-2 text-sm text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
        >
          <option value="">All Statuses</option>
          <option value="draft">Draft</option>
          <option value="published">Published</option>
          <option value="archived">Archived</option>
        </select>
        <select
          aria-label="Filter by category"
          value={categoryId}
          onChange={(e) => {
            setCategoryId(e.target.value);
            setPage(1);
          }}
          className="rounded-lg border border-border-strong bg-surface px-3 py-2 text-sm text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
        >
          <option value="">All Categories</option>
          {(options?.categories ?? []).map((cat) => (
            <option key={cat.id} value={cat.id}>
              {cat.name}
            </option>
          ))}
        </select>
        <select
          aria-label="Filter by brand"
          value={brandId}
          onChange={(e) => {
            setBrandId(e.target.value);
            setPage(1);
          }}
          className="rounded-lg border border-border-strong bg-surface px-3 py-2 text-sm text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
        >
          <option value="">All Brands</option>
          {(options?.brands ?? []).map((brand) => (
            <option key={brand.id} value={brand.id}>
              {brand.name}
            </option>
          ))}
        </select>
        <div className="flex gap-2">
          <select
            aria-label="Sort products by"
            value={sortBy}
            onChange={(e) =>
              setSortBy(e.target.value as "updated_at" | "created_at" | "name" | "published_at")
            }
            className="min-w-0 flex-1 rounded-lg border border-border-strong bg-surface px-2.5 py-2 text-sm text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
          >
            <option value="updated_at">Updated</option>
            <option value="created_at">Created</option>
            <option value="name">Name</option>
            <option value="published_at">Published</option>
          </select>
          <Button
            variant="secondary"
            size="sm"
            aria-label={`Sort direction: ${sortOrder === "asc" ? "ascending" : "descending"}`}
            onClick={() => setSortOrder((prev) => (prev === "asc" ? "desc" : "asc"))}
          >
            {sortOrder === "asc" ? "↑" : "↓"}
          </Button>
        </div>
      </Card>

      {isLoading ? (
        <Card padding="lg" elevation="sm" className="bg-surface text-sm text-muted-foreground">
          Loading products…
        </Card>
      ) : errorMsg ? (
        <Card padding="lg" elevation="sm" className="space-y-3 bg-surface">
          <p role="alert" className="text-sm text-error">
            {errorMsg}
          </p>
          <Button
            variant="secondary"
            size="sm"
            onClick={() => {
              setIsLoading(true);
              setRefreshTick((t) => t + 1);
            }}
          >
            Retry
          </Button>
        </Card>
      ) : items.length === 0 ? (
        <Card padding="lg" elevation="sm" className="space-y-2 bg-surface">
          <h2 className="type-h4 text-foreground">No furniture products found</h2>
          <p className="type-body-sm text-muted-foreground">
            {search.trim() || statusFilter || categoryId || brandId
              ? "Try adjusting your search or filter selections."
              : "Create your first product draft to start building the catalogue."}
          </p>
        </Card>
      ) : (
        <Card padding="sm" elevation="sm" className="overflow-x-auto bg-surface">
          <table className="w-full min-w-[760px] text-left text-sm">
            <thead>
              <tr className="border-b border-border text-xs text-muted-foreground">
                <th className="px-3 py-2 font-medium">Product</th>
                <th className="px-3 py-2 font-medium">Category</th>
                <th className="px-3 py-2 font-medium">Brand</th>
                <th className="px-3 py-2 font-medium">Variants</th>
                <th className="px-3 py-2 font-medium">Status</th>
                <th className="px-3 py-2 font-medium">Updated</th>
                <th className="px-3 py-2 font-medium text-right">Actions</th>
              </tr>
            </thead>
            <tbody>
              {items.map((product) => {
                const statusMeta = getPublicationStatusMeta(product.publication_status);
                const canEdit =
                  product.publication_status === "draft"
                    ? canUpdateDraft
                    : canUpdatePublished;
                return (
                  <tr key={product.id} className="border-b border-border/60 last:border-0">
                    <td className="px-3 py-3">
                      <div className="flex items-center gap-3">
                        <div
                          className="flex h-10 w-10 shrink-0 items-center justify-center rounded-lg border border-border bg-secondary/45 text-[10px] text-muted-foreground"
                          aria-hidden="true"
                        >
                          {product.primary_image_path ? "IMG" : "No Img"}
                        </div>
                        <div className="min-w-0">
                          <Link
                            href={`/admin/products/${product.id}`}
                            className="font-medium text-foreground hover:underline"
                          >
                            {product.name}
                          </Link>
                          <p className="truncate text-xs text-muted-foreground">/{product.slug}</p>
                        </div>
                      </div>
                    </td>
                    <td className="px-3 py-3 text-muted-foreground">{product.category_name}</td>
                    <td className="px-3 py-3 text-muted-foreground">{product.brand_name ?? "Unbranded"}</td>
                    <td className="px-3 py-3 tabular-nums text-foreground">
                      {product.active_variant_count} / {product.variant_count}
                    </td>
                    <td className="px-3 py-3">
                      <Badge variant={statusMeta.variant}>{statusMeta.label}</Badge>
                    </td>
                    <td className="px-3 py-3 text-xs text-muted-foreground tabular-nums">
                      {new Date(product.updated_at).toLocaleDateString("en-IN")}
                    </td>
                    <td className="px-3 py-3 text-right">
                      <div className="inline-flex items-center gap-2">
                        <Link
                          href={`/admin/products/${product.id}`}
                          className="text-xs font-medium text-primary hover:underline"
                        >
                          View
                        </Link>
                        {canEdit ? (
                          <Link
                            href={`/admin/products/${product.id}/edit`}
                            className="text-xs font-medium text-foreground hover:underline"
                          >
                            Edit
                          </Link>
                        ) : null}
                      </div>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>

          {totalPages > 1 ? (
            <div className="flex items-center justify-between border-t border-border px-3 py-3 text-xs text-muted-foreground">
              <span className="tabular-nums">
                Page {page} of {totalPages} ({total} products)
              </span>
              <div className="flex gap-2">
                <Button variant="secondary" size="sm" disabled={page <= 1} onClick={() => setPage((p) => p - 1)}>
                  Previous
                </Button>
                <Button variant="secondary" size="sm" disabled={page >= totalPages} onClick={() => setPage((p) => p + 1)}>
                  Next
                </Button>
              </div>
            </div>
          ) : null}
        </Card>
      )}
    </div>
  );
}
