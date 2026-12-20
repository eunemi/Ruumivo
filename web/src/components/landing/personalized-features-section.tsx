import { FeatureCard } from "@/components/landing/feature-card";
import { BlurText, EditorialReveal } from "@/components/react-bits";
import { Container } from "@/components/ui";
import { PERSONALIZED_FEATURES } from "@/data/features";
import type { PersonalizedFeature } from "@/types/feature";

export interface PersonalizedFeaturesSectionProps {
  readonly features?: ReadonlyArray<PersonalizedFeature>;
}

/**
 * Editorial 2x2 architectural ledger presenting planned Ruumivo capabilities tailored to each home.
 */
export function PersonalizedFeaturesSection({
  features = PERSONALIZED_FEATURES,
}: PersonalizedFeaturesSectionProps) {
  return (
    <section
      id="features"
      className="scroll-mt-16 bg-background py-20 sm:py-24 lg:scroll-mt-[72px] lg:py-28"
    >
      <Container className="space-y-12 lg:space-y-16">
        <div className="grid grid-cols-1 items-end gap-6 lg:grid-cols-12 lg:gap-12">
          <div className="space-y-3 lg:col-span-7">
            <p className="type-index flex items-center gap-3 text-primary">
              <span className="h-px w-8 bg-primary/50" aria-hidden="true" />
              06 / Made for Your Space
            </p>
            <h2 className="type-editorial-h2 text-foreground">
              <BlurText
                as="span"
                text="Designed"
                trigger="view"
                animateBy="words"
                direction="bottom"
                effect="blur"
                blur={5}
                distance={10}
                delay={50}
                stepDuration={0.34}
                className="inline-flex flex-wrap"
              />{" "}
              <span className="italic text-primary">Around You.</span>
            </h2>
          </div>

          <p className="type-body max-w-sm text-muted-foreground lg:col-span-5 lg:justify-self-end lg:text-right">
            Every home carries its own light, proportion, and story. Ruumivo
            adapts around how you actually live.
          </p>
        </div>

        <EditorialReveal y={16}>
          <div className="grid grid-cols-1 divide-y divide-border border-y border-border sm:grid-cols-2 sm:gap-px sm:divide-y-0 sm:bg-border">
            {features.map((feature, index) => (
              <FeatureCard
                key={feature.id}
                feature={feature}
                index={index}
              />
            ))}
          </div>
        </EditorialReveal>

        <p className="type-caption text-muted-foreground">
          Core platform capabilities illustrated here are planned for upcoming
          Ruumivo application phases.
        </p>
      </Container>
    </section>
  );
}
