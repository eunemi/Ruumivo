"use client";

import { useCallback, useEffect, useState } from "react";
import { FormError } from "@/components/auth/form-error";
import { FormStatus } from "@/components/auth/form-status";
import { AddBudgetItemDialog } from "@/components/budget/add-budget-item-dialog";
import { BudgetAllocationEditor } from "@/components/budget/budget-allocation-editor";
import { BudgetAlternativePanel } from "@/components/budget/budget-alternative-panel";
import { BudgetItemTable } from "@/components/budget/budget-item-table";
import { BudgetOptimizationPanel } from "@/components/budget/budget-optimization-panel";
import { BudgetPriceRefreshDialog } from "@/components/budget/budget-price-refresh-dialog";
import { BudgetSummaryPanel } from "@/components/budget/budget-summary-panel";
import { FurnitureAlternativeComparison } from "@/components/budget/furniture-alternative-comparison";
import { OptimizationPreviewDialog } from "@/components/budget/optimization-preview-dialog";
import { Badge, Button } from "@/components/ui";
import type {
  BudgetAllocationResponse,
  BudgetItemResponse,
  BudgetPlanResponse,
  BudgetSummaryResponse,
  ExpenseStatus,
  PaginatedBudgetItemsResponse,
  PriceRefreshProposal,
  PriceRefreshResponse,
} from "@/types/budget";
import type {
  AlternativePreviewResponse,
  BudgetAlternativeCandidate,
  BudgetAlternativesResponse,
  OptimizationPreviewResponse,
  RecommendationMode,
} from "@/types/budget-alternatives";

export interface RoomBudgetPlannerProps {
  readonly projectId: string;
  readonly roomId: string;
  readonly backendConfigured: boolean;
}

function extractError(payload: unknown, fallback: string): string {
  if (payload && typeof payload === "object" && "error" in payload) {
    const err = (payload as { error?: { message?: unknown } }).error;
    if (err && typeof err.message === "string" && err.message.trim()) return err.message;
  }
  return fallback;
}

/**
 * Interactive Room Budget Planner Workspace (PART 14.7).
 * Consumes authoritative server Decimal totals via `/api/budget/*` CSRF-guarded proxies.
 * Never fabricates financial figures, exchange rates, or paid AI calls.
 */
