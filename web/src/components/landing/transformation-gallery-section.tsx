import { BlurText } from "@/components/react-bits";
import { TransformationGalleryClient } from "@/components/landing/transformation-gallery-client";
import { Container } from "@/components/ui";
import {
  ROOM_FILTER_OPTIONS,
  ROOM_TRANSFORMATIONS,
} from "@/data/transformations";
import type { RoomTransformation } from "@/types/transformation";

export interface TransformationGallerySectionProps {
  readonly items?: ReadonlyArray<RoomTransformation>;
}

/**
 * Gallery-plate showcase of before-and-after room transformations with animated underlined room filters.
 */
export function TransformationGallerySection({
  items = ROOM_TRANSFORMATIONS,
}: TransformationGallerySectionProps) {
  return (
    <section
      id="transformations"
      className="scroll-mt-16 bg-background py-20 sm:py-24 lg:scroll-mt-[72px] lg:py-28"
    >
      <Container className="space-y-10 lg:space-y-14">
        <div className="grid grid-cols-1 items-end gap-6 lg:grid-cols-12 lg:gap-12">
          <div className="space-y-3 lg:col-span-7">
            <p className="type-index flex items-center gap-3 text-primary">
              <span className="h-px w-8 bg-primary/50" aria-hidden="true" />
              04 / Imagine the Possibilities
            </p>
            <h2 className="type-editorial-h2 text-foreground">
              <BlurText
                as="span"
                text="Ordinary Rooms."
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
              <span className="italic text-primary">Extraordinary</span>{" "}
              Possibilities.
            </h2>
          </div>

          <div className="flex flex-col items-start gap-4 lg:col-span-5 lg:items-end lg:text-right">
            <p className="type-body max-w-sm text-muted-foreground">
              Slide across real room archetypes to see how light, timber, and
              tailored layouts shift the mood of a home.
            </p>
            <button
              type="button"
              aria-disabled="true"
              data-cta-status="pending"
              title="Full inspiration and transformations gallery coming in a later phase"
              className="group inline-flex min-h-9 cursor-default items-center gap-2 border-b border-foreground/35 pb-0.5 font-sans text-sm font-medium text-foreground transition-colors hover:border-primary hover:text-primary focus-visible:outline-2 focus-visible:outline-offset-4 focus-visible:outline-ring"
            >
              <span>Explore More Transformations</span>
              <span
                aria-hidden="true"
                className="type-caption text-muted-foreground"
              >
                · Soon
              </span>
            </button>
          </div>
        </div>

        <TransformationGalleryClient
          items={items}
          categories={ROOM_FILTER_OPTIONS}
        />
      </Container>
    </section>
  );
}
