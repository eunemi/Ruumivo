import { HeroComparisonStage } from "@/components/landing/hero-comparison-stage";
import { BlurText, Magnet, ShinyText } from "@/components/react-bits";
import { Container } from "@/components/ui";
import { DESIGN_MY_ROOM_CTA } from "@/config/navigation";

/**
 * Full-bleed architectural cover hero placing the interactive room transformation
 * across the viewport with a single semantic editorial masthead anchored along the base.
 * On narrow mobile viewports, the room plate and masthead stack cleanly to preserve room proportions.
 */
export function HeroSection() {
  return (
    <section
      id="home"
      className="relative w-full bg-background min-[1720px]:px-10 min-[1720px]:pb-6"
    >
      <div className="relative mx-auto w-full min-[1720px]:max-w-[1680px]">
        <HeroComparisonStage
          beforeSrc="/images/hero-before.jpg"
          afterSrc="/images/hero-after.jpg"
          beforeAlt="Ordinary living room before AI redesign with neutral walls, a basic grey sofa, a plain dark coffee table, bare wood flooring, a window on the left, and a door on the right"
          afterAlt="Same living room redesigned with warm ivory limewash walls, sheer linen curtains, an oatmeal sofa with terracotta and olive pillows, natural oak coffee table, woven jute rug, indoor olive tree, warm floor lamp, and framed wall art"
          defaultPosition={37}
        />

        {/* Single semantic masthead: stacked deep charcoal band on mobile, bottom-scrim overlay on md+ */}
        <div className="bg-[#1c1f1b] pt-7 pb-9 text-[#f8f6f0] sm:pt-8 sm:pb-10 md:pointer-events-none md:absolute md:inset-x-0 md:bottom-0 md:z-20 md:bg-transparent md:bg-gradient-to-t md:from-[#161815]/88 md:via-[#161815]/48 md:via-58% md:to-transparent md:pt-28 md:pb-8 lg:pt-36 lg:pb-11">
          <Container size="wide">
            <div className="flex flex-col gap-6 md:grid md:grid-cols-12 md:items-end md:gap-8 lg:gap-10">
              <div className="space-y-3 md:col-span-7 lg:col-span-8 lg:space-y-4">
                <div className="flex items-center gap-3">
                  <span className="h-px w-7 bg-[#c58b70]" aria-hidden="true" />
                  <ShinyText
                    text="Ruumivo · Interior Architecture"
                    color="#e9e2d6"
                    shineColor="#ffffff"
                    speed={4.6}
                    delay={1.2}
                    shineWidth={30}
                    className="font-sans text-[10px] font-semibold tracking-[0.18em] uppercase sm:text-[11px]"
                  />
                </div>

                <h1 className="font-serif text-[clamp(2.6rem,5.9vw,5.75rem)] leading-[0.94] font-normal tracking-[-0.032em] text-[#f8f6f0]">
                  <BlurText
                    as="span"
                    text="Your Space,"
                    trigger="load"
                    animateBy="words"
                    direction="bottom"
                    effect="blur"
                    blur={6}
                    distance={14}
                    delay={70}
                    stepDuration={0.36}
                    className="flex flex-wrap"
                  />
                  <BlurText
                    as="span"
                    text="Reimagined."
                    trigger="load"
                    animateBy="words"
                    direction="bottom"
                    effect="focus"
                    blur={5}
                    distance={12}
                    delay={110}
                    stepDuration={0.44}
                    className="flex flex-wrap italic"
                  />
                </h1>

                <p className="max-w-lg font-sans text-sm leading-relaxed text-[#efe9df]/90 sm:text-[15px] lg:text-base">
                  Upload a room photo. Explore timeless aesthetics. Keep what
                  matters.
                </p>
              </div>

              <div className="flex flex-col items-start gap-3.5 pt-1 sm:flex-row sm:items-center sm:gap-6 md:pointer-events-auto md:col-span-5 md:flex-col md:items-end md:gap-3.5 md:pt-0 md:pb-1 lg:col-span-4 lg:gap-4">
                <div className="flex w-full flex-col gap-3 sm:w-auto sm:flex-row sm:items-center sm:gap-5 md:flex-wrap md:justify-end md:gap-4 lg:gap-5">
                  <Magnet
                    padding={28}
                    magnetStrength={5}
                    maxOffset={6}
                    scale={1.015}
                    wrapperClassName="w-full sm:w-auto"
                    innerClassName="w-full sm:w-auto"
                  >
                    <button
                      type="button"
                      aria-disabled="true"
                      data-cta-status={DESIGN_MY_ROOM_CTA.status}
                      data-planned-route={DESIGN_MY_ROOM_CTA.plannedRoute}
                      title={DESIGN_MY_ROOM_CTA.title}
                      className="inline-flex min-h-12 w-full items-center justify-center gap-2 rounded-[3px] border border-[#f8f6f0] bg-[#f8f6f0] px-6 font-sans text-[14px] font-medium tracking-[0.015em] text-[#1c1f1b] transition-colors duration-150 hover:border-[#efe9df] hover:bg-[#efe9df] active:translate-y-px active:bg-[#e5ddd0] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#f8f6f0] sm:w-auto lg:min-h-[50px] lg:px-7"
                    >
                      {DESIGN_MY_ROOM_CTA.label}
                      <span aria-hidden="true" className="text-primary">
                        ↗
                      </span>
                    </button>
                  </Magnet>

                  <a
                    href="#explore-styles"
                    className="group inline-flex min-h-10 items-center gap-2 border-b border-[#f8f6f0]/50 pb-0.5 font-sans text-sm font-medium tracking-[0.015em] text-[#f8f6f0] transition-colors duration-200 hover:border-[#f8f6f0] focus-visible:outline-2 focus-visible:outline-offset-4 focus-visible:outline-[#f8f6f0]"
                  >
                    <span>Explore Styles</span>
                    <span
                      aria-hidden="true"
                      className="transition-transform duration-200 group-hover:translate-y-0.5"
                    >
                      ↓
                    </span>
                  </a>
                </div>

                <p className="font-sans text-[11px] tracking-[0.04em] text-[#efe9df]/78">
                  Your room. Your style. Your budget.
                </p>
              </div>
            </div>
          </Container>
        </div>
      </div>
    </section>
  );
}
