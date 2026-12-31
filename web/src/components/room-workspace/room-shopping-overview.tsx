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
 * Authoritative room shopping list & purchase progress overview card.
 * Highlights single-source-of-truth budget linkage and honest PART 14.12 export gap.
 */
export function RoomShoppingOverview() {
  const { summary } = useRoomContext();
  const { room, shopping_summary, module_availability } = summary;
  const shoppingHref = `/projects/${room.project_id}/rooms/${room.room_id}/shopping-list`;
  const currency = safeCurrency(shopping_summary?.currency ?? room.currency);
  const mod = module_availability.shopping_list;
  const exportMod = module_availability.export_sharing;
  const pct =
    shopping_summary?.completion_percentage !== null &&
    shopping_summary?.completion_percentage !== undefined
      ? Math.max(0, Math.min(100, Number(shopping_summary.completion_percentage)))
      : null;

  return (
    <Card padding="md" elevation="sm" className="space-y-4 bg-surface">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div className="space-y-1">
          <p className="type-label text-primary">Shopping &amp; Purchases</p>
          <h2 className="type-h3 text-foreground">Room Shopping List</h2>
        </div>
        {shopping_summary?.linked_to_budget_plan ? (
          <Badge variant="success">Linked to Budget Plan</Badge>
        ) : null}
      </div>

      {shopping_summary && shopping_summary.has_shopping_list ? (
        <div className="space-y-3">
          {pct !== null ? (
            <div className="space-y-1.5">
              <div className="flex justify-between text-xs text-muted-foreground tabular-nums">
                <span>Quantity-based completion</span>
                <span className="font-medium text-foreground">
                  {shopping_summary.purchased_quantity} / {shopping_summary.planned_quantity} units ({pct.toFixed(0)}%)
                </span>
              </div>
              <div
                role="progressbar"
                aria-valuenow={Math.round(pct)}
                aria-valuemin={0}
                aria-valuemax={100}
                aria-label="Shopping list quantity completion"
                className="h-2.5 overflow-hidden rounded-full bg-secondary"
              >
                <div
                  className="h-full rounded-full bg-primary transition-all"
                  style={{ width: `${pct}%` }}
                />
              </div>
            </div>
          ) : null}

          <dl className="grid grid-cols-2 gap-3">
            <div className="rounded-lg border border-border bg-background/60 p-3">
              <dt className="text-[11px] text-muted-foreground">Remaining Est. Cost</dt>
              <dd className="font-sans text-base font-semibold text-foreground tabular-nums">
                {formatBudgetMoney(shopping_summary.projected_remaining_cost, currency)}
              </dd>
            </div>
            <div className="rounded-lg border border-border bg-background/60 p-3">
              <dt className="text-[11px] text-muted-foreground">Confirmed Spend</dt>
              <dd className="font-sans text-base font-semibold text-foreground tabular-nums">
                {formatBudgetMoney(shopping_summary.confirmed_actual_spend, currency)}
              </dd>
            </div>
          </dl>

          {shopping_summary.linked_to_budget_plan ? (
            <p className="type-caption text-muted-foreground">
              Synced with the room budget plan so confirmed purchases are never double-counted.
            </p>
          ) : null}
          {shopping_summary.outdated_offer_count > 0 ? (
            <p className="type-caption text-warning-foreground">
              {shopping_summary.outdated_offer_count} item(s) reference stale or unavailable retailer offers — review before purchasing.
            </p>
          ) : null}
        </div>
      ) : shopping_summary ? (
        <p className="type-body-sm text-muted-foreground">
          No shopping list exists for this room yet. You can create one directly from the catalogue or wishlist without completing AI customization first.
        </p>
      ) : (
        <WorkspaceAvailabilityNotice
          title="Shopping List"
          state={mod?.state ?? "unavailable"}
          message={mod?.message ?? "Shopping list progress is currently unavailable."}
        />
      )}

      {exportMod ? (
        <WorkspaceAvailabilityNotice
          title="Export & Secure Sharing"
          state={exportMod.state}
          message={exportMod.message}
        />
      ) : null}

      <div className="flex flex-wrap gap-2">
        <Link href={shoppingHref} className={buttonVariants({ variant: "primary", size: "sm" })}>
          <span>{shopping_summary?.has_shopping_list ? "Open Shopping List" : "Create Shopping List"}</span>
          <ArrowRightIcon />
        </Link>
        <Link href="/furniture/search" className={buttonVariants({ variant: "outline", size: "sm" })}>
          <span>Compare Retailer Offers</span>
        </Link>
      </div>
    </Card>
  );
}
