import type { ReactNode } from "react";
import { ProcessStep } from "@/components/landing/process-step";
import { RoomTransformationPreview } from "@/components/landing/room-transformation-preview";
import { RoomUploadPreview } from "@/components/landing/room-upload-preview";
import { StyleSelectionPreview } from "@/components/landing/style-selection-preview";
import { Button, Container, Section, SectionHeading } from "@/components/ui";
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
 * Three-step editorial workflow introducing how Ruumivo transforms a room photo.
 */
export function HowItWorksSection({
  steps = HOW_IT_WORKS_STEPS,
}: HowItWorksSectionProps) {
  return (
    <Section
      id="how-it-works"
      spacing="md"
      background="secondary"
      bordered
      className="scroll-mt-16 lg:scroll-mt-20"
    >
      <Container className="space-y-10 lg:space-y-12">
        <SectionHeading
          eyebrow="SIMPLE BY DESIGN"
          title="From Room to Dream Room."
          description="Transform your space in three simple steps. No design experience required."
        />

        <ol className="grid grid-cols-1 gap-8 md:gap-10 lg:grid-cols-3 lg:gap-8">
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

        <div className="flex flex-col items-center gap-3 pt-2 text-center">
          <Button
            variant="primary"
            size="lg"
            aria-disabled="true"
            data-cta-status="pending"
            title="Room designer studio coming in a later phase"
          >
            Start Designing
          </Button>
          <p className="type-body-sm text-muted-foreground">
            Your next favorite space starts with a photo.
          </p>
        </div>
      </Container>
    </Section>
  );
}
