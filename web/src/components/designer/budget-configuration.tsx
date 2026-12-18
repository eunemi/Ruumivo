"use client";

import { Input } from "@/components/ui";
import { DESIGNER_CURRENCY_OPTIONS } from "@/lib/designer/constants";
import type { DesignerCurrency } from "@/types/designer";

export interface BudgetConfigurationProps {
  readonly budgetMin: string;
  readonly budgetMax: string;
  readonly currency: DesignerCurrency;
  readonly disabled: boolean;
  readonly minError?: string;
  readonly maxError?: string;
  readonly currencyError?: string;
  readonly onChangeMin: (value: string) => void;
  readonly onChangeMax: (value: string) => void;
  readonly onChangeCurrency: (currency: DesignerCurrency) => void;
}

/**
 * Accessible room budget preference fields aligned with NUMERIC(12, 2) backend validation.
 * Performs zero automatic currency conversion and never invents furniture prices.
 */
export function BudgetConfiguration({
  budgetMin,
  budgetMax,
  currency,
  disabled,
  minError,
  maxError,
  currencyError,
  onChangeMin,
  onChangeMax,
  onChangeCurrency,
}: BudgetConfigurationProps) {
  return (
    <div className="space-y-4">
      <div className="space-y-1">
        <h3 className="type-h4 text-foreground">Budget Preferences (Optional)</h3>
        <p className="type-caption text-muted-foreground">
          Budget preferences guide the AI design direction. Actual furniture and
          renovation costs may vary.
        </p>
      </div>

      <div className="grid gap-3 sm:grid-cols-3">
        <div className="flex flex-col gap-1.5">
          <label
            htmlFor="designer-budget-currency"
            className="type-body-sm font-medium text-foreground"
          >
            Currency
          </label>
          <select
            id="designer-budget-currency"
            value={currency}
            disabled={disabled}
            onChange={(event) =>
              onChangeCurrency(event.target.value as DesignerCurrency)
            }
            className="min-h-11 w-full rounded-lg border border-border-strong bg-surface px-3 py-2.5 font-sans text-sm text-foreground focus-visible:border-primary focus-visible:outline-2 focus-visible:outline-offset-0 focus-visible:outline-ring disabled:cursor-not-allowed disabled:bg-secondary/70 disabled:text-muted-foreground"
          >
            {DESIGNER_CURRENCY_OPTIONS.map((option) => (
              <option key={option.code} value={option.code}>
                {option.code}
              </option>
            ))}
          </select>
          {currencyError ? (
            <p role="alert" className="type-caption font-medium text-error">
              {currencyError}
            </p>
          ) : null}
        </div>

        <Input
          label="Minimum Budget"
          type="number"
          inputMode="decimal"
          min="0"
          step="0.01"
          placeholder="e.g. 50000"
          value={budgetMin}
          disabled={disabled}
          error={minError}
          className="tabular-nums"
          onChange={(event) => onChangeMin(event.target.value)}
        />

        <Input
          label="Maximum Budget"
          type="number"
          inputMode="decimal"
          min="0"
          step="0.01"
          placeholder="e.g. 150000"
          value={budgetMax}
          disabled={disabled}
          error={maxError}
          className="tabular-nums"
          onChange={(event) => onChangeMax(event.target.value)}
        />
      </div>

      <p className="type-caption text-muted-foreground">
        Changing currency updates the label only — amounts are not automatically
        converted.
      </p>
    </div>
  );
}
