"use client";

import { Badge, Button } from "@/components/ui";
import {
  formatBudgetMoney,
  type BudgetCurrency,
  type BudgetItemResponse,
  type ExpenseStatus,
} from "@/types/budget";

export interface BudgetItemTableProps {
  readonly items: ReadonlyArray<BudgetItemResponse>;
  readonly currency: BudgetCurrency;
  readonly archived: boolean;
  readonly busy: boolean;
  readonly onUpdateStatus: (itemId: string, status: ExpenseStatus) => void;
  readonly onToggleLock?: (itemId: string, nextLocked: boolean) => void;
  readonly onFindAlternatives?: (itemId: string) => void;
  readonly onDeleteItem: (itemId: string) => void;
}

export function BudgetItemTable({
  items,
  currency,
  archived,
  busy,
  onUpdateStatus,
  onToggleLock,
  onFindAlternatives,
  onDeleteItem,
}: BudgetItemTableProps) {
  if (items.length === 0) {
    return (
      <div className="rounded-xl border border-dashed border-border bg-background/50 p-5 text-center text-xs text-muted-foreground">
        No budget items added yet. Use &ldquo;Add Expense Item&rdquo; to add a manual entry or linked catalogue product.
      </div>
    );
  }

  return (
    <div className="overflow-x-auto rounded-xl border border-border bg-surface">
      <table className="w-full min-w-[720px] text-left text-xs">
        <thead className="border-b border-border bg-secondary/40 text-muted-foreground">
          <tr>
            <th scope="col" className="px-3 py-2.5 font-semibold">Item</th>
            <th scope="col" className="px-3 py-2.5 font-semibold">Category</th>
            <th scope="col" className="px-3 py-2.5 font-semibold">Qty</th>
            <th scope="col" className="px-3 py-2.5 font-semibold">Estimated</th>
            <th scope="col" className="px-3 py-2.5 font-semibold">Actual</th>
            <th scope="col" className="px-3 py-2.5 font-semibold">Source / Freshness</th>
            <th scope="col" className="px-3 py-2.5 font-semibold">Status</th>
            <th scope="col" className="px-3 py-2.5 font-semibold">Actions</th>
          </tr>
        </thead>
        <tbody className="divide-y divide-border">
          {items.map((item) => (
            <tr key={item.id} className="align-middle">
              <td className="px-3 py-2.5">
                <p className="font-medium text-foreground">{item.item_name}</p>
                {item.outdated_design_association ? (
                  <p className="text-[11px] text-warning">
                    Linked to an earlier design revision
                  </p>
                ) : null}
              </td>
              <td className="px-3 py-2.5 text-muted-foreground">{item.category_name}</td>
              <td className="px-3 py-2.5 tabular-nums text-foreground">{item.quantity}</td>
              <td className="px-3 py-2.5 tabular-nums text-foreground">
                {formatBudgetMoney(item.estimated_line_total, currency)}
              </td>
              <td className="px-3 py-2.5 tabular-nums text-foreground">
                {formatBudgetMoney(item.actual_line_total, currency)}
              </td>
              <td className="px-3 py-2.5">
                <div className="flex flex-wrap gap-1">
                  <Badge variant="neutral">{item.price_source.replace(/_/g, " ")}</Badge>
                  {item.price_source === "catalogue_offer" ? (
                    <Badge variant={item.price_freshness === "fresh" ? "success" : "warning"}>
                      {item.price_freshness}
                    </Badge>
                  ) : null}
                </div>
              </td>
              <td className="px-3 py-2.5">
                <select
                  aria-label={`Expense status for ${item.item_name}`}
                  disabled={archived || busy}
                  value={item.expense_status}
                  onChange={(e) => onUpdateStatus(item.id, e.target.value as ExpenseStatus)}
                  className="rounded-[4px] border border-border bg-background px-2 py-1 text-xs text-foreground focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring"
                >
                  <option value="planned">Planned</option>
                  <option value="purchased">Purchased</option>
                  <option value="excluded">Excluded</option>
                </select>
              </td>
              <td className="px-3 py-2.5">
                <div className="flex flex-wrap gap-1.5">
                  {onFindAlternatives && item.expense_status === "planned" ? (
                    <Button
                      variant="outline"
                      size="sm"
                      disabled={busy}
                      onClick={() => onFindAlternatives(item.id)}
                      className="rounded-[4px]"
                    >
                      Find affordable alternatives
                    </Button>
                  ) : null}
                  {onToggleLock && item.expense_status === "planned" ? (
                    <Button
                      variant="outline"
                      size="sm"
                      disabled={archived || busy}
                      aria-pressed={item.is_locked}
                      onClick={() => onToggleLock(item.id, !item.is_locked)}
                      className="rounded-[4px]"
                    >
                      {item.is_locked ? "Unlock" : "Lock"}
                    </Button>
                  ) : null}
                  <Button
                    variant="outline"
                    size="sm"
                    disabled={archived || busy}
                    onClick={() => onDeleteItem(item.id)}
                    className="rounded-[4px]"
                  >
                    Remove
                  </Button>
                </div>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
