import { TransformationGalleryClient } from "@/components/landing/transformation-gallery-client";
import { Button, Container, Section, SectionHeading } from "@/components/ui";
import {
  ROOM_FILTER_OPTIONS,
  ROOM_TRANSFORMATIONS,
} from "@/data/transformations";
import type { RoomTransformation } from "@/types/transformation";

export interface TransformationGallerySectionProps {
  readonly items?: ReadonlyArray<RoomTransformation>;
}

/**
 * Showcases before-and-after room transformations across styles with client-side room filtering.
 */
export function TransformationGallerySection({
  items = ROOM_TRANSFORMATIONS,
}: TransformationGallerySectionProps) {
  return (
    <Section
      id="transformations"
      spacing="md"
      background="default"
      className="scroll-mt-16 border-t border-border lg:scroll-mt-20"
    >
      <Container className="space-y-10 lg:space-y-12">
        <SectionHeading
          eyebrow="IMAGINE THE POSSIBILITIES"
          title="Ordinary Rooms. Extraordinary Possibilities."
          description="Explore how different spaces can be reimagined with beautiful interior styles, thoughtful furniture, and AI-powered design."
        />

        <TransformationGalleryClient
          items={items}
          categories={ROOM_FILTER_OPTIONS}
        />

        <div className="flex justify-center pt-2">
          <Button
            variant="outline"
            size="lg"
            aria-disabled="true"
            data-cta-status="pending"
            title="Full inspiration and transformations gallery coming in a later phase"
          >
            Explore More Transformations
          </Button>
        </div>
      </Container>
    </Section>
  );
}
