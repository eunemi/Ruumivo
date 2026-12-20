import type { ReactNode } from "react";
import { SpotlightCard } from "@/components/react-bits";
import type { HowItWorksStep } from "@/types/how-it-works";

export interface ProcessStepProps {
  readonly step: HowItWorksStep;
  readonly showConnector?: boolean;
  readonly children: ReactNode;
}

/**
 * Dark-studio workflow column powered by React Bits SpotlightCard with subtle terracotta glow.
 */
export function ProcessStep({
  step,
  showConnector = false,
  children,
}: ProcessStepProps) {
  return (
    <li className="flex flex-col">
      <SpotlightCard
        theme="dark"
        spotlightColor="#c58b70"
        intensity={0.14}
        spotlightSize={280}
        borderGlow={0.48}
        proximity={72}
        grain={0.03}
        className="flex h-full flex-col gap-5 rounded-[8px] p-5 sm:p-6"
        style={
          {
            "--spotlight-card-surface": "#282b27",
            "--spotlight-card-border": "rgba(248, 246, 240, 0.12)",
            "--spotlight-card-shadow": "none",
          } as React.CSSProperties
        }
      >
        <div className="flex items-center gap-4">
          <span className="font-serif text-4xl leading-none font-normal tracking-[-0.025em] text-accent tabular-nums">
            {step.stepNumber}
          </span>
          {showConnector ? (
            <span
              aria-hidden="true"
              className="h-px flex-1 bg-background/18"
            />
          ) : (
            <span
              aria-hidden="true"
              className="h-px flex-1 bg-background/12"
            />
          )}
        </div>

        <div className="flex-1">{children}</div>

        <div className="space-y-1.5 border-t border-background/12 pt-4">
          <h3 className="font-serif text-xl leading-snug font-normal text-background sm:text-[1.35rem]">
            {step.title}
          </h3>
          <p className="type-body-sm text-background/72">{step.description}</p>
        </div>
      </SpotlightCard>
    </li>
  );
}
