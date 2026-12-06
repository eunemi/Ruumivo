import { ShopYourDesignInteractive } from "@/components/landing/shop-your-design-interactive";
import { Button, Container, Section, SectionHeading } from "@/components/ui";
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
 * Furniture discovery section pairing an interactive hotspot room scene with sample product cards.
 */
export function ShopYourDesignSection({
  roomVisual = SHOP_ROOM_VISUAL,
  products = FEATURED_FURNITURE_PRODUCTS,
  hotspots = ROOM_FURNITURE_HOTSPOTS,
}: ShopYourDesignSectionProps) {
  return (
    <Section
      id="furniture"
      spacing="md"
      background="secondary"
      bordered
      className="scroll-mt-16 lg:scroll-mt-20"
    >
      <Container>
        <ShopYourDesignInteractive
          roomVisual={roomVisual}
          products={products}
          hotspots={hotspots}
          headingSlot={
            <SectionHeading
              eyebrow="FROM INSPIRATION TO REALITY"
              title="Love the Look? Make It Yours."
              description="Discover furniture, lighting, and décor inspired by your redesigned room. Explore products that suit your style, space, and budget."
            />
          }
          ctaSlot={
            <div className="space-y-2.5 pt-1">
              <Button
                variant="primary"
                size="lg"
                aria-disabled="true"
                data-cta-status="pending"
                title="Full furniture catalog coming in a later phase"
              >
                Explore Furniture
              </Button>
              <p className="type-body-sm text-muted-foreground">
                Find pieces that bring your vision to life.
              </p>
            </div>
          }
        />
      </Container>
    </Section>
  );
}
