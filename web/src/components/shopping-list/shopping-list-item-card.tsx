"use client";

import { Badge, Button } from "@/components/ui";
import { PurchaseStatusControl } from "@/components/shopping-list/purchase-status-control";
import { formatBudgetMoney, type BudgetCurrency } from "@/types/budget";
import type { ShoppingListItemResponse } from "@/types/shopping-list";

export interface ShoppingListItemCardProps {
  readonly item: ShoppingListItemResponse;
  readonly currency: BudgetCurrency;
  readonly archived: boolean;
  readonly busy: boolean;
  readonly onRecordPurchase: (item: ShoppingListItemResponse) => void;
  readonly onToggleExclude: (item: ShoppingListItemResponse) => void;
  readonly onDelete: (item: ShoppingListItemResponse) => void;
}

export function ShoppingListItemCard({
  item,
  currency,
  archived,
  busy,
  onRecordPurchase,
  onToggleExclude,
  onDelete,
}: ShoppingListItemCardProps) {
  const canOpenRetailer =
    item.is_available_in_catalogue &&
    item.retailer_url_verified &&
    typeof item.retailer_url === "string" &&
    item.retailer_url.startsWith("https://");

  return (
    <article className="space-y-2.5 rounded-xl border border-border bg-surface p-3.5 text-xs">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div className="min-w-0 space-y-0.5">
          <div className="flex flex-wrap items-center gap-1.5">
            <h4 className="font-semibold text-foreground">{item.item_name}</h4>
            <Badge variant={item.priority === "high" ? "accent" : "neutral"}>{item.priority}</Badge>
            {item.price_freshness === "stale" ? <Badge variant="warning">Stale price</Badge> : null}
          </div>
          <p className="text-muted-foreground">
            {[item.category_name, item.variant_name, item.retailer_name].filter(Boolean).join(" · ") || "Manual item"}
          </p>
          {!item.is_available_in_catalogue ? (
            <p className="text-[11px] text-warning">{item.unavailable_reason}</p>
          ) : null}
        </div>
        <PurchaseStatusControl
          status={item.purchase_status}
          purchasedQuantity={item.purchased_quantity}
          requestedQuantity={item.quantity}
        />
      </div>

      <dl className="grid grid-cols-2 gap-2 tabular-nums text-[11px] sm:grid-cols-4">
        <div>
          <dt className="text-muted-foreground">Est. unit</dt>
          <dd className="font-medium text-foreground">{formatBudgetMoney(item.estimated_unit_price, currency)}</dd>
        </div>
        <div>
          <dt className="text-muted-foreground">Est. remaining</dt>
          <dd className="font-medium text-foreground">{formatBudgetMoney(item.estimated_remaining_expenditure, currency)}</dd>
        </div>
        <div>
          <dt className="text-muted-foreground">Confirmed spent</dt>
          <dd className="font-medium text-foreground">
            {formatBudgetMoney(item.confirmed_purchase_expenditure, currency)}
            {item.has_unknown_purchase_cost ? " *" : ""}
          </dd>
        </div>
        <div>
          <dt className="text-muted-foreground">Remaining qty</dt>
          <dd className="font-medium text-foreground">{item.remaining_quantity}</dd>
        </div>
      </dl>

      <div className="flex flex-wrap gap-1.5 border-t border-border pt-2">
        {canOpenRetailer && item.retailer_url ? (
          <a
            href={item.retailer_url}
            target="_blank"
            rel="noopener noreferrer nofollow ugc"
            className="inline-flex min-h-8 items-center rounded-[4px] border border-primary bg-primary px-2.5 text-xs font-medium text-primary-foreground hover:bg-primary-hover"
          >
            View at Retailer ↗
          </a>
        ) : null}
        <Button
          variant="outline"
          size="sm"
          disabled={archived || busy || item.remaining_quantity === 0 || item.purchase_status === "excluded"}
          onClick={() => onRecordPurchase(item)}
          className="rounded-[4px]"
        >
          Record purchase
        </Button>
        <Button
          variant="outline"
          size="sm"
          disabled={archived || busy}
          onClick={() => onToggleExclude(item)}
          className="rounded-[4px]"
        >
          {item.purchase_status === "excluded" ? "Restore" : "Exclude"}
        </Button>
        <Button
          variant="outline"
          size="sm"
          disabled={archived || busy || item.purchase_records.length > 0}
          onClick={() => onDelete(item)}
          className="rounded-[4px]"
        >
          Remove
        </Button>
      </div>
    </article>
  );
}
