import Image from "next/image";
import Link from "next/link";
import { FurnitureSearchBar } from "@/components/catalogue/furniture-search-bar";
import { buttonVariants, Container } from "@/components/ui";

/**
 * Editorial furniture discovery hero pairing existing approved room photography
 * with Ruumivo's warm ivory/olive typography hierarchy. Zero autoplay video.
 */
export function CatalogueHero() {
  return (
    <section
      aria-labelledby="catalogue-hero-heading"
      className="border-b border-border bg-secondary/45"
    >
      <Container size="wide" className="py-10 sm:py-14 lg:py-16">
        <div className="grid grid-cols-1 items-center gap-8 lg:grid-cols-12 lg:gap-12">
          <div className="space-y-6 lg:col-span-6">
            <p className="type-index flex items-center gap-3 text-primary">
              <span className="h-px w-8 bg-primary/50" aria-hidden="true" />
              Public Furniture Catalogue
            </p>
            <h1
              id="catalogue-hero-heading"
              className="type-display text-foreground"
            >
              Furniture That Feels{" "}
              <span className="italic text-primary">Like Home</span>
            </h1>
            <p className="type-body-lg max-w-xl text-muted-foreground">
              Discover thoughtfully selected furniture for every room, style,
              and budget. Prices reflect observed external retailer listings,
              and purchases happen directly with eligible retailers.
            </p>
            <div className="max-w-xl pt-1">
              <FurnitureSearchBar />
            </div>
            <div className="flex flex-wrap items-center gap-3 pt-1">
              <a
                href="#catalogue-grid"
                className={buttonVariants({
                  variant: "primary",
                  size: "lg",
                  className: "rounded-[4px]",
                })}
              >
                Explore Furniture
                <span aria-hidden="true" className="text-accent">
                  ↓
                </span>
              </a>
              <Link
                href="/designer"
                className={buttonVariants({
                  variant: "outline",
                  size: "lg",
                  className: "rounded-[4px]",
                })}
              >
                Open AI Room Designer
              </Link>
            </div>
          </div>

          <div className="lg:col-span-6">
            <div className="relative aspect-[4/3] w-full overflow-hidden rounded-xl border border-border bg-secondary shadow-[var(--shadow-subtle)]">
              <Image
                src="/images/furniture/shop-room.jpg"
                alt="Editorial living room styled with warm natural oak furniture, textured neutral sofa, soft linen textiles, and indoor greenery"
                fill
                priority
                sizes="(min-width: 1024px) 50vw, 100vw"
                className="object-cover"
              />
              <div className="pointer-events-none absolute inset-x-0 bottom-0 bg-gradient-to-t from-foreground/65 via-foreground/15 to-transparent p-4 sm:p-5">
                <p className="font-sans text-[11px] font-semibold tracking-[0.14em] text-background uppercase">
                  Editorial Inspiration · Real Catalogue Below
                </p>
              </div>
            </div>
          </div>
        </div>
      </Container>
    </section>
  );
}
