"use client";

import { FormStatus } from "@/components/auth/form-status";
import { Badge, Button, Input } from "@/components/ui";
import { formatMoneyEstimate, getPriceIssueLabel } from "@/lib/designer/hotspots";
import type { DesignFurnishingSummaryResponse } from "@/types/furniture-recommendations";
import type { SupportedPublicCurrency } from "@/types/public-catalogue";

export interface DesignFurnishingSummaryProps {
  readonly recognizedCount: number;
  readonly matchedCount: number;
  readonly unmatchedCount: number;
  readonly selectedCount: number;
  readonly currency: SupportedPublicCurrency;
  readonly budgetInput: string;
  readonly summary: DesignFurnishingSummaryResponse | null;
  readonly isEstimating: boolean;
  readonly isRefreshing: boolean;
  readonly estimateError: string | null;
  readonly onChangeCurrency: (currency: SupportedPublicCurrency) => void;
  readonly onChangeBudget: (val: string) => void;
  readonly onRefreshMatches: () => void;
  readonly onClearSelection: (objectId: string) => void;
}

const CURRENCIES: ReadonlyArray<SupportedPublicCurrency> = [
  "INR",
  "USD",
  "EUR",
  "GBP",
];

/**
 * Read-only furnishing summary backed strictly by server-calculated `Decimal` estimates.
 * Keeps selected alternatives strictly separate from AI-generated room image editing.
 */
