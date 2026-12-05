import { StyleCard } from "@/components/landing/style-card";
import { Button, Container, Section, SectionHeading } from "@/components/ui";
import { INTERIOR_STYLES } from "@/data/interior-styles";
import type { InteriorStyle } from "@/types/interior-style";

export interface InteriorStylesSectionProps {
  readonly styles?: ReadonlyArray<InteriorStyle>;
}

/**
 * Editorial showcase of Ruumivo's six curated Indian and international interior styles.
 */
export function InteriorStylesSection({
  styles = INTERIOR_STYLES,
}: InteriorStylesSectionProps) {
  return (
    <Section
      id="explore-styles"
      spacing="md"
      background="default"
      className="scroll-mt-16 border-t border-border lg:scroll-mt-20"
    >
      <Container className="space-y-10 lg:space-y-12">
        <SectionHeading
          eyebrow="FIND YOUR AESTHETIC"
          title="Every Space Has a Style."
          description="Discover interiors that reflect your personality, culture, and lifestyle."
        />

        <div className="grid grid-cols-1 gap-6 sm:grid-cols-2 lg:grid-cols-3 lg:gap-8">
          {styles.map((style) => (
            <StyleCard key={style.id} style={style} />
          ))}
        </div>

        <div className="flex justify-center pt-2">
          <Button
            variant="outline"
            size="lg"
            aria-disabled="true"
            data-cta-status="pending"
            title="Full interior styles directory coming in a later phase"
          >
            Explore All Styles
          </Button>
        </div>
      </Container>
    </Section>
  );
}
