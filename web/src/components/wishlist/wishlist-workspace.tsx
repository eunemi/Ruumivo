"use client";

import { useCallback, useEffect, useState } from "react";
import { FormError } from "@/components/auth/form-error";
import { FormStatus } from "@/components/auth/form-status";
import { AddWishlistItemToBudgetDialog } from "@/components/wishlist/add-wishlist-item-to-budget-dialog";
import { CreateWishlistDialog } from "@/components/wishlist/create-wishlist-dialog";
import { WishlistCollectionCard } from "@/components/wishlist/wishlist-collection-card";
import { WishlistEmptyState } from "@/components/wishlist/wishlist-empty-state";
import { WishlistFilters, type WishlistFilterValues } from "@/components/wishlist/wishlist-filters";
import { WishlistProductCard } from "@/components/wishlist/wishlist-product-card";
import { Badge, Button } from "@/components/ui";
import type {
  PaginatedWishlistItemsResponse,
  WishlistItemPriority,
  WishlistItemResponse,
  WishlistResponse,
} from "@/types/wishlist";

export interface WishlistWorkspaceProps {
  readonly backendConfigured: boolean;
  readonly initialWishlistId?: string | null;
}

function extractError(payload: unknown, fallback: string): string {
  if (payload && typeof payload === "object" && "error" in payload) {
    const err = (payload as { error?: { message?: unknown } }).error;
    if (err && typeof err.message === "string" && err.message.trim()) return err.message;
  }
  return fallback;
}

/**
 * Authenticated Wishlist & Favorites workspace (`/wishlist` and `/wishlist/[wishlistId]`).
 * Backed exclusively by `/api/wishlists/*` CSRF-guarded proxies; zero browser storage.
 */
