import {
  BlurText,
  EditorialReveal,
  Magnet,
  ShinyText,
} from "@/components/react-bits";
import { BeforeAfterSlider, Button, Container } from "@/components/ui";
import { DESIGN_MY_ROOM_CTA } from "@/config/navigation";

const EDITORIAL_FACTS = [
  { figure: "06", label: "Curated Interior Styles" },
  { figure: "04", label: "Room Transformations" },
  { figure: "03", label: "Private Redesign Steps" },
] as const;

/**
 * Architectural editorial hero pairing dramatic serif typography (React Bits BlurText + ShinyText),
 * magnetic CTA interaction, and a gallery-plate before/after room slider.
 */
export function HeroSection() {
  return (
    <section
      id="home"
      className="relative bg-background pt-6 pb-14 sm:pt-8 sm:pb-20 lg:pt-10 lg:pb-24"
    >
      <Container>
        {/* Architectural masthead strip */}
        <div className="mb-8 flex flex-wrap items-center justify-between gap-3 border-b border-border pb-4 sm:mb-10 lg:mb-12">
          <div className="flex items-center gap-3">
            <span className="h-1.5 w-1.5 rounded-full bg-accent" aria-hidden="true" />
            <ShinyText
              text="The Future of Home Design"
              color="#465442"
              shineColor="#222521"
              speed={4.2}
              delay={1.4}
              shineWidth={32}
              className="type-index"
            />
          </div>
          <p className="type-index hidden text-muted-foreground sm:block">
            AI Interior Architecture · India &amp; Global
          </p>
        </div>

        {/* Asymmetric editorial cover */}
        <div className="grid grid-cols-1 items-start gap-10 lg:grid-cols-12 lg:gap-12 xl:gap-14">
          <div className="flex flex-col justify-between gap-8 lg:col-span-5 lg:pt-4">
            <div className="space-y-6">
              <h1 className="flex flex-col gap-0.5">
                <BlurText
                  as="span"
                  text="Your Space."
                  trigger="load"
                  animateBy="words"
                  direction="bottom"
                  effect="blur"
                  blur={6}
                  distance={14}
                  delay={80}
                  stepDuration={0.38}
                  className="type-editorial-display text-foreground"
                />
                <BlurText
                  as="span"
                  text="Reimagined by AI."
                  trigger="load"
                  animateBy="words"
                  direction="bottom"
                  effect="focus"
                  blur={5}
                  distance={12}
                  delay={100}
                  stepDuration={0.44}
                  className="type-editorial-display italic text-primary"
                />
              </h1>

              <EditorialReveal delay={0.18} y={14}>
                <p className="type-body-lg max-w-md text-muted-foreground">
                  Turn any room into a space you love. Upload a photo, explore
                  timeless interior styles, and bring your dream home to life
                  with calm, thoughtful AI design.
                </p>
              </EditorialReveal>
            </div>

            <EditorialReveal delay={0.28} y={12} className="space-y-7">
              <div className="flex flex-col items-start gap-4 sm:flex-row sm:items-center sm:gap-6">
                <Magnet
                  padding={36}
                  magnetStrength={5}
                  maxOffset={7}
                  scale={1.015}
                >
                  <Button
                    variant="primary"
                    size="lg"
                    aria-disabled="true"
                    data-cta-status={DESIGN_MY_ROOM_CTA.status}
                    data-planned-route={DESIGN_MY_ROOM_CTA.plannedRoute}
                    title={DESIGN_MY_ROOM_CTA.title}
                    className="min-h-13 rounded-[4px] px-7 text-[15px] tracking-[0.015em]"
                  >
                    {DESIGN_MY_ROOM_CTA.label}
                    <span aria-hidden="true" className="text-accent">
                      ↗
                    </span>
                  </Button>
                </Magnet>

                <a
                  href="#explore-styles"
                  className="group inline-flex min-h-11 items-center gap-2 border-b border-foreground/30 pb-1 font-sans text-sm font-medium tracking-[0.01em] text-foreground transition-colors duration-200 hover:border-primary hover:text-primary focus-visible:outline-2 focus-visible:outline-offset-4 focus-visible:outline-ring"
                >
                  <span>Explore Designs</span>
                  <span
                    aria-hidden="true"
                    className="transition-transform duration-200 group-hover:translate-x-1"
                  >
                    →
                  </span>
                </a>
              </div>

              {/* Architectural hairline index facts (honest showcase counts) */}
              <div className="grid grid-cols-3 gap-4 border-t border-border pt-6">
                {EDITORIAL_FACTS.map((fact) => (
                  <div key={fact.label} className="space-y-1.5">
                    <p className="font-serif text-2xl leading-none font-normal text-foreground tabular-nums sm:text-3xl">
                      {fact.figure}
                    </p>
                    <p className="type-caption leading-snug text-muted-foreground">
                      {fact.label}
                    </p>
                  </div>
                ))}
              </div>
            </EditorialReveal>
          </div>

          {/* Right gallery-plate before/after showcase */}
          <EditorialReveal delay={0.12} y={18} className="lg:col-span-7">
            <figure className="space-y-3">
              <div className="flex items-center justify-between gap-2 pb-1">
                <span className="type-index text-muted-foreground">
                  Plate 01 — Living Room
                </span>
                <span className="type-index text-primary">
                  Drag to Compare
                </span>
              </div>

              <BeforeAfterSlider
                beforeSrc="/images/hero-before.jpg"
                afterSrc="/images/hero-after.jpg"
                beforeAlt="Ordinary living room before AI redesign with neutral walls, a basic grey sofa, a plain dark coffee table, bare wood flooring, a window on the left, and a door on the right"
                afterAlt="Same living room redesigned with warm ivory limewash walls, sheer linen curtains, an oatmeal sofa with terracotta and olive pillows, natural oak coffee table, woven jute rug, indoor olive tree, warm floor lamp, and framed wall art"
                priority
              />

              <figcaption className="flex flex-wrap items-center justify-between gap-2 border-b border-border/80 pt-1 pb-3">
                <span className="type-caption text-muted-foreground">
                  Warm limewash, linen drapery, natural oak &amp; woven jute.
                </span>
                <span className="type-caption font-medium text-foreground">
                  Your room. Your style. Your budget.
                </span>
              </figcaption>
            </figure>
          </EditorialReveal>
        </div>
      </Container>
    </section>
  );
}
