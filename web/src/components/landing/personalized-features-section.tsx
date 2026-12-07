import { FeatureCard } from "@/components/landing/feature-card";
import { Container, Section, SectionHeading } from "@/components/ui";
import { PERSONALIZED_FEATURES } from "@/data/features";
import type { PersonalizedFeature } from "@/types/feature";

export interface PersonalizedFeaturesSectionProps {
  readonly features?: ReadonlyArray<PersonalizedFeature>;
}

/**
 * Four-column editorial overview of planned Ruumivo capabilities tailored to each home.
 */
export function PersonalizedFeaturesSection({
  features = PERSONALIZED_FEATURES,
}: PersonalizedFeaturesSectionProps) {
  return (
    <Section
      id="features"
      spacing="md"
      background="default"
      className="scroll-mt-16 border-t border-border lg:scroll-mt-20"
    >
      <Container className="space-y-10 lg:space-y-12">
        <SectionHeading
          eyebrow="MADE FOR YOUR SPACE"
          title="Designed Around You."
          description="Every home is different. Ruumivo helps you discover design possibilities that reflect your lifestyle, preferences, and budget."
        />

        <div className="grid grid-cols-1 gap-6 sm:grid-cols-2 lg:grid-cols-4 lg:gap-7">
          {features.map((feature) => (
            <FeatureCard key={feature.id} feature={feature} />
          ))}
        </div>

        <p className="type-caption text-muted-foreground">
          Core platform capabilities illustrated here are planned for upcoming
          Ruumivo application phases.
        </p>
      </Container>
    </Section>
  );
}
