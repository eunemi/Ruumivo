import type { ReactNode } from "react";
import { ProcessStep } from "@/components/landing/process-step";
import { RoomTransformationPreview } from "@/components/landing/room-transformation-preview";
import { RoomUploadPreview } from "@/components/landing/room-upload-preview";
import { StyleSelectionPreview } from "@/components/landing/style-selection-preview";
import {
  BlurText,
  EditorialReveal,
  Magnet,
  ShinyText,
} from "@/components/react-bits";
import { Button, Container } from "@/components/ui";
import { HOW_IT_WORKS_STEPS } from "@/data/how-it-works";
import type { HowItWorksStep, HowItWorksStepId } from "@/types/how-it-works";

export interface HowItWorksSectionProps {
  readonly steps?: ReadonlyArray<HowItWorksStep>;
}

const STEP_PREVIEWS: Record<HowItWorksStepId, () => ReactNode> = {
  upload: () => <RoomUploadPreview />,
  customize: () => <StyleSelectionPreview />,
  transform: () => <RoomTransformationPreview />,
};

/**
 * Dramatic deep-charcoal architectural process section providing high contrast against
 * the warm ivory editorial sections and featuring React Bits SpotlightCard panels.
 */
export function HowItWorksSection({
  steps = HOW_IT_WORKS_STEPS,
}: HowItWorksSectionProps) {
  return (
    <section
      id="how-it-works"
      className="scroll-mt-16 bg-foreground py-20 text-background sm:py-24 lg:scroll-mt-[72px] lg:py-28"
    >
      <Container className="space-y-12 lg:space-y-16">
        <div className="grid grid-cols-1 items-end gap-6 border-b border-background/15 pb-8 lg:grid-cols-12 lg:gap-12">
          <div className="space-y-3 lg:col-span-7">
            <div className="flex items-center gap-3">
              <span className="h-px w-8 bg-accent/70" aria-hidden="true" />
              <ShinyText
                text="03 / Simple by Design"
                color="#c58b70"
                shineColor="#f8f6f0"
                speed={4.5}
                delay={1.2}
                shineWidth={30}
                className="type-index"
              />
            </div>

            <h2 className="type-editorial-h2 text-background">
              <BlurText
                as="span"
                text="From Room to"
                trigger="view"
                animateBy="words"
                direction="bottom"
                effect="blur"
                blur={5}
                distance={10}
                delay={55}
                stepDuration={0.34}
                className="inline-flex flex-wrap"
              />{" "}
              <span className="italic text-accent">Dream Room.</span>
            </h2>
          </div>

          <p className="type-body max-w-sm text-background/72 lg:col-span-5 lg:justify-self-end lg:text-right">
            Transform any space in three calm, guided steps. No prior interior
            design experience required.
          </p>
        </div>

        <EditorialReveal y={18}>
          <ol className="grid grid-cols-1 gap-6 md:gap-8 lg:grid-cols-3 lg:gap-6">
            {steps.map((step, index) => (
              <ProcessStep
                key={step.id}
                step={step}
                showConnector={index < steps.length - 1}
              >
                {STEP_PREVIEWS[step.id]()}
              </ProcessStep>
            ))}
          </ol>
        </EditorialReveal>

        <div className="flex flex-col items-start justify-between gap-4 border-t border-background/15 pt-8 sm:flex-row sm:items-center">
          <p className="type-body-sm text-background/72">
            Your next favorite space starts with a single room photograph.
          </p>

          <Magnet padding={32} magnetStrength={5} maxOffset={6} scale={1.015}>
            <Button
              variant="secondary"
              size="lg"
              aria-disabled="true"
              data-cta-status="pending"
              title="Room designer studio coming in a later phase"
              className="rounded-[4px] border-background bg-background text-foreground hover:bg-secondary active:bg-secondary-hover focus-visible:outline-background"
            >
              Start Designing
              <span aria-hidden="true" className="text-primary">
                ↗
              </span>
            </Button>
          </Magnet>
        </div>
      </Container>
    </section>
  );
}
