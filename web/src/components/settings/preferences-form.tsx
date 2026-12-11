"use client";

import { useRouter } from "next/navigation";
import { useActionState, useState } from "react";
import { SettingsStatusMessage } from "@/components/settings/settings-status-message";
import { Badge, Button, Card } from "@/components/ui";
import { cn } from "@/lib/cn";
import {
  updatePreferencesAction,
  type PreferencesActionState,
} from "@/lib/settings/actions";
import {
  SUPPORTED_CURRENCIES,
  SUPPORTED_LOCALES,
  type SupportedCurrency,
  type SupportedLocale,
} from "@/lib/validation/profile";

export interface PreferencesFormProps {
  readonly initialCurrency: SupportedCurrency;
  readonly initialLocale: SupportedLocale;
}

const INITIAL_STATE: PreferencesActionState = { status: "idle" };

/**
 * Editable personal currency and language/locale preferences backed strictly by allowlisted profile fields.
 */
export function PreferencesForm({
  initialCurrency,
  initialLocale,
}: PreferencesFormProps) {
  const router = useRouter();
  const [currency, setCurrency] = useState<SupportedCurrency>(initialCurrency);
  const [locale, setLocale] = useState<SupportedLocale>(initialLocale);

  const [state, formAction, isPending] = useActionState(
    async (
      prevState: PreferencesActionState,
      formData: FormData,
    ): Promise<PreferencesActionState> => {
      const result = await updatePreferencesAction(prevState, formData);
      if (
        result.status === "success" &&
        result.savedCurrency &&
        result.savedLocale
      ) {
        setCurrency(result.savedCurrency);
        setLocale(result.savedLocale);
        router.refresh();
      }
      return result;
    },
    INITIAL_STATE,
  );

  const savedCurrency =
    state.status === "success" && state.savedCurrency
      ? state.savedCurrency
      : initialCurrency;
  const savedLocale =
    state.status === "success" && state.savedLocale
      ? state.savedLocale
      : initialLocale;

  const hasUnsavedChanges =
    currency !== savedCurrency || locale !== savedLocale;

  const selectedLocaleMeta = SUPPORTED_LOCALES.find(
    (option) => option.code === locale,
  );

  return (
    <Card padding="lg" elevation="sm" className="space-y-6 bg-surface">
      <div className="flex flex-wrap items-start justify-between gap-3 border-b border-border pb-5">
        <div className="space-y-1.5">
          <h2 className="type-h2 text-foreground">Make Ruumivo Yours</h2>
          <p className="type-body-sm max-w-xl text-muted-foreground">
            Choose the preferences that work best for your design experience.
          </p>
        </div>

        {hasUnsavedChanges ? (
          <Badge variant="warning">Unsaved changes</Badge>
        ) : null}
      </div>

      <form action={formAction} className="space-y-6">
        {state.status === "error" && state.formError ? (
          <SettingsStatusMessage variant="error" message={state.formError} />
        ) : null}

        {state.status === "success" && state.message ? (
          <SettingsStatusMessage variant="success" message={state.message} />
        ) : null}

        <div className="grid gap-5 sm:grid-cols-2">
          <div className="flex flex-col gap-1.5">
            <label
              htmlFor="preferred-currency"
              className="type-body-sm font-medium text-foreground"
            >
              Preferred currency
            </label>
            <select
              id="preferred-currency"
              name="preferredCurrency"
              value={currency}
              disabled={isPending}
              onChange={(event) =>
                setCurrency(event.target.value as SupportedCurrency)
              }
              aria-describedby="preferred-currency-hint"
              className={cn(
                "min-h-11 w-full rounded-lg border border-border-strong bg-surface px-3.5 py-2.5 font-sans text-sm text-foreground transition-colors",
                "hover:border-foreground/60 focus-visible:border-primary focus-visible:outline-2 focus-visible:outline-offset-0 focus-visible:outline-ring",
                "disabled:cursor-not-allowed disabled:bg-secondary/70 disabled:text-muted-foreground",
              )}
            >
              {SUPPORTED_CURRENCIES.map((option) => (
                <option key={option.code} value={option.code}>
                  {option.label}
                </option>
              ))}
            </select>
            {state.status === "error" && state.fieldErrors?.currency ? (
              <p role="alert" className="type-caption font-medium text-error">
                {state.fieldErrors.currency}
              </p>
            ) : null}
            <p
              id="preferred-currency-hint"
              className="type-caption text-muted-foreground"
            >
              Saved as your room planning display currency. Live currency
              exchange conversion is not applied to sample pricing.
            </p>
          </div>

          <div className="flex flex-col gap-1.5">
            <label
              htmlFor="preferred-locale"
              className="type-body-sm font-medium text-foreground"
            >
              Preferred language &amp; region
            </label>
            <select
              id="preferred-locale"
              name="preferredLocale"
              value={locale}
              disabled={isPending}
              onChange={(event) =>
                setLocale(event.target.value as SupportedLocale)
              }
              aria-describedby="preferred-locale-hint"
              className={cn(
                "min-h-11 w-full rounded-lg border border-border-strong bg-surface px-3.5 py-2.5 font-sans text-sm text-foreground transition-colors",
                "hover:border-foreground/60 focus-visible:border-primary focus-visible:outline-2 focus-visible:outline-offset-0 focus-visible:outline-ring",
                "disabled:cursor-not-allowed disabled:bg-secondary/70 disabled:text-muted-foreground",
              )}
            >
              {SUPPORTED_LOCALES.map((option) => (
                <option key={option.code} value={option.code}>
                  {option.label}
                </option>
              ))}
            </select>
            {state.status === "error" && state.fieldErrors?.locale ? (
              <p role="alert" className="type-caption font-medium text-error">
                {state.fieldErrors.locale}
              </p>
            ) : null}
            <p
              id="preferred-locale-hint"
              className="type-caption text-muted-foreground"
            >
              Used for date and number formatting preferences.
            </p>
          </div>
        </div>

        {selectedLocaleMeta && !selectedLocaleMeta.translationAvailable ? (
          <SettingsStatusMessage
            variant="info"
            title="Saved as formatting preference only"
            message="Full Hindi UI translation is not yet available. Ruumivo saves your hi-IN regional preference to your profile while keeping interface labels in English."
          />
        ) : null}

        <div className="flex flex-wrap items-center justify-end gap-3 border-t border-border pt-5">
          <Button
            type="button"
            variant="ghost"
            size="md"
            disabled={!hasUnsavedChanges || isPending}
            onClick={() => {
              setCurrency(savedCurrency);
              setLocale(savedLocale);
            }}
          >
            Reset
          </Button>
          <Button
            type="submit"
            variant="primary"
            size="md"
            disabled={isPending}
          >
            {isPending ? "Saving Preferences..." : "Save Preferences"}
          </Button>
        </div>
      </form>
    </Card>
  );
}
