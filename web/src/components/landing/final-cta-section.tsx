import Image from "next/image";
import { Button, Container, Section } from "@/components/ui";
import { DESIGN_MY_ROOM_CTA } from "@/config/navigation";

/**
 * Closing editorial call-to-action pairing a solid deep olive panel with sunlit photography.
 */
export function FinalCTASection() {
  return (
    <Section
      id="start-designing"
      spacing="md"
      background="default"
      className="scroll-mt-16 border-t border-border lg:scroll-mt-20"
    >
      <Container>
        <div className="grid grid-cols-1 overflow-hidden rounded-3xl border border-border bg-primary text-primary-foreground shadow-[var(--shadow-subtle)] lg:grid-cols-12">
          <div className="flex flex-col justify-center space-y-6 p-8 sm:p-12 lg:col-span-6 lg:p-14">
            <div className="space-y-4">
              <p className="type-label text-secondary">
                YOUR SPACE. YOUR POSSIBILITIES.
              </p>

              <h2 className="type-h1 text-primary-foreground">
                Your Dream Home Starts Here.
              </h2>

              <p className="type-body-lg max-w-lg text-secondary">
                A fresh perspective is all your space needs. Discover what your
                home could become.
              </p>
            </div>

            <div className="space-y-3 pt-1">
              <Button
                variant="secondary"
                size="lg"
                aria-disabled="true"
                data-cta-status={DESIGN_MY_ROOM_CTA.status}
                data-planned-route={DESIGN_MY_ROOM_CTA.plannedRoute}
                title={DESIGN_MY_ROOM_CTA.title}
                className="border-background bg-background text-foreground hover:bg-secondary active:bg-secondary-hover focus-visible:outline-background"
              >
                {DESIGN_MY_ROOM_CTA.label}
              </Button>

              <p className="type-body-sm text-secondary">
                Your room. Your style. Your budget.
              </p>
            </div>
          </div>

          <div className="relative aspect-[4/3] w-full bg-secondary lg:col-span-6 lg:aspect-auto lg:min-h-[460px]">
            <Image
              src="/images/cta/dream-home-sunlit.jpg"
              alt="Sunlit living room featuring tall oak timber-framed windows, sheer linen drapes, natural wood daybed and armchair, handwoven textiles, and indoor olive greenery"
              fill
              sizes="(min-width: 1280px) 620px, (min-width: 1024px) 48vw, 100vw"
              className="object-cover"
            />
          </div>
        </div>
      </Container>
    </Section>
  );
}
