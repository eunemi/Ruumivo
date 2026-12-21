"use client";

import { ShoppingListItemCard } from "@/components/shopping-list/shopping-list-item-card";
import { ShoppingListEmptyState } from "@/components/shopping-list/shopping-list-empty-state";
import type { BudgetCurrency } from "@/types/budget";
import type { ShoppingListItemResponse } from "@/types/shopping-list";

export interface ShoppingListTableProps {
  readonly items: ReadonlyArray<ShoppingListItemResponse>;
  readonly currency: BudgetCurrency;
  readonly archived: boolean;
  readonly busy: boolean;
  readonly onRecordPurchase: (item: ShoppingListItemResponse) => void;
  readonly onToggleExclude: (item: ShoppingListItemResponse) => void;
  readonly onDelete: (item: ShoppingListItemResponse) => void;
}

export function ShoppingListTable({
  items,
  currency,
  archived,
  busy,
  onRecordPurchase,
  onToggleExclude,
  onDelete,
}: ShoppingListTableProps) {
  if (items.length === 0) return <ShoppingListEmptyState />;
  return (
    <div className="space-y-3">
      {items.map((it) => (
        <ShoppingListItemCard
          key={it.id}
          item={it}
          currency={currency}
          archived={archived}
          busy={busy}
          onRecordPurchase={onRecordPurchase}
          onToggleExclude={onToggleExclude}
          onDelete={onDelete}
        />
      ))}
    </div>
  );
}
