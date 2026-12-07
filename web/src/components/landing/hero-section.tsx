import {
  BeforeAfterSlider,
  Button,
  buttonVariants,
  Container,
  Section,
} from "@/components/ui";
import { DESIGN_MY_ROOM_CTA } from "@/config/navigation";

/**
 * Ruumivo landing page hero section with editorial copy and interactive before/after preview.
 */
export function HeroSection() {
  return (
    <Section
      id="home"
      spacing="md"
      background="default"
      className="py-10 sm:py-14 lg:py-20 xl:py-24"
    >
      <Container>
        <div className="grid grid-cols-1 items-center gap-10 md:gap-12 lg:grid-cols-[minmax(0,45fr)_minmax(0,55fr)] lg:gap-12 xl:gap-16">
          <div className="space-y-6">
            <div className="space-y-4">
              <p className="type-label text-primary">
                THE FUTURE OF HOME DESIGN
              </p>

              <h1 className="type-display text-foreground">
                Your Space.
                <br />
                <span className="text-primary">Reimagined</span> by AI.
              </h1>

              <p className="type-body-lg max-w-xl text-muted-foreground">
                Turn any room into a space you love. Upload a photo, explore
                beautiful interior styles, and bring your dream home to life
                with AI-powered design.
              </p>
            </div>

            <div className="space-y-3 pt-1">
              <div className="flex flex-col gap-3 sm:flex-row sm:flex-wrap sm:items-center">
                <Button
                  variant="primary"
                  size="lg"
                  aria-disabled="true"
                  data-cta-status={DESIGN_MY_ROOM_CTA.status}
                  data-planned-route={DESIGN_MY_ROOM_CTA.plannedRoute}
                  title={DESIGN_MY_ROOM_CTA.title}
                >
                  {DESIGN_MY_ROOM_CTA.label}
                </Button>
                <a
                  href="#explore-styles"
                  className={buttonVariants({ variant: "outline", size: "lg" })}
                >
                  Explore Designs
                </a>
              </div>

              <p className="type-body-sm text-muted-foreground">
                Your room. Your style. Your budget.
              </p>
            </div>
          </div>

          <div className="w-full">
            <BeforeAfterSlider
              beforeSrc="/images/hero-before.jpg"
              afterSrc="/images/hero-after.jpg"
              beforeAlt="Ordinary living room before AI redesign with neutral walls, a basic grey sofa, a plain dark coffee table, bare wood flooring, a window on the left, and a door on the right"
              afterAlt="Same living room redesigned with warm ivory limewash walls, sheer linen curtains, an oatmeal sofa with terracotta and olive pillows, natural oak coffee table, woven jute rug, indoor olive tree, warm floor lamp, and framed wall art"
              priority
            />
          </div>
        </div>
      </Container>
    </Section>
  );
}
