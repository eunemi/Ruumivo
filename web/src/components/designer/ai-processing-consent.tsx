"use client";

import { FormError } from "@/components/auth/form-error";
import { Badge } from "@/components/ui";

export interface AIProcessingConsentProps {
  readonly checked: boolean;
  readonly policyVersion: string;
  readonly disabled: boolean;
  readonly error?: string;
  readonly onChange: (checked: boolean) => void;
}

/**
 * Explicit consent confirmation sent authoritatively to FastAPI on submission.
 * Never persisted in localStorage or client-only state.
 */
export function AIProcessingConsent({
  checked,
  policyVersion,
  disabled,
  error,
  onChange,
}: AIProcessingConsentProps) {
  return (
    <div className="space-y-3 rounded-xl border border-border bg-secondary/40 p-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h3 className="type-body-sm font-semibold text-foreground">
          AI Processing Disclosure &amp; Consent
        </h3>
        <Badge variant="neutral">Policy {policyVersion}</Badge>
      </div>

      <ul className="list-disc space-y-1 pl-5 text-xs leading-relaxed text-muted-foreground">
        <li>
          Your room photograph may be processed by an approved external AI
          provider after EXIF/location metadata is stripped on our servers.
        </li>
        <li>
          Generated designs are AI-created visual concepts for inspiration only.
        </li>
        <li>
          Exact architectural preservation and physical dimensions are not
          guaranteed.
        </li>
        <li>
          Furniture availability, paint accuracy, and actual renovation costs
          are not verified by image generation.
        </li>
      </ul>

      <label
        htmlFor="designer-consent-checkbox"
        className="flex cursor-pointer items-start gap-3 rounded-lg border border-border bg-surface p-3 text-sm text-foreground"
      >
        <input
          id="designer-consent-checkbox"
          type="checkbox"
          checked={checked}
          disabled={disabled}
          aria-invalid={error ? true : undefined}
          aria-describedby={error ? "designer-consent-error" : undefined}
          onChange={(event) => onChange(event.target.checked)}
          className="mt-0.5 size-4 shrink-0 rounded border-border-strong accent-primary focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring disabled:cursor-not-allowed"
        />
        <span className="leading-snug">
          I understand and authorize processing my uploaded room photograph to
          generate a visual interior design concept under policy{" "}
          <code className="text-xs font-semibold">{policyVersion}</code>.
        </span>
      </label>

      {error ? <FormError id="designer-consent-error" message={error} /> : null}
    </div>
  );
}
