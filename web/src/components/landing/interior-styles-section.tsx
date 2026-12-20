import { StyleCard } from "@/components/landing/style-card";
import { BlurText, EditorialReveal } from "@/components/react-bits";
import { Container } from "@/components/ui";
import { INTERIOR_STYLES } from "@/data/interior-styles";
import type { InteriorStyle } from "@/types/interior-style";

export interface InteriorStylesSectionProps {
  readonly styles?: ReadonlyArray<InteriorStyle>;
}

const SPAN_PATTERN = [
  "lg:col-span-7",
  "lg:col-span-5",
  "lg:col-span-5",
  "lg:col-span-7",
  "lg:col-span-7",
  "lg:col-span-5",
] as const;

/**
 * Editorial monograph showcasing Ruumivo's six curated Indian and international interior styles
 * in an alternating asymmetric gallery spread with zero boxed-card chrome.
 */
export function InteriorStylesSection({
  styles = INTERIOR_STYLES,
}: InteriorStylesSectionProps) {
  return (
    <section
      id="explore-styles"
      className="scroll-mt-16 bg-background py-20 sm:py-24 lg:scroll-mt-[72px] lg:py-28"
    >
      <Container className="space-y-12 lg:space-y-16">
        {/* Split editorial heading */}
        <div className="grid grid-cols-1 items-end gap-6 border-b border-border pb-8 lg:grid-cols-12 lg:gap-12">
          <div className="space-y-3 lg:col-span-7">
            <p className="type-index flex items-center gap-3 text-primary">
              <span className="h-px w-8 bg-primary/50" aria-hidden="true" />
              02 / Find Your Aesthetic
            </p>
            <h2 className="type-editorial-h2 text-foreground">
              <BlurText
                as="span"
                text="Every Space Has a"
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
              <span className="italic text-primary">Style.</span>
            </h2>
          </div>

          <div className="flex flex-col items-start gap-4 lg:col-span-5 lg:items-end lg:text-right">
            <p className="type-body max-w-sm text-muted-foreground">
              Discover curated interiors shaped by Indian craftsmanship and
              global architectural minimalism.
            </p>
            <button
              type="button"
              aria-disabled="true"
              data-cta-status="pending"
              title="Full interior styles directory coming in a later phase"
              className="group inline-flex min-h-9 cursor-default items-center gap-2 border-b border-foreground/35 pb-0.5 font-sans text-sm font-medium text-foreground transition-colors hover:border-primary hover:text-primary focus-visible:outline-2 focus-visible:outline-offset-4 focus-visible:outline-ring"
            >
              <span>Explore All Styles</span>
              <span
                aria-hidden="true"
                className="type-caption text-muted-foreground"
              >
                · Soon
              </span>
            </button>
          </div>
        </div>

        {/* Alternating 7/5 - 5/7 - 7/5 monograph spread */}
        <div className="grid grid-cols-1 gap-x-8 gap-y-12 sm:grid-cols-2 lg:grid-cols-12 lg:gap-x-10 lg:gap-y-16">
          {styles.map((style, index) => {
            const spanClass = SPAN_PATTERN[index % SPAN_PATTERN.length] ?? "lg:col-span-6";
            const isFeatured = spanClass === "lg:col-span-7";

            return (
              <EditorialReveal
                key={style.id}
                delay={(index % 2) * 0.08}
                y={18}
                className={spanClass}
              >
                <StyleCard
                  style={style}
                  index={index}
                  featured={isFeatured}
                />
              </EditorialReveal>
            );
          })}
        </div>
      </Container>
    </section>
  );
}
