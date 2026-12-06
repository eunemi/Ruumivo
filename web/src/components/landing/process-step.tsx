import type { ReactNode } from "react";
import type { HowItWorksStep } from "@/types/how-it-works";

export interface ProcessStepProps {
  readonly step: HowItWorksStep;
  readonly showConnector?: boolean;
  readonly children: ReactNode;
}

/**
 * Single workflow step column pairing an editorial step number, preview panel, and copy.
 */
export function ProcessStep({
  step,
  showConnector = false,
  children,
}: ProcessStepProps) {
  return (
    <li className="flex flex-col gap-4">
      <div className="flex items-center gap-4">
        <span className="font-serif text-3xl font-medium leading-none tracking-[-0.02em] text-primary tabular-nums sm:text-4xl">
          {step.stepNumber}
        </span>
        {showConnector ? (
          <span
            aria-hidden="true"
            className="hidden h-px flex-1 bg-border-strong/40 lg:block"
          />
        ) : null}
      </div>

      {children}

      <div className="space-y-1.5 pt-1">
        <h3 className="type-h4 text-foreground">{step.title}</h3>
        <p className="type-body-sm text-muted-foreground">{step.description}</p>
      </div>
    </li>
  );
}
