"use client";

import Link from "next/link";
import { ArrowRightIcon } from "@/components/dashboard/dashboard-icons";
import { useRoomContext } from "@/components/room-workspace/room-context-provider";
import { WorkspaceAvailabilityNotice } from "@/components/room-workspace/workspace-availability-notice";
import { Badge, Card, buttonVariants } from "@/components/ui";
import { formatBudgetMoney, type BudgetCurrency } from "@/types/budget";

function safeCurrency(code: string | null | undefined): BudgetCurrency {
  if (
    code === "INR" ||
    code === "USD" ||
    code === "EUR" ||
    code === "GBP" ||
    code === "AED" ||
    code === "SGD"
  ) {
    return code;
  }
  return "INR";
}

/**
 * Authoritative room budget overview card distinguishing zero values from unavailable data.
 */
export function RoomBudgetOverview() {
  const { summary } = useRoomContext();
  const { room, budget_summary, module_availability } = summary;
  const budgetHref = `/projects/${room.project_id}/rooms/${room.room_id}/budget`;
  const currency = safeCurrency(budget_summary?.currency ?? room.currency);
  const mod = module_availability.budget_planner;

  return (
    <Card padding="md" elevation="sm" className="space-y-4 bg-surface">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div className="space-y-1">
          <p className="type-label text-primary">Budget Planner</p>
          <h2 className="type-h3 text-foreground">Furnishing Budget Status</h2>
        </div>
        {budget_summary?.has_budget_plan ? (
          <Badge variant={budget_summary.over_budget ? "error" : "success"}>
            {budget_summary.over_budget ? "Over Budget" : "Within Budget"}
          </Badge>
        ) : null}
      </div>

      {budget_summary && budget_summary.has_budget_plan ? (
        <>
          <dl className="grid grid-cols-2 gap-3">
            <div className="rounded-lg border border-border bg-background/60 p-3">
              <dt className="text-[11px] text-muted-foreground">Target Budget</dt>
              <dd className="font-sans text-base font-semibold text-foreground tabular-nums">
                {formatBudgetMoney(budget_summary.total_budget, currency)}
              </dd>
            </div>
            <div className="rounded-lg border border-border bg-background/60 p-3">
              <dt className="text-[11px] text-muted-foreground">Projected Total</dt>
              <dd className="font-sans text-base font-semibold text-foreground tabular-nums">
                {formatBudgetMoney(budget_summary.projected_total_expenditure, currency)}
              </dd>
            </div>
            <div className="rounded-lg border border-border bg-background/60 p-3">
              <dt className="text-[11px] text-muted-foreground">Confirmed Spend</dt>
              <dd className="font-sans text-base font-semibold text-foreground tabular-nums">
                {formatBudgetMoney(budget_summary.confirmed_actual_expenditure, currency)}
              </dd>
            </div>
            <div className="rounded-lg border border-border bg-background/60 p-3">
              <dt className="text-[11px] text-muted-foreground">Remaining</dt>
              <dd className="font-sans text-base font-semibold text-foreground tabular-nums">
                {formatBudgetMoney(budget_summary.remaining_budget, currency)}
              </dd>
            </div>
          </dl>
          {budget_summary.has_unknown_prices ? (
            <p className="type-caption text-warning-foreground">
              One or more budget items have unknown pricing — totals reflect only recorded amounts.
            </p>
          ) : null}
        </>
      ) : budget_summary ? (
        <p className="type-body-sm text-muted-foreground">
          No room budget plan has been created yet. You can start budgeting before generating AI designs.
        </p>
      ) : (
        <WorkspaceAvailabilityNotice
          title="Budget Planner"
          state={mod?.state ?? "unavailable"}
          message={mod?.message ?? "Budget totals are currently unavailable."}
        />
      )}

      <Link href={budgetHref} className={buttonVariants({ variant: "primary", size: "sm" })}>
        <span>{budget_summary?.has_budget_plan ? "Open Budget Planner" : "Configure Room Budget"}</span>
        <ArrowRightIcon />
      </Link>
    </Card>
  );
}
