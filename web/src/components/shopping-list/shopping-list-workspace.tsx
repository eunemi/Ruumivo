"use client";

import { useCallback, useEffect, useState } from "react";
import { FormError } from "@/components/auth/form-error";
import { FormStatus } from "@/components/auth/form-status";
import { RecordPurchaseDialog } from "@/components/shopping-list/record-purchase-dialog";
import { RetailerShoppingGroup } from "@/components/shopping-list/retailer-shopping-group";
import { ShoppingListEmptyState } from "@/components/shopping-list/shopping-list-empty-state";
import { ShoppingListImportDialog } from "@/components/shopping-list/shopping-list-import-dialog";
import { ShoppingListOverview } from "@/components/shopping-list/shopping-list-overview";
import { ShoppingListTable } from "@/components/shopping-list/shopping-list-table";
import { Badge, Button } from "@/components/ui";
import type {
  PaginatedShoppingListItemsResponse,
  PurchaseStatus,
  ShoppingListItemResponse,
  ShoppingListResponse,
  ShoppingListSummaryResponse,
  ShoppingPriority,
} from "@/types/shopping-list";

export interface ShoppingListWorkspaceProps {
  readonly backendConfigured: boolean;
  readonly listId?: string | null;
  readonly projectId?: string | null;
  readonly roomId?: string | null;
}

function extractError(payload: unknown, fallback: string): string {
  if (payload && typeof payload === "object" && "error" in payload) {
    const err = (payload as { error?: { message?: unknown } }).error;
    if (err && typeof err.message === "string" && err.message.trim()) return err.message;
  }
  return fallback;
}

/**
 * Authenticated Room-Based Shopping List workspace (`/shopping-list*`).
 * Backed strictly by `/api/shopping-lists/*` CSRF-guarded proxies; zero paid AI calls.
 */
