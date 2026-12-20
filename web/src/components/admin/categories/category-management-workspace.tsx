"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import { Badge, Button, Card } from "@/components/ui";
import { CategoryConfirmDialog } from "@/components/admin/categories/category-confirm-dialog";
import { CategoryFormDialog } from "@/components/admin/categories/category-form-dialog";
import { CategoryImageDialog } from "@/components/admin/media/category-image-dialog";
import { getCategoryStatusPresentation } from "@/lib/admin/category-validation";
import { hasAdminPermission, type AdminMeResponse } from "@/types/admin";
import {
  MAX_CATEGORY_DEPTH,
  type CategoryItem,
  type CategoryStats,
  type CategoryTreeNode,
  type CategoryTreeResponse,
} from "@/types/categories";

function flattenTree(nodes: ReadonlyArray<CategoryTreeNode>): CategoryItem[] {
  const out: CategoryItem[] = [];
  const walk = (list: ReadonlyArray<CategoryTreeNode>) => {
    for (const node of list) {
      out.push(node);
      if (node.children.length > 0) walk(node.children);
    }
  };
  walk(nodes);
  return out;
}

export interface CategoryManagementWorkspaceProps {
  readonly admin: AdminMeResponse;
}

export function CategoryManagementWorkspace({
  admin,
}: CategoryManagementWorkspaceProps) {
  const canCreate = hasAdminPermission(admin.permissions, "catalogue.categories.create");
  const canUpdate = hasAdminPermission(admin.permissions, "catalogue.categories.update");
  const canArchive = hasAdminPermission(admin.permissions, "catalogue.categories.archive");

  const [roots, setRoots] = useState<ReadonlyArray<CategoryTreeNode>>([]);
  const [stats, setStats] = useState<CategoryStats | null>(null);
  const [isLoading, setIsLoading] = useState(true);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [bannerMsg, setBannerMsg] = useState<{ readonly type: "success" | "error"; readonly text: string } | null>(null);

  const [viewMode, setViewMode] = useState<"tree" | "list">("tree");
  const [search, setSearch] = useState("");
  const [statusFilter, setStatusFilter] = useState<"all" | "active" | "inactive">("all");
  const [expandedIds, setExpandedIds] = useState<Set<string>>(() => new Set());
  const [reorderingId, setReorderingId] = useState<string | null>(null);

  const [formState, setFormState] = useState<{
    readonly mode: "create" | "edit";
    readonly editingCategory: CategoryItem | null;
    readonly defaultParentId: string | null;
  } | null>(null);

  const [confirmState, setConfirmState] = useState<{
    readonly mode: "archive" | "restore";
    readonly category: CategoryItem;
  } | null>(null);
  const [imageDialogCat, setImageDialogCat] = useState<CategoryItem | null>(null);
  const [confirmSubmitting, setConfirmSubmitting] = useState(false);
  const [confirmError, setConfirmError] = useState<string | null>(null);

  const [refreshTick, setRefreshTick] = useState(0);

  const reloadCategories = useCallback(() => {
    setRefreshTick((tick) => tick + 1);
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    void (async () => {
      try {
        const params = new URLSearchParams();
        if (search.trim()) params.set("search", search.trim());
        if (statusFilter === "active") params.set("is_active", "true");
        if (statusFilter === "inactive") params.set("is_active", "false");
        const qs = params.toString();
        const res = await fetch(`/api/admin/categories/tree${qs ? `?${qs}` : ""}`, {
          method: "GET",
          credentials: "same-origin",
          cache: "no-store",
          signal: controller.signal,
        });
        if (controller.signal.aborted) return;
        if (res.status === 401) {
          setLoadError("Your session has expired. Please sign in again.");
          return;
        }
        if (!res.ok) {
          const errBody = (await res.json().catch(() => ({}))) as {
            error?: { message?: string };
          };
          setLoadError(errBody.error?.message ?? "Unable to load furniture categories.");
          return;
        }
        const data = (await res.json()) as CategoryTreeResponse;
        if (controller.signal.aborted) return;
        setLoadError(null);
        setRoots(data.roots);
        setStats(data.stats);
        setExpandedIds((prev) => {
          if (prev.size > 0) return prev;
          return new Set(data.roots.map((r) => r.id));
        });
      } catch {
        if (!controller.signal.aborted) {
          setLoadError("Unable to reach the category catalogue service right now.");
        }
      } finally {
        if (!controller.signal.aborted) {
          setIsLoading(false);
        }
      }
    })();
    return () => {
      controller.abort();
    };
  }, [search, statusFilter, refreshTick]);

  const flatCategories = useMemo(() => flattenTree(roots), [roots]);

  const toggleExpand = (id: string) => {
    setExpandedIds((prev) => {
      const next = new Set(prev);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });
  };

  const handleReorder = async (
    parentId: string | null,
    siblings: ReadonlyArray<CategoryTreeNode>,
    index: number,
    direction: -1 | 1,
  ) => {
    const swapIndex = index + direction;
    if (swapIndex < 0 || swapIndex >= siblings.length) return;
    const ids = siblings.map((s) => s.id);
    const current = ids[index];
    const target = ids[swapIndex];
    if (!current || !target) return;
    ids[index] = target;
    ids[swapIndex] = current;

    setReorderingId(current);
    setBannerMsg(null);
    try {
      const res = await fetch("/api/admin/categories/reorder", {
        method: "POST",
        credentials: "same-origin",
        cache: "no-store",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ parent_id: parentId, ordered_ids: ids }),
      });
      if (!res.ok) {
        const errBody = (await res.json().catch(() => ({}))) as { error?: { message?: string } };
        setBannerMsg({ type: "error", text: errBody.error?.message ?? "Failed to reorder categories." });
        return;
      }
      setBannerMsg({ type: "success", text: "Category ordering saved." });
      reloadCategories();
    } catch {
      setBannerMsg({ type: "error", text: "Network error while reordering categories." });
    } finally {
      setReorderingId(null);
    }
  };

  const handleConfirmLifecycle = async () => {
    if (!confirmState) return;
    setConfirmSubmitting(true);
    setConfirmError(null);
    try {
      const endpoint = confirmState.mode === "archive" ? "archive" : "restore";
      const res = await fetch(`/api/admin/categories/${confirmState.category.id}/${endpoint}`, {
        method: "POST",
        credentials: "same-origin",
        cache: "no-store",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          expected_updated_at: confirmState.category.updated_at,
          reason: `${endpoint === "archive" ? "Archived" : "Restored"} via admin categories UI.`,
        }),
      });
      const body = (await res.json().catch(() => ({}))) as { error?: { message?: string } };
      if (!res.ok) {
        setConfirmError(body.error?.message ?? `Failed to ${endpoint} category.`);
        return;
      }
      setBannerMsg({
        type: "success",
        text: `${endpoint === "archive" ? "Archived" : "Restored"} "${confirmState.category.name}".`,
      });
      setConfirmState(null);
      reloadCategories();
    } catch {
      setConfirmError("Network error while updating category status.");
    } finally {
      setConfirmSubmitting(false);
    }
  };

  const renderTreeNodes = (
    nodes: ReadonlyArray<CategoryTreeNode>,
    parentId: string | null,
  ) => (
    <ul className="space-y-2">
      {nodes.map((node, index) => {
        const status = getCategoryStatusPresentation(node);
        const hasChildren = node.children.length > 0;
        const isExpanded = expandedIds.has(node.id);
        return (
          <li key={node.id} className="space-y-2">
            <div className="flex flex-col gap-3 rounded-xl border border-border bg-surface p-3 sm:flex-row sm:items-center sm:justify-between">
              <div className="flex min-w-0 items-start gap-2.5">
                {hasChildren ? (
                  <button
                    type="button"
                    aria-expanded={isExpanded}
                    aria-label={`${isExpanded ? "Collapse" : "Expand"} ${node.name}`}
                    onClick={() => toggleExpand(node.id)}
                    className="mt-0.5 flex h-7 w-7 shrink-0 items-center justify-center rounded-md border border-border text-xs text-foreground hover:bg-secondary focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                  >
                    {isExpanded ? "−" : "+"}
                  </button>
                ) : (
                  <span className="mt-0.5 h-7 w-7 shrink-0" aria-hidden="true" />
                )}
                <div className="min-w-0 space-y-1">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="font-medium text-foreground">{node.name}</span>
                    <Badge variant={status.variant}>{status.label}</Badge>
                    <span className="text-xs text-muted-foreground tabular-nums">
                      L{node.depth}
                    </span>
                  </div>
                  <p className="truncate text-xs text-muted-foreground">
                    /{node.slug} · {node.direct_product_count} direct / {node.subtree_product_count} subtree products
                  </p>
                </div>
              </div>

              <div className="flex flex-wrap items-center gap-1.5 pl-9 sm:pl-0">
                {canUpdate ? (
                  <>
                    <Button
                      variant="ghost"
                      size="sm"
                      disabled={index === 0 || reorderingId !== null}
                      aria-label={`Move ${node.name} up`}
                      onClick={() => void handleReorder(parentId, nodes, index, -1)}
                    >
                      ↑
                    </Button>
                    <Button
                      variant="ghost"
                      size="sm"
                      disabled={index === nodes.length - 1 || reorderingId !== null}
                      aria-label={`Move ${node.name} down`}
                      onClick={() => void handleReorder(parentId, nodes, index, 1)}
                    >
                      ↓
                    </Button>
                    <Button
                      variant="secondary"
                      size="sm"
                      onClick={() =>
                        setFormState({
                          mode: "edit",
                          editingCategory: node,
                          defaultParentId: node.parent_id,
                        })
                      }
                    >
                      Edit
                    </Button>
                  </>
                ) : null}

                {canCreate && node.depth < MAX_CATEGORY_DEPTH ? (
                  <Button
                    variant="secondary"
                    size="sm"
                    onClick={() =>
                      setFormState({
                        mode: "create",
                        editingCategory: null,
                        defaultParentId: node.id,
                      })
                    }
                  >
                    Add Subcategory
                  </Button>
                ) : null}

                <Button
                  variant="ghost"
                  size="sm"
                  onClick={() => setImageDialogCat(node)}
                >
                  Image
                </Button>

                {node.is_active && canArchive ? (
                  <Button
                    variant="ghost"
                    size="sm"
                    onClick={() => {
                      setConfirmError(null);
                      setConfirmState({ mode: "archive", category: node });
                    }}
                  >
                    Archive
                  </Button>
                ) : null}

                {!node.is_active && canUpdate ? (
                  <Button
                    variant="ghost"
                    size="sm"
                    onClick={() => {
                      setConfirmError(null);
                      setConfirmState({ mode: "restore", category: node });
                    }}
                  >
                    Restore
                  </Button>
                ) : null}
              </div>
            </div>

            {hasChildren && isExpanded ? (
              <div className="border-l border-border pl-4 sm:pl-6">
                {renderTreeNodes(node.children, node.id)}
              </div>
            ) : null}
          </li>
        );
      })}
    </ul>
  );

  return (
    <div className="space-y-6">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-end sm:justify-between">
        <div className="space-y-1">
          <h1 className="type-h2 text-foreground">Categories</h1>
          <p className="type-body-sm text-muted-foreground">
            Organize and manage your furniture catalogue.
          </p>
        </div>
        {canCreate ? (
          <Button
            variant="primary"
            size="sm"
            onClick={() =>
              setFormState({
                mode: "create",
                editingCategory: null,
                defaultParentId: null,
              })
            }
          >
            Add Category
          </Button>
        ) : null}
      </div>

      {/* Summary Stats Cards (actual database counts only) */}
      <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-6">
        {[
          { label: "Root Categories", value: stats?.total_root_categories },
          { label: "Subcategories", value: stats?.total_subcategories },
          { label: "Active", value: stats?.active_categories },
          { label: "Inactive", value: stats?.inactive_categories },
          { label: "With Products", value: stats?.categories_with_products },
          { label: "Without Products", value: stats?.categories_without_products },
        ].map((metric) => (
          <Card key={metric.label} padding="sm" elevation="sm" className="bg-surface">
            <p className="text-xs text-muted-foreground">{metric.label}</p>
            <p className="mt-1 text-xl font-semibold text-foreground tabular-nums">
              {isLoading ? "…" : metric.value ?? "—"}
            </p>
          </Card>
        ))}
      </div>

      {/* Search, Filter & View Controls */}
      <Card padding="md" elevation="sm" className="flex flex-col gap-3 bg-surface md:flex-row md:items-center md:justify-between">
        <div className="flex flex-1 flex-col gap-3 sm:flex-row sm:items-center">
          <input
            type="search"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Search by name or slug..."
            aria-label="Search categories"
            className="w-full rounded-lg border border-border-strong bg-surface px-3 py-2 text-sm text-foreground placeholder:text-muted-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring sm:max-w-xs"
          />
          <select
            value={statusFilter}
            aria-label="Filter by status"
            onChange={(e) => setStatusFilter(e.target.value as "all" | "active" | "inactive")}
            className="rounded-lg border border-border-strong bg-surface px-3 py-2 text-sm text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
          >
            <option value="all">All Statuses</option>
            <option value="active">Active</option>
            <option value="inactive">Inactive</option>
          </select>
        </div>

        <div className="flex items-center gap-2">
          <Button
            variant={viewMode === "tree" ? "primary" : "secondary"}
            size="sm"
            onClick={() => setViewMode("tree")}
          >
            Tree View
          </Button>
          <Button
            variant={viewMode === "list" ? "primary" : "secondary"}
            size="sm"
            onClick={() => setViewMode("list")}
          >
            List View
          </Button>
        </div>
      </Card>

      {bannerMsg ? (
        <p
          role={bannerMsg.type === "error" ? "alert" : "status"}
          className={`rounded-xl border p-3 text-sm ${
            bannerMsg.type === "error"
              ? "border-error/30 bg-error-surface text-error"
              : "border-success/30 bg-success-surface text-success"
          }`}
        >
          {bannerMsg.text}
        </p>
      ) : null}

      {isLoading ? (
        <Card padding="lg" elevation="sm" className="bg-surface text-sm text-muted-foreground">
          Loading categories…
        </Card>
      ) : loadError ? (
        <Card padding="lg" elevation="sm" className="space-y-3 bg-surface">
          <p role="alert" className="text-sm text-error">
            {loadError}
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
      ) : flatCategories.length === 0 ? (
        <Card padding="lg" elevation="sm" className="space-y-2 bg-surface">
          <h2 className="type-h4 text-foreground">
            {search.trim() || statusFilter !== "all"
              ? "No matching categories found"
              : "No categories created yet"}
          </h2>
          <p className="type-body-sm text-muted-foreground">
            {search.trim() || statusFilter !== "all"
              ? "Try adjusting your search query or status filter."
              : "Create your first root furniture category to begin organizing the catalogue."}
          </p>
        </Card>
      ) : viewMode === "tree" ? (
        renderTreeNodes(roots, null)
      ) : (
        <Card padding="sm" elevation="sm" className="overflow-x-auto bg-surface">
          <table className="w-full min-w-[640px] text-left text-sm">
            <thead>
              <tr className="border-b border-border text-xs text-muted-foreground">
                <th className="px-3 py-2 font-medium">Name</th>
                <th className="px-3 py-2 font-medium">Slug</th>
                <th className="px-3 py-2 font-medium">Parent</th>
                <th className="px-3 py-2 font-medium">Products</th>
                <th className="px-3 py-2 font-medium">Status</th>
                <th className="px-3 py-2 font-medium text-right">Actions</th>
              </tr>
            </thead>
            <tbody>
              {flatCategories.map((cat) => {
                const status = getCategoryStatusPresentation(cat);
                return (
                  <tr key={cat.id} className="border-b border-border/60 last:border-0">
                    <td className="px-3 py-2.5 font-medium text-foreground">{cat.name}</td>
                    <td className="px-3 py-2.5 text-muted-foreground">/{cat.slug}</td>
                    <td className="px-3 py-2.5 text-muted-foreground">{cat.parent_name ?? "Root"}</td>
                    <td className="px-3 py-2.5 tabular-nums text-foreground">
                      {cat.direct_product_count} / {cat.subtree_product_count}
                    </td>
                    <td className="px-3 py-2.5">
                      <Badge variant={status.variant}>{status.label}</Badge>
                    </td>
                    <td className="px-3 py-2.5 text-right">
                      {canUpdate ? (
                        <Button
                          variant="secondary"
                          size="sm"
                          onClick={() =>
                            setFormState({
                              mode: "edit",
                              editingCategory: cat,
                              defaultParentId: cat.parent_id,
                            })
                          }
                        >
                          Edit
                        </Button>
                      ) : (
                        <span className="text-xs text-muted-foreground">Read-only</span>
                      )}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </Card>
      )}

      {formState ? (
        <CategoryFormDialog
          mode={formState.mode}
          editingCategory={formState.editingCategory}
          defaultParentId={formState.defaultParentId}
          allCategories={flatCategories}
          canArchive={canArchive}
          onClose={() => setFormState(null)}
          onSaved={(_saved, message) => {
            setFormState(null);
            setBannerMsg({ type: "success", text: message });
            reloadCategories();
          }}
        />
      ) : null}

      {confirmState ? (
        <CategoryConfirmDialog
          mode={confirmState.mode}
          category={confirmState.category}
          isSubmitting={confirmSubmitting}
          errorMessage={confirmError}
          onCancel={() => {
            setConfirmState(null);
            setConfirmError(null);
          }}
          onConfirm={() => void handleConfirmLifecycle()}
        />
      ) : null}

      {imageDialogCat ? (
        <CategoryImageDialog
          categoryId={imageDialogCat.id}
          categoryName={imageDialogCat.name}
          canUpdate={canUpdate}
          onClose={() => {
            setImageDialogCat(null);
            reloadCategories();
          }}
        />
      ) : null}
    </div>
  );
}
