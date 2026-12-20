import { BlurText, Magnet } from "@/components/react-bits";
import { ShopYourDesignInteractive } from "@/components/landing/shop-your-design-interactive";
import { Button, Container } from "@/components/ui";
import {
  FEATURED_FURNITURE_PRODUCTS,
  ROOM_FURNITURE_HOTSPOTS,
  SHOP_ROOM_VISUAL,
} from "@/data/furniture";
import type {
  FurnitureHotspot,
  FurnitureProduct,
  ShopRoomVisual,
} from "@/types/furniture";

export interface ShopYourDesignSectionProps {
  readonly roomVisual?: ShopRoomVisual;
  readonly products?: ReadonlyArray<FurnitureProduct>;
  readonly hotspots?: ReadonlyArray<FurnitureHotspot>;
}

/**
 * Atelier lookbook pairing a sticky interactive room plate with a hairline-ruled furniture specification ledger.
 */
export function ShopYourDesignSection({
  roomVisual = SHOP_ROOM_VISUAL,
  products = FEATURED_FURNITURE_PRODUCTS,
  hotspots = ROOM_FURNITURE_HOTSPOTS,
}: ShopYourDesignSectionProps) {
  return (
    <section
      id="furniture"
      className="scroll-mt-16 border-y border-border bg-secondary py-20 sm:py-24 lg:scroll-mt-[72px] lg:py-28"
    >
      <Container>
        <ShopYourDesignInteractive
          roomVisual={roomVisual}
          products={products}
          hotspots={hotspots}
          headingSlot={
            <div className="space-y-3">
              <p className="type-index flex items-center gap-3 text-primary">
                <span className="h-px w-8 bg-primary/50" aria-hidden="true" />
                05 / From Inspiration to Reality
              </p>
              <h2 className="type-editorial-h2 text-foreground">
                <BlurText
                  as="span"
                  text="Love the Look?"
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
                <span className="italic text-primary">Make It Yours.</span>
              </h2>
              <p className="type-body max-w-md text-muted-foreground">
                Discover furniture, lighting, and décor inspired by your
                redesigned room. Pieces calibrated to your space and budget.
              </p>
            </div>
          }
          ctaSlot={
            <div className="flex flex-wrap items-center justify-between gap-4 pt-2">
              <Magnet padding={28} magnetStrength={5} maxOffset={5} scale={1.015}>
                <Button
                  variant="primary"
                  size="lg"
                  aria-disabled="true"
                  data-cta-status="pending"
                  title="Full furniture catalog coming in a later phase"
                  className="rounded-[4px]"
                >
                  Explore Furniture
                  <span aria-hidden="true" className="text-accent">
                    ↗
                  </span>
                </Button>
              </Magnet>
              <p className="type-caption text-muted-foreground">
                Full catalog launching next phase.
              </p>
            </div>
          }
        />
      </Container>
    </section>
  );
}