export function ShoppingListWorkspace({
  backendConfigured,
  listId = null,
  projectId = null,
  roomId = null,
}: ShoppingListWorkspaceProps) {
  const [lists, setLists] = useState<ReadonlyArray<ShoppingListResponse>>([]);
  const [activeId, setActiveId] = useState<string | null>(listId);
  const [activeList, setActiveList] = useState<ShoppingListResponse | null>(null);
  const [summary, setSummary] = useState<ShoppingListSummaryResponse | null>(null);
  const [items, setItems] = useState<ReadonlyArray<ShoppingListItemResponse>>([]);
  const [priorityFilter, setPriorityFilter] = useState<ShoppingPriority | "">("");
  const [statusFilter, setStatusFilter] = useState<PurchaseStatus | "">("");
  const [purchaseTarget, setPurchaseTarget] = useState<ShoppingListItemResponse | null>(null);
  const [importOpen, setImportOpen] = useState(false);
  const [busy, setBusy] = useState(false);
  const [noticeMsg, setNoticeMsg] = useState<string | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const loadListDetails = useCallback(
    async (id: string, prio: ShoppingPriority | "", st: PurchaseStatus | "") => {
      const qs = new URLSearchParams();
      if (prio) qs.set("priority", prio);
      if (st) qs.set("purchase_status", st);
      const [detailRes, sumRes, itemsRes] = await Promise.all([
        fetch(`/api/shopping-lists/${encodeURIComponent(id)}`, { cache: "no-store" }),
        fetch(`/api/shopping-lists/${encodeURIComponent(id)}/summary`, { cache: "no-store" }),
        fetch(`/api/shopping-lists/${encodeURIComponent(id)}/items${qs.toString() ? `?${qs.toString()}` : ""}`, { cache: "no-store" }),
      ]);
      if (detailRes.status === 503 || sumRes.status === 503) {
        const body = (await detailRes.json().catch(() => null)) as unknown;
        setNoticeMsg(
          extractError(body, "Shopping list backend is unavailable pending live database migration execution."),
        );
        return;
      }
      if (detailRes.ok) setActiveList((await detailRes.json()) as ShoppingListResponse);
      if (sumRes.ok) setSummary((await sumRes.json()) as ShoppingListSummaryResponse);
      if (itemsRes.ok) {
        const p = (await itemsRes.json()) as PaginatedShoppingListItemsResponse;
        setItems(p.items);
      }
    },
    [],
  );

  useEffect(() => {
    if (!backendConfigured) return;
    let cancelled = false;
    async function init() {
      if (listId) {
        await loadListDetails(listId, "", "");
        return;
      }
      if (projectId && roomId) {
        const res = await fetch(
          `/api/shopping-lists/projects/${encodeURIComponent(projectId)}/rooms/${encodeURIComponent(roomId)}`,
          { cache: "no-store" },
        );
        if (cancelled) return;
        const body = (await res.json().catch(() => null)) as unknown;
        if (res.status === 503) {
          setNoticeMsg(
            extractError(body, "Shopping list backend is unavailable pending live database migration execution."),
          );
          return;
        }
        if (!res.ok) {
          setErrorMsg(extractError(body, "Could not load room shopping lists."));
          return;
        }
        const parsed = body as ShoppingListResponse[];
        setLists(parsed);
        const first = parsed[0]?.id;
        if (first) {
          setActiveId(first);
          await loadListDetails(first, "", "");
        }
      }
    }
    void init();
    return () => {
      cancelled = true;
    };
  }, [backendConfigured, listId, loadListDetails, projectId, roomId]);

  const handleRecordPurchase = async (vals: {
    quantity: number;
    actual_unit_price: string | null;
    additional_cost: string | null;
    notes: string | null;
  }) => {
    if (!activeList || !purchaseTarget) return;
    setBusy(true);
    setErrorMsg(null);
    try {
      const res = await fetch(
        `/api/shopping-lists/${encodeURIComponent(activeList.id)}/items/${encodeURIComponent(purchaseTarget.id)}/purchases`,
        {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          cache: "no-store",
          body: JSON.stringify({
            expected_version: activeList.version,
            idempotency_key: `ui-${activeList.id}-${purchaseTarget.id}-${Date.now()}`,
            ...vals,
          }),
        },
      );
      if (!res.ok) {
        const p = (await res.json().catch(() => null)) as unknown;
        setErrorMsg(extractError(p, "Failed to record purchase."));
        return;
      }
      setPurchaseTarget(null);
      await loadListDetails(activeList.id, priorityFilter, statusFilter);
    } finally {
      setBusy(false);
    }
  };

  const handleToggleExclude = async (item: ShoppingListItemResponse) => {
    if (!activeList) return;
    setBusy(true);
    setErrorMsg(null);
    try {
      const res = await fetch(
        `/api/shopping-lists/${encodeURIComponent(activeList.id)}/items/${encodeURIComponent(item.id)}`,
        {
          method: "PATCH",
          headers: { "Content-Type": "application/json" },
          cache: "no-store",
          body: JSON.stringify({
            expected_version: activeList.version,
            excluded: item.purchase_status !== "excluded",
          }),
        },
      );
      if (!res.ok) {
        const p = (await res.json().catch(() => null)) as unknown;
        setErrorMsg(extractError(p, "Failed to update item."));
        return;
      }
      await loadListDetails(activeList.id, priorityFilter, statusFilter);
    } finally {
      setBusy(false);
    }
  };

  const handleDeleteItem = async (item: ShoppingListItemResponse) => {
    if (!activeList) return;
    setBusy(true);
    setErrorMsg(null);
    try {
      const res = await fetch(
        `/api/shopping-lists/${encodeURIComponent(activeList.id)}/items/${encodeURIComponent(item.id)}?expected_version=${activeList.version}`,
        { method: "DELETE", cache: "no-store" },
      );
      if (!res.ok) {
        const p = (await res.json().catch(() => null)) as unknown;
        setErrorMsg(extractError(p, "Could not remove item."));
        return;
      }
      await loadListDetails(activeList.id, priorityFilter, statusFilter);
    } finally {
      setBusy(false);
    }
  };

  const archived = activeList?.status === "archived";

  return (
    <div className="space-y-5">
      <header className="flex flex-wrap items-end justify-between gap-3 border-b border-border pb-4">
        <div className="space-y-1">
          <p className="type-label text-primary">Furnishing Execution</p>
          <div className="flex flex-wrap items-center gap-2">
            <h1 className="type-h1 text-foreground">
              {activeList ? activeList.name : "Room Shopping Lists"}
            </h1>
            {activeList ? (
              <Badge variant={archived ? "warning" : "neutral"}>
                {activeList.status} · {activeList.currency}
              </Badge>
            ) : null}
          </div>
          <p className="type-body-sm text-muted-foreground">
            Track partial purchases, verified external retailer offers, and room budget alignment. Zero paid AI requests.
          </p>
        </div>
        {activeList && !archived ? (
          <Button variant="primary" size="sm" onClick={() => setImportOpen(true)} className="rounded-[4px]">
            Import Items
          </Button>
        ) : null}
      </header>

      {!backendConfigured ? (
        <FormStatus
          tone="info"
          title="Backend not configured"
          message="RUUMIVO_API_BASE_URL is not set in this environment. No fabricated shopping lists are displayed."
        />
      ) : null}
      {noticeMsg ? <FormStatus tone="warning" title="Shopping list unavailable" message={noticeMsg} /> : null}
      {errorMsg ? <FormError title="Shopping action failed" message={errorMsg} /> : null}

      {lists.length > 1 ? (
        <div className="flex flex-wrap gap-2">
          {lists.map((l) => (
            <Button
              key={l.id}
              variant={l.id === activeId ? "primary" : "outline"}
              size="sm"
              onClick={() => {
                setActiveId(l.id);
                void loadListDetails(l.id, priorityFilter, statusFilter);
              }}
              className="rounded-[4px]"
            >
              {l.name}
            </Button>
          ))}
        </div>
      ) : null}

      {activeList && summary ? (
        <>
          <ShoppingListOverview summary={summary} />
          <RetailerShoppingGroup groups={summary.retailer_groups} />

          <div className="flex flex-wrap gap-2 text-xs">
            <select
              aria-label="Filter by priority"
              value={priorityFilter}
              onChange={(e) => {
                const next = e.target.value as ShoppingPriority | "";
                setPriorityFilter(next);
                void loadListDetails(activeList.id, next, statusFilter);
              }}
              className="rounded-[4px] border border-border bg-background px-2.5 py-1.5 text-foreground"
            >
              <option value="">All priorities</option>
              <option value="high">High</option>
              <option value="normal">Normal</option>
              <option value="low">Low</option>
            </select>
            <select
              aria-label="Filter by purchase status"
              value={statusFilter}
              onChange={(e) => {
                const next = e.target.value as PurchaseStatus | "";
                setStatusFilter(next);
                void loadListDetails(activeList.id, priorityFilter, next);
              }}
              className="rounded-[4px] border border-border bg-background px-2.5 py-1.5 text-foreground"
            >
              <option value="">All statuses</option>
              <option value="planned">Planned</option>
              <option value="partially_purchased">Partially purchased</option>
              <option value="purchased">Purchased</option>
              <option value="excluded">Excluded</option>
            </select>
          </div>

          <ShoppingListTable
            items={items}
            currency={activeList.currency}
            archived={Boolean(archived)}
            busy={busy}
            onRecordPurchase={(it) => setPurchaseTarget(it)}
            onToggleExclude={(it) => void handleToggleExclude(it)}
            onDelete={(it) => void handleDeleteItem(it)}
          />

          <RecordPurchaseDialog
            key={purchaseTarget?.id ?? "closed"}
            open={purchaseTarget !== null}
            item={purchaseTarget}
            currency={activeList.currency}
            submitting={busy}
            onSubmit={(vals) => void handleRecordPurchase(vals)}
            onClose={() => setPurchaseTarget(null)}
          />

          <ShoppingListImportDialog
            open={importOpen}
            listId={activeList.id}
            version={activeList.version}
            submitting={busy}
            onImported={() => void loadListDetails(activeList.id, priorityFilter, statusFilter)}
            onClose={() => setImportOpen(false)}
          />
        </>
      ) : backendConfigured && !noticeMsg && !errorMsg ? (
        <ShoppingListEmptyState
          title="No room shopping list selected"
          description="Open a room-scoped shopping list at /projects/[projectId]/rooms/[roomId]/shopping-list or open an existing list by ID at /shopping-list/[listId]."
        />
      ) : null}
    </div>
  );
}
