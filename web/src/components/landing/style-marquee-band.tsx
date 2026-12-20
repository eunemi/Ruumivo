"use client";

import { ScrollVelocity } from "@/components/react-bits";

const MARQUEE_STYLES =
  "Modern Indian   ·   Scandinavian   ·   Japandi   ·   Bohemian   ·   Contemporary   ·   Traditional Indian";

const MARQUEE_MATERIALS =
  "Warm Limewash   ·   Teak & Woven Cane   ·   Oatmeal Linen   ·   Sculpted Walnut   ·   Brushed Brass   ·   Handwoven Jute";

/**
 * Scroll-velocity editorial ribbon (React Bits ScrollVelocity) creating architectural rhythm
 * between the hero plate and the curated style monograph.
 */
export function StyleMarqueeBand() {
  return (
    <div
      aria-hidden="true"
      className="overflow-hidden border-y border-border bg-secondary/45 py-6 sm:py-8 lg:py-10"
    >
      <ScrollVelocity
        texts={[MARQUEE_STYLES, MARQUEE_MATERIALS]}
        velocity={24}
        numCopies={4}
        gap={36}
        pauseOnHover
        fadeEdges
        outlineAlternate
        skewWithVelocity={1.2}
        className="font-serif text-3xl leading-none font-normal tracking-[-0.02em] sm:text-4xl lg:text-[3.25rem]"
        color="#222521"
        parallaxClassName="py-1.5"
        scrollerClassName="items-center"
      />
    </div>
  );
}