export function DesignFurnishingSummary({
  recognizedCount,
  matchedCount,
  unmatchedCount,
  selectedCount,
  currency,
  budgetInput,
  summary,
  isEstimating,
  isRefreshing,
  estimateError,
  onChangeCurrency,
  onChangeBudget,
  onRefreshMatches,
  onClearSelection,
}: DesignFurnishingSummaryProps) {
  const subtotalText = summary
    ? (formatMoneyEstimate(summary.estimated_subtotal, summary.currency) ??
      `${summary.currency} 0`)
    : null;
  const remainingText =
    summary && summary.remaining_budget !== null
      ? formatMoneyEstimate(summary.remaining_budget, summary.currency)
      : null;

  return (
    <div className="space-y-5 rounded-xl border border-border bg-secondary/25 p-4 sm:p-5">
      <div className="flex flex-col justify-between gap-4 border-b border-border pb-4 md:flex-row md:items-end">
        <div className="space-y-1">
          <p className="type-label text-primary">Furnishing Estimate</p>
          <h3 className="type-h3 text-foreground">
            Estimated Selected Furniture Summary
          </h3>
          <p className="type-caption text-muted-foreground">
            Choose one catalogue alternative per recognized item. Selections do
            not edit your generated design image.
          </p>
        </div>

        <div className="flex flex-col gap-3 sm:flex-row sm:items-end">
          <div className="space-y-1">
            <label
              htmlFor="shop-currency-select"
              className="type-caption font-medium text-foreground"
            >
              Currency
            </label>
            <select
              id="shop-currency-select"
              value={currency}
              onChange={(e) =>
                onChangeCurrency(e.target.value as SupportedPublicCurrency)
              }
              className="h-10 rounded-[4px] border border-border bg-surface px-2.5 text-sm text-foreground focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring"
            >
              {CURRENCIES.map((cur) => (
                <option key={cur} value={cur}>
                  {cur}
                </option>
              ))}
            </select>
          </div>
          <Input
            id="shop-budget-input"
            label={`Max budget (${currency})`}
            type="text"
            inputMode="decimal"
            placeholder="Optional"
            value={budgetInput}
            onChange={(e) => onChangeBudget(e.target.value)}
            containerClassName="w-full sm:w-44"
          />
          <Button
            variant="secondary"
            size="sm"
            onClick={onRefreshMatches}
            disabled={isRefreshing}
            className="min-h-10 shrink-0 rounded-[4px]"
          >
            {isRefreshing ? "Refreshing…" : "Refresh Catalogue Matches"}
          </Button>
        </div>
      </div>

      <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
        <div className="rounded-lg border border-border bg-surface p-3">
          <p className="type-caption text-muted-foreground">Recognized items</p>
          <p className="mt-1 font-sans text-xl font-semibold text-foreground tabular-nums">
            {recognizedCount}
          </p>
        </div>
        <div className="rounded-lg border border-border bg-surface p-3">
          <p className="type-caption text-muted-foreground">
            With eligible matches
          </p>
          <p className="mt-1 font-sans text-xl font-semibold text-foreground tabular-nums">
            {matchedCount}
          </p>
        </div>
        <div className="rounded-lg border border-border bg-surface p-3">
          <p className="type-caption text-muted-foreground">
            Without suitable match
          </p>
          <p className="mt-1 font-sans text-xl font-semibold text-foreground tabular-nums">
            {unmatchedCount}
          </p>
        </div>
        <div className="rounded-lg border border-border bg-surface p-3">
          <p className="type-caption text-muted-foreground">
            Selected alternatives
          </p>
          <p className="mt-1 font-sans text-xl font-semibold text-foreground tabular-nums">
            {selectedCount}
          </p>
        </div>
      </div>

      {estimateError ? (
        <FormStatus
          tone="warning"
          title="Could not verify subtotal"
          message={estimateError}
        />
      ) : null}

      {selectedCount === 0 ? (
        <p className="type-body-sm text-muted-foreground">
          No catalogue alternatives selected yet. Use &ldquo;Select for
          Estimate&rdquo; on any recommended product card to calculate a
          server-verified subtotal in {currency}.
        </p>
      ) : summary ? (
        <div className="space-y-4">
          <ul className="divide-y divide-border rounded-lg border border-border bg-surface">
            {summary.selections.map((sel) => {
              const issueLabel = getPriceIssueLabel(sel.price_issue);
              const priceLabel = formatMoneyEstimate(
                sel.unit_price,
                sel.currency,
              );
              return (
                <li
                  key={sel.object_id}
                  className="flex flex-col justify-between gap-2 p-3 sm:flex-row sm:items-center"
                >
                  <div className="min-w-0 space-y-0.5">
                    <p className="font-sans text-sm font-semibold text-foreground">
                      {sel.object_label ?? sel.object_id} →{" "}
                      {sel.product_name ?? "Unavailable product"}
                    </p>
                    <p className="type-caption text-muted-foreground">
                      {sel.variant_name ?? "Selected variant"}
                      {sel.retailer_name ? ` · ${sel.retailer_name}` : ""}
                    </p>
                    {issueLabel ? (
                      <Badge variant="warning">{issueLabel}</Badge>
                    ) : null}
                  </div>
                  <div className="flex shrink-0 items-center gap-3">
                    <span className="font-sans text-sm font-semibold text-foreground tabular-nums">
                      {sel.included_in_subtotal && priceLabel
                        ? priceLabel
                        : priceLabel
                          ? `${priceLabel} (excl.)`
                          : "—"}
                    </span>
                    <button
                      type="button"
                      onClick={() => onClearSelection(sel.object_id)}
                      className="min-h-9 rounded-[4px] border border-border px-2.5 text-xs font-medium text-foreground hover:bg-secondary focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring"
                    >
                      Remove
                    </button>
                  </div>
                </li>
              );
            })}
          </ul>

          <div className="flex flex-col justify-between gap-3 rounded-lg border border-border bg-surface p-4 sm:flex-row sm:items-center">
            <div className="space-y-1">
              <div className="flex flex-wrap items-center gap-2">
                <span className="type-label text-foreground">
                  Estimated Subtotal ({summary.currency})
                </span>
                {summary.is_subtotal_incomplete ? (
                  <Badge variant="warning">Incomplete estimate</Badge>
                ) : (
                  <Badge variant="success">Fresh prices verified</Badge>
                )}
              </div>
              <p className="type-caption text-muted-foreground">
                {summary.priced_selection_count} priced
                {summary.unknown_or_stale_price_count > 0
                  ? ` · ${summary.unknown_or_stale_price_count} unknown or stale`
                  : ""}
                {summary.ineligible_selection_count > 0
                  ? ` · ${summary.ineligible_selection_count} ineligible`
                  : ""}
              </p>
            </div>
            <div className="text-left sm:text-right">
              <p className="font-sans text-2xl font-semibold text-foreground tabular-nums">
                {isEstimating ? "Calculating…" : subtotalText}
              </p>
              {remainingText !== null ? (
                <p
                  className={`type-caption font-medium tabular-nums ${
                    summary.is_over_budget ? "text-error" : "text-success"
                  }`}
                >
                  {summary.is_over_budget
                    ? `Over budget by ${remainingText.replace("-", "")}`
                    : `${remainingText} remaining in budget`}
                </p>
              ) : null}
            </div>
          </div>

          <p className="type-caption text-muted-foreground">
            {summary.exclusions_note}
          </p>
        </div>
      ) : null}
    </div>
  );
}