export function RoomBudgetPlanner({
  projectId,
  roomId,
  backendConfigured,
}: RoomBudgetPlannerProps) {
  const [plans, setPlans] = useState<ReadonlyArray<BudgetPlanResponse>>([]);
  const [activePlanId, setActivePlanId] = useState<string | null>(null);
  const [summary, setSummary] = useState<BudgetSummaryResponse | null>(null);
  const [allocations, setAllocations] = useState<ReadonlyArray<BudgetAllocationResponse>>([]);
  const [items, setItems] = useState<ReadonlyArray<BudgetItemResponse>>([]);
  const [proposals, setProposals] = useState<ReadonlyArray<PriceRefreshProposal>>([]);

  const [addOpen, setAddOpen] = useState(false);
  const [refreshOpen, setRefreshOpen] = useState(false);
  const [altData, setAltData] = useState<BudgetAlternativesResponse | null>(null);
  const [altLoading, setAltLoading] = useState(false);
  const [altItemId, setAltItemId] = useState<string | null>(null);
  const [altMode, setAltMode] = useState<RecommendationMode>("best_overall");
  const [previewImpact, setPreviewImpact] = useState<BudgetAlternativeCandidate | null>(null);
  const [optPreview, setOptPreview] = useState<OptimizationPreviewResponse | null>(null);
  const [optOpen, setOptOpen] = useState(false);
  const [busy, setBusy] = useState(false);
  const [noticeMsg, setNoticeMsg] = useState<string | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const loadPlanDetails = useCallback(async (planId: string) => {
    const [sumRes, allocRes, itemsRes] = await Promise.all([
      fetch(`/api/budget/plans/${encodeURIComponent(planId)}/summary`, { cache: "no-store" }),
      fetch(`/api/budget/plans/${encodeURIComponent(planId)}/allocations`, { cache: "no-store" }),
      fetch(`/api/budget/plans/${encodeURIComponent(planId)}/items`, { cache: "no-store" }),
    ]);
    if (sumRes.ok) setSummary((await sumRes.json()) as BudgetSummaryResponse);
    if (allocRes.ok) setAllocations((await allocRes.json()) as BudgetAllocationResponse[]);
    if (itemsRes.ok) {
      const body = (await itemsRes.json()) as PaginatedBudgetItemsResponse;
      setItems(body.items);
    }
  }, []);

  useEffect(() => {
    if (!backendConfigured) return;
    let cancelled = false;
    async function init() {
      try {
        const res = await fetch(
          `/api/budget/projects/${encodeURIComponent(projectId)}/rooms/${encodeURIComponent(roomId)}/budget-plans`,
          { method: "GET", cache: "no-store" },
        );
        if (cancelled) return;
        const payload = (await res.json().catch(() => null)) as unknown;
        if (res.status === 503) {
          setNoticeMsg(
            extractError(
              payload,
              "Room budget planner is unavailable pending live database migration execution.",
            ),
          );
          return;
        }
        if (!res.ok) {
          setErrorMsg(extractError(payload, "Could not load room budget plans."));
          return;
        }
        const list = payload as BudgetPlanResponse[];
        setPlans(list);
        if (list[0]) {
          setActivePlanId(list[0].id);
          await loadPlanDetails(list[0].id);
        }
      } catch {
        if (!cancelled) setErrorMsg("Unable to reach the room budget backend.");
      }
    }
    void init();
    return () => {
      cancelled = true;
    };
  }, [backendConfigured, loadPlanDetails, projectId, roomId]);

  const activePlan = plans.find((p) => p.id === activePlanId) ?? null;

  const handleSaveAllocations = async (
    rows: ReadonlyArray<{ category_id: string; allocated_amount: string }>,
  ) => {
    if (!activePlan) return;
    setBusy(true);
    setErrorMsg(null);
    try {
      const res = await fetch(`/api/budget/plans/${encodeURIComponent(activePlan.id)}/allocations`, {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        cache: "no-store",
        body: JSON.stringify({ expected_version: activePlan.version, allocations: rows }),
      });
      if (!res.ok) {
        const p = (await res.json().catch(() => null)) as unknown;
        setErrorMsg(extractError(p, "Failed to save allocations."));
        return;
      }
      await loadPlanDetails(activePlan.id);
    } finally {
      setBusy(false);
    }
  };

  const handleAddItem = async (body: {
    category_id: string;
    item_name: string;
    quantity: number;
    estimated_unit_price: string | null;
    actual_unit_price: string | null;
  }) => {
    if (!activePlan) return;
    setBusy(true);
    setErrorMsg(null);
    try {
      const res = await fetch(`/api/budget/plans/${encodeURIComponent(activePlan.id)}/items`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        cache: "no-store",
        body: JSON.stringify({ expected_version: activePlan.version, ...body }),
      });
      if (!res.ok) {
        const p = (await res.json().catch(() => null)) as unknown;
        setErrorMsg(extractError(p, "Failed to add budget item."));
        return;
      }
      setAddOpen(false);
      await loadPlanDetails(activePlan.id);
    } finally {
      setBusy(false);
    }
  };

  const handleUpdateStatus = async (itemId: string, expense_status: ExpenseStatus) => {
    if (!activePlan) return;
    setBusy(true);
    try {
      const res = await fetch(
        `/api/budget/plans/${encodeURIComponent(activePlan.id)}/items/${encodeURIComponent(itemId)}`,
        {
          method: "PATCH",
          headers: { "Content-Type": "application/json" },
          cache: "no-store",
          body: JSON.stringify({ expected_version: activePlan.version, expense_status }),
        },
      );
      if (res.ok) await loadPlanDetails(activePlan.id);
    } finally {
      setBusy(false);
    }
  };

  const handleDeleteItem = async (itemId: string) => {
    if (!activePlan) return;
    setBusy(true);
    try {
      const res = await fetch(
        `/api/budget/plans/${encodeURIComponent(activePlan.id)}/items/${encodeURIComponent(itemId)}?expected_version=${activePlan.version}`,
        { method: "DELETE", cache: "no-store" },
      );
      if (res.ok) await loadPlanDetails(activePlan.id);
    } finally {
      setBusy(false);
    }
  };

  const handlePreviewRefresh = async () => {
    if (!activePlan) return;
    setBusy(true);
    try {
      const res = await fetch(`/api/budget/plans/${encodeURIComponent(activePlan.id)}/price-refresh`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        cache: "no-store",
        body: JSON.stringify({ apply: false }),
      });
      if (res.ok) {
        const body = (await res.json()) as PriceRefreshResponse;
        setProposals(body.proposals);
        setRefreshOpen(true);
      }
    } finally {
      setBusy(false);
    }
  };

  const handleApplyRefresh = async (itemIds: ReadonlyArray<string>) => {
    if (!activePlan) return;
    setBusy(true);
    try {
      const res = await fetch(`/api/budget/plans/${encodeURIComponent(activePlan.id)}/price-refresh`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        cache: "no-store",
        body: JSON.stringify({ apply: true, expected_version: activePlan.version, item_ids: itemIds }),
      });
      if (res.ok) {
        setRefreshOpen(false);
        await loadPlanDetails(activePlan.id);
      }
    } finally {
      setBusy(false);
    }
  };

  const handleToggleLock = async (itemId: string, nextLocked: boolean) => {
    if (!activePlan) return;
    setBusy(true);
    setErrorMsg(null);
    try {
      const res = await fetch(
        `/api/budget/plans/${encodeURIComponent(activePlan.id)}/items/${encodeURIComponent(itemId)}`,
        {
          method: "PATCH",
          headers: { "Content-Type": "application/json" },
          cache: "no-store",
          body: JSON.stringify({ expected_version: activePlan.version, is_locked: nextLocked }),
        },
      );
      if (!res.ok) {
        const p = (await res.json().catch(() => null)) as unknown;
        setErrorMsg(extractError(p, "Failed to update item lock state."));
        return;
      }
      await loadPlanDetails(activePlan.id);
    } finally {
      setBusy(false);
    }
  };

  const fetchAlternatives = async (
    itemId: string,
    mode: RecommendationMode,
    extra?: { maxItemPrice?: string; desiredSavings?: string; onlyLowerPrice?: boolean },
  ) => {
    if (!activePlan) return;
    setAltItemId(itemId);
    setAltMode(mode);
    setAltLoading(true);
    setErrorMsg(null);
    try {
      const params = new URLSearchParams({ mode });
      if (extra?.maxItemPrice?.trim()) params.set("max_item_price", extra.maxItemPrice.trim());
      if (extra?.desiredSavings?.trim()) params.set("desired_savings", extra.desiredSavings.trim());
      if (extra?.onlyLowerPrice) params.set("only_lower_price", "true");
      const res = await fetch(
        `/api/budget/plans/${encodeURIComponent(activePlan.id)}/items/${encodeURIComponent(itemId)}/alternatives?${params.toString()}`,
        { method: "GET", cache: "no-store" },
      );
      const payload = (await res.json().catch(() => null)) as unknown;
      if (!res.ok) {
        setErrorMsg(extractError(payload, "Could not load furniture alternatives."));
        return;
      }
      setAltData(payload as BudgetAlternativesResponse);
    } finally {
      setAltLoading(false);
    }
  };

  const handlePreviewAlternativeImpact = async (candidate: BudgetAlternativeCandidate) => {
    if (!activePlan || !altItemId) return;
    setBusy(true);
    setErrorMsg(null);
    try {
      const res = await fetch(
        `/api/budget/plans/${encodeURIComponent(activePlan.id)}/alternatives/preview`,
        {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          cache: "no-store",
          body: JSON.stringify({
            item_id: altItemId,
            product_id: candidate.product_id,
            variant_id: candidate.variant_id,
            retailer_offer_id: candidate.retailer_offer_id,
          }),
        },
      );
      const payload = (await res.json().catch(() => null)) as unknown;
      if (!res.ok) {
        setErrorMsg(extractError(payload, "Failed to preview alternative budget impact."));
        return;
      }
      const body = payload as AlternativePreviewResponse;
      setPreviewImpact(body.candidate);
    } finally {
      setBusy(false);
    }
  };

  const handleConfirmAlternativeReplace = async (candidate: BudgetAlternativeCandidate) => {
    if (!activePlan || !altItemId) return;
    setBusy(true);
    setErrorMsg(null);
    try {
      const res = await fetch(
        `/api/budget/plans/${encodeURIComponent(activePlan.id)}/alternatives/apply`,
        {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          cache: "no-store",
          body: JSON.stringify({
            expected_version: activePlan.version,
            item_id: altItemId,
            product_id: candidate.product_id,
            variant_id: candidate.variant_id,
            retailer_offer_id: candidate.retailer_offer_id,
            confirm_replacement: true,
          }),
        },
      );
      const payload = (await res.json().catch(() => null)) as unknown;
      if (!res.ok) {
        setErrorMsg(extractError(payload, "Failed to replace budget item."));
        return;
      }
      setAltData(null);
      setAltItemId(null);
      await loadPlanDetails(activePlan.id);
    } finally {
      setBusy(false);
    }
  };

  const handlePreviewOptimization = async (opts: {
    readonly targetBudget: string | null;
    readonly desiredTotalSavings: string | null;
    readonly mode: RecommendationMode;
  }) => {
    if (!activePlan) return;
    setBusy(true);
    setErrorMsg(null);
    try {
      const res = await fetch(
        `/api/budget/plans/${encodeURIComponent(activePlan.id)}/optimization/preview`,
        {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          cache: "no-store",
          body: JSON.stringify({
            target_budget: opts.targetBudget,
            desired_total_savings: opts.desiredTotalSavings,
            mode: opts.mode,
            preserve_locked: true,
          }),
        },
      );
      const payload = (await res.json().catch(() => null)) as unknown;
      if (!res.ok) {
        setErrorMsg(extractError(payload, "Failed to generate optimization preview."));
        return;
      }
      setOptPreview(payload as OptimizationPreviewResponse);
      setOptOpen(true);
    } finally {
      setBusy(false);
    }
  };

  const handleApplyOptimization = async (
    selected: ReadonlyArray<{
      readonly item_id: string;
      readonly product_id: string;
      readonly variant_id: string;
      readonly retailer_offer_id: string;
    }>,
  ) => {
    if (!activePlan) return;
    setBusy(true);
    setErrorMsg(null);
    try {
      const res = await fetch(
        `/api/budget/plans/${encodeURIComponent(activePlan.id)}/optimization/apply`,
        {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          cache: "no-store",
          body: JSON.stringify({
            expected_version: activePlan.version,
            substitutions: selected,
            confirm_apply: true,
          }),
        },
      );
      const payload = (await res.json().catch(() => null)) as unknown;
      if (!res.ok) {
        setErrorMsg(extractError(payload, "Could not apply budget substitutions."));
        return;
      }
      setOptOpen(false);
      setOptPreview(null);
      await loadPlanDetails(activePlan.id);
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="space-y-5">
      <header className="space-y-2 border-b border-border pb-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <p className="type-label text-primary">Furnishing Finance</p>
            <h1 className="type-h1 text-foreground">Room Budget Planner</h1>
          </div>
          {activePlan ? (
            <Badge variant={activePlan.status === "archived" ? "warning" : "neutral"}>
              {activePlan.status} · {activePlan.currency}
            </Badge>
          ) : null}
        </div>
        <p className="type-body-sm text-muted-foreground">
          Server-verified Decimal budget calculations linked to real catalogue offers. Zero paid AI requests.
        </p>
      </header>

      {!backendConfigured ? (
        <FormStatus
          tone="info"
          title="Backend not configured"
          message="RUUMIVO_API_BASE_URL is not set in this environment. No fabricated budget figures are displayed."
        />
      ) : null}
      {noticeMsg ? <FormStatus tone="warning" title="Budget planner unavailable" message={noticeMsg} /> : null}
      {errorMsg ? <FormError title="Budget action failed" message={errorMsg} /> : null}

      {activePlan && summary ? (
        <>
          <div className="flex flex-wrap gap-2">
            <Button
              variant="primary"
              size="sm"
              disabled={activePlan.status === "archived" || busy}
              onClick={() => setAddOpen(true)}
              className="rounded-[4px]"
            >
              Add Expense Item
            </Button>
            <Button
              variant="outline"
              size="sm"
              disabled={activePlan.status === "archived" || busy}
              onClick={() => void handlePreviewRefresh()}
              className="rounded-[4px]"
            >
              Preview Price Refresh
            </Button>
          </div>

          <BudgetSummaryPanel summary={summary} />
          <BudgetOptimizationPanel
            currency={activePlan.currency}
            lockedCount={items.filter((i) => i.is_locked).length}
            purchasedCount={items.filter((i) => i.expense_status === "purchased").length}
            archived={activePlan.status === "archived"}
            busy={busy}
            onOptimize={(opts) => void handlePreviewOptimization(opts)}
          />
          <BudgetAllocationEditor
            allocations={allocations}
            currency={activePlan.currency}
            archived={activePlan.status === "archived"}
            busy={busy}
            onSave={(rows) => void handleSaveAllocations(rows)}
          />
          <BudgetItemTable
            items={items}
            currency={activePlan.currency}
            archived={activePlan.status === "archived"}
            busy={busy}
            onUpdateStatus={(id, st) => void handleUpdateStatus(id, st)}
            onToggleLock={(id, next) => void handleToggleLock(id, next)}
            onFindAlternatives={(id) => void fetchAlternatives(id, altMode)}
            onDeleteItem={(id) => void handleDeleteItem(id)}
          />
          <BudgetAlternativePanel
            data={altData}
            loading={altLoading}
            archived={activePlan.status === "archived"}
            busy={busy}
            onChangeMode={(mode) => {
              if (altItemId) void fetchAlternatives(altItemId, mode);
            }}
            onFilterChange={(f) => {
              if (altItemId) void fetchAlternatives(altItemId, altMode, f);
            }}
            onPreviewImpact={(c) => void handlePreviewAlternativeImpact(c)}
            onConfirmReplace={(c) => void handleConfirmAlternativeReplace(c)}
            onClose={() => {
              setAltData(null);
              setAltItemId(null);
            }}
          />

          <FurnitureAlternativeComparison
            open={previewImpact !== null && altData !== null}
            currentItem={altData?.current_item ?? null}
            candidate={previewImpact}
            onClose={() => setPreviewImpact(null)}
          />
          <OptimizationPreviewDialog
            key={
              optPreview
                ? `${optPreview.budget_plan_id}-${optPreview.session_version}-${optPreview.proposed_projected_expenditure}`
                : "opt-closed"
            }
            open={optOpen}
            preview={optPreview}
            applying={busy}
            archived={activePlan.status === "archived"}
            onApply={(sel) => void handleApplyOptimization(sel)}
            onClose={() => setOptOpen(false)}
          />

          <AddBudgetItemDialog
            open={addOpen}
            currency={activePlan.currency}
            categories={allocations.map((a) => ({ id: a.category_id, name: a.category_name }))}
            submitting={busy}
            onSubmit={(body) => void handleAddItem(body)}
            onClose={() => setAddOpen(false)}
          />
          <BudgetPriceRefreshDialog
            open={refreshOpen}
            proposals={proposals}
            applying={busy}
            onApply={(ids) => void handleApplyRefresh(ids)}
            onClose={() => setRefreshOpen(false)}
          />
        </>
      ) : backendConfigured && !noticeMsg && !errorMsg ? (
        <div className="rounded-xl border border-dashed border-border bg-background/50 p-6 text-center text-sm text-muted-foreground">
          No budget plans found for this room yet.
        </div>
      ) : null}
    </div>
  );
}