export function WishlistWorkspace({
  backendConfigured,
  initialWishlistId = null,
}: WishlistWorkspaceProps) {
  const [collections, setCollections] = useState<ReadonlyArray<WishlistResponse>>([]);
  const [activeId, setActiveId] = useState<string | null>(initialWishlistId);
  const [itemsPage, setItemsPage] = useState<PaginatedWishlistItemsResponse | null>(null);
  const [filters, setFilters] = useState<WishlistFilterValues>({
    q: "",
    priority: "",
    priceStatus: "",
    sort: "recently_saved",
  });
  const [dialogState, setDialogState] = useState<
    { mode: "closed" } | { mode: "create" } | { mode: "edit"; target: WishlistResponse }
  >({ mode: "closed" });
  const [budgetTarget, setBudgetTarget] = useState<WishlistItemResponse | null>(null);
  const [busy, setBusy] = useState(false);
  const [noticeMsg, setNoticeMsg] = useState<string | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const loadItems = useCallback(async (wishlistId: string, flt: WishlistFilterValues) => {
    const params = new URLSearchParams({ sort: flt.sort, limit: "24" });
    if (flt.q.trim()) params.set("q", flt.q.trim());
    if (flt.priority) params.set("priority", flt.priority);
    if (flt.priceStatus) params.set("price_status", flt.priceStatus);
    const res = await fetch(
      `/api/wishlists/${encodeURIComponent(wishlistId)}/items?${params.toString()}`,
      { cache: "no-store" },
    );
    const body = (await res.json().catch(() => null)) as unknown;
    if (!res.ok) {
      setErrorMsg(extractError(body, "Could not load wishlist items."));
      return;
    }
    setItemsPage(body as PaginatedWishlistItemsResponse);
  }, []);

  const loadCollections = useCallback(async (): Promise<ReadonlyArray<WishlistResponse>> => {
    const res = await fetch("/api/wishlists", { cache: "no-store" });
    const body = (await res.json().catch(() => null)) as unknown;
    if (res.status === 503) {
      setNoticeMsg(
        extractError(body, "Wishlist backend is unavailable pending live database migration execution."),
      );
      return [];
    }
    if (!res.ok) {
      setErrorMsg(extractError(body, "Could not load wishlist collections."));
      return [];
    }
    const list = body as WishlistResponse[];
    setCollections(list);
    return list;
  }, []);

  useEffect(() => {
    if (!backendConfigured) return;
    let cancelled = false;
    async function init() {
      const list = await loadCollections();
      if (cancelled || list.length === 0) return;
      const chosen =
        (initialWishlistId && list.find((c) => c.id === initialWishlistId)?.id) ??
        list.find((c) => c.is_default)?.id ??
        list[0]?.id;
      if (!chosen) return;
      setActiveId(chosen);
      await loadItems(chosen, filters);
    }
    void init();
    return () => {
      cancelled = true;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [backendConfigured, initialWishlistId]);

  const activeCollection = collections.find((c) => c.id === activeId) ?? null;

  const handleFilterChange = (next: WishlistFilterValues) => {
    setFilters(next);
    if (activeId) void loadItems(activeId, next);
  };

  const handleDialogSubmit = async (vals: { name: string; description: string | null }) => {
    setBusy(true);
    setErrorMsg(null);
    try {
      const isCreate = dialogState.mode === "create";
      const url = isCreate
        ? "/api/wishlists"
        : `/api/wishlists/${encodeURIComponent(dialogState.mode === "edit" ? dialogState.target.id : "")}`;
      const res = await fetch(url, {
        method: isCreate ? "POST" : "PATCH",
        headers: { "Content-Type": "application/json" },
        cache: "no-store",
        body: JSON.stringify(vals),
      });
      const body = (await res.json().catch(() => null)) as unknown;
      if (!res.ok) {
        setErrorMsg(extractError(body, "Could not save collection."));
        return;
      }
      setDialogState({ mode: "closed" });
      await loadCollections();
      if (activeId) await loadItems(activeId, filters);
    } finally {
      setBusy(false);
    }
  };

  const handleDeleteCollection = async (col: WishlistResponse) => {
    if (col.is_default) return;
    if (!window.confirm(`Delete collection "${col.name}"? Only wishlist associations will be removed.`)) {
      return;
    }
    setBusy(true);
    setErrorMsg(null);
    try {
      const res = await fetch(`/api/wishlists/${encodeURIComponent(col.id)}`, {
        method: "DELETE",
        cache: "no-store",
      });
      if (!res.ok) {
        const body = (await res.json().catch(() => null)) as unknown;
        setErrorMsg(extractError(body, "Could not delete collection."));
        return;
      }
      const list = await loadCollections();
      const next = list.find((c) => c.is_default)?.id ?? list[0]?.id ?? null;
      setActiveId(next);
      if (next) await loadItems(next, filters);
    } finally {
      setBusy(false);
    }
  };

  const mutateItem = async (
    url: string,
    method: "PATCH" | "POST" | "DELETE",
    body?: Record<string, unknown>,
  ) => {
    if (!activeId) return;
    setBusy(true);
    setErrorMsg(null);
    try {
      const res = await fetch(url, {
        method,
        headers: body ? { "Content-Type": "application/json" } : undefined,
        cache: "no-store",
        body: body ? JSON.stringify(body) : undefined,
      });
      if (!res.ok) {
        const payload = (await res.json().catch(() => null)) as unknown;
        setErrorMsg(extractError(payload, "Could not update wishlist item."));
        return;
      }
      await loadCollections();
      await loadItems(activeId, filters);
    } finally {
      setBusy(false);
    }
  };

  const totalSaved = collections.reduce((acc, c) => acc + c.item_count, 0);

  return (
    <div className="space-y-5">
      <header className="flex flex-wrap items-end justify-between gap-3 border-b border-border pb-4">
        <div className="space-y-1">
          <p className="type-label text-primary">Saved Furniture</p>
          <div className="flex flex-wrap items-center gap-2">
            <h1 className="type-h1 text-foreground">
              {activeCollection ? activeCollection.name : "Wishlist & Favorites"}
            </h1>
            <Badge variant="neutral" className="tabular-nums">
              {totalSaved} saved
            </Badge>
          </div>
          <p className="type-body-sm text-muted-foreground">
            Compare saved price snapshots against verified eligible catalogue offers. Zero paid AI requests.
          </p>
        </div>
        <Button
          variant="primary"
          size="sm"
          disabled={!backendConfigured || Boolean(noticeMsg) || busy}
          onClick={() => setDialogState({ mode: "create" })}
          className="rounded-[4px]"
        >
          New Collection
        </Button>
      </header>

      {!backendConfigured ? (
        <FormStatus
          tone="info"
          title="Backend not configured"
          message="RUUMIVO_API_BASE_URL is not set in this environment. No fabricated wishlist items are displayed."
        />
      ) : null}
      {noticeMsg ? <FormStatus tone="warning" title="Wishlist unavailable" message={noticeMsg} /> : null}
      {errorMsg ? <FormError title="Wishlist action failed" message={errorMsg} /> : null}

      {backendConfigured && !noticeMsg ? (
        <div className="grid gap-5 lg:grid-cols-12">
          <aside className="space-y-2.5 lg:col-span-4" aria-label="Wishlist collections">
            <h2 className="type-label text-muted-foreground">Collections</h2>
            {collections.map((col) => (
              <WishlistCollectionCard
                key={col.id}
                collection={col}
                active={col.id === activeId}
                busy={busy}
                onRename={(c) => setDialogState({ mode: "edit", target: c })}
                onDelete={(c) => void handleDeleteCollection(c)}
              />
            ))}
          </aside>

          <section className="space-y-3 lg:col-span-8" aria-label="Saved furniture items">
            <WishlistFilters value={filters} onChange={handleFilterChange} />

            {!itemsPage || itemsPage.items.length === 0 ? (
              <WishlistEmptyState />
            ) : (
              <div className="grid gap-3 md:grid-cols-2">
                {itemsPage.items.map((item) => (
                  <WishlistProductCard
                    key={item.id}
                    item={item}
                    collections={collections}
                    busy={busy}
                    onUpdatePriority={(itemId, priority: WishlistItemPriority) =>
                      void mutateItem(
                        `/api/wishlists/${encodeURIComponent(item.wishlist_id)}/items/${encodeURIComponent(itemId)}`,
                        "PATCH",
                        { priority },
                      )
                    }
                    onUpdateNotes={(itemId, notes) =>
                      void mutateItem(
                        `/api/wishlists/${encodeURIComponent(item.wishlist_id)}/items/${encodeURIComponent(itemId)}`,
                        "PATCH",
                        { notes, clear_notes: notes === null },
                      )
                    }
                    onMove={(itemId, destination_wishlist_id) =>
                      void mutateItem(
                        `/api/wishlists/${encodeURIComponent(item.wishlist_id)}/items/${encodeURIComponent(itemId)}/move`,
                        "POST",
                        { destination_wishlist_id },
                      )
                    }
                    onCopy={(itemId, destination_wishlist_id) =>
                      void mutateItem(
                        `/api/wishlists/${encodeURIComponent(item.wishlist_id)}/items/${encodeURIComponent(itemId)}/copy`,
                        "POST",
                        { destination_wishlist_id },
                      )
                    }
                    onAddToBudget={(it) => setBudgetTarget(it)}
                    onRemove={(itemId) =>
                      void mutateItem(
                        `/api/wishlists/${encodeURIComponent(item.wishlist_id)}/items/${encodeURIComponent(itemId)}`,
                        "DELETE",
                      )
                    }
                  />
                ))}
              </div>
            )}
          </section>
        </div>
      ) : null}

      <CreateWishlistDialog
        key={dialogState.mode === "edit" ? dialogState.target.id : dialogState.mode}
        open={dialogState.mode !== "closed"}
        mode={dialogState.mode === "edit" ? "edit" : "create"}
        initialName={dialogState.mode === "edit" ? dialogState.target.name : ""}
        initialDescription={
          dialogState.mode === "edit" ? dialogState.target.description ?? "" : ""
        }
        submitting={busy}
        onSubmit={(vals) => void handleDialogSubmit(vals)}
        onClose={() => setDialogState({ mode: "closed" })}
      />

      <AddWishlistItemToBudgetDialog
        key={budgetTarget?.id ?? "closed"}
        open={budgetTarget !== null}
        item={budgetTarget}
        onClose={() => setBudgetTarget(null)}
      />
    </div>
  );
}
