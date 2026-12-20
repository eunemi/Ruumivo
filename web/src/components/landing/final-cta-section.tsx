import Image from "next/image";
import { BlurText, Magnet, ShinyText } from "@/components/react-bits";
import { Button, Container } from "@/components/ui";
import { DESIGN_MY_ROOM_CTA } from "@/config/navigation";

/**
 * Full-bleed architectural closing poster pairing deep olive panel copy
 * with sunlit timber-framed living room photography.
 */
export function FinalCTASection() {
  return (
    <section
      id="start-designing"
      className="scroll-mt-16 border-t border-border bg-background lg:scroll-mt-[72px]"
    >
      <div className="grid grid-cols-1 lg:grid-cols-12">
        <div className="flex flex-col justify-between gap-12 bg-primary px-6 py-16 text-primary-foreground sm:px-10 sm:py-20 lg:col-span-6 lg:py-24 xl:px-16">
          <div className="flex items-center gap-3">
            <span className="h-px w-8 bg-accent/80" aria-hidden="true" />
            <ShinyText
              text="Your Space. Your Possibilities."
              color="#efe9df"
              shineColor="#ffffff"
              speed={4.4}
              delay={1.0}
              shineWidth={30}
              className="type-index"
            />
          </div>

          <div className="max-w-xl space-y-6">
            <h2 className="type-editorial-display text-primary-foreground">
              <BlurText
                as="span"
                text="Your Dream Home"
                trigger="view"
                animateBy="words"
                direction="bottom"
                effect="blur"
                blur={6}
                distance={14}
                delay={65}
                stepDuration={0.38}
                className="flex flex-wrap"
              />
              <span className="block italic text-secondary">Starts Here.</span>
            </h2>

            <p className="type-body-lg max-w-md text-secondary/92">
              A fresh perspective is all your space needs. Discover what your
              home could become.
            </p>
          </div>

          <div className="flex flex-col items-start gap-4 border-t border-primary-foreground/18 pt-8 sm:flex-row sm:items-center sm:justify-between">
            <Magnet padding={32} magnetStrength={5} maxOffset={6} scale={1.015}>
              <Button
                variant="secondary"
                size="lg"
                aria-disabled="true"
                data-cta-status={DESIGN_MY_ROOM_CTA.status}
                data-planned-route={DESIGN_MY_ROOM_CTA.plannedRoute}
                title={DESIGN_MY_ROOM_CTA.title}
                className="rounded-[4px] border-background bg-background text-foreground hover:bg-secondary active:bg-secondary-hover focus-visible:outline-background"
              >
                {DESIGN_MY_ROOM_CTA.label}
                <span aria-hidden="true" className="text-primary">
                  ↗
                </span>
              </Button>
            </Magnet>

            <p className="type-caption tracking-[0.04em] text-secondary/88">
              Your room. Your style. Your budget.
            </p>
          </div>
        </div>

        <div className="relative aspect-[4/3] w-full bg-secondary lg:col-span-6 lg:aspect-auto lg:min-h-[600px]">
          <Image
            src="/images/cta/dream-home-sunlit.jpg"
            alt="Sunlit living room featuring tall oak timber-framed windows, sheer linen drapes, natural wood daybed and armchair, handwoven textiles, and indoor olive greenery"
            fill
            sizes="(min-width: 1024px) 50vw, 100vw"
            className="object-cover"
          />
          <Container className="pointer-events-none absolute inset-x-0 bottom-0 pb-6 lg:pb-8">
            <span className="inline-block rounded-[2px] bg-foreground/78 px-3 py-1.5 font-sans text-[10px] font-semibold tracking-[0.14em] text-background uppercase backdrop-blur-sm">
              Sunlit Sanctuary · Editorial Concept
            </span>
          </Container>
        </div>
      </div>
    </section>
  );
}
