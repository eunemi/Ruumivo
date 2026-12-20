import Link from "next/link";
import { CatalogueGridClient } from "@/components/catalogue/catalogue-grid-client";
import { CatalogueSignedImage } from "@/components/catalogue/catalogue-image";
import { buttonVariants, Container, Section, SectionHeading } from "@/components/ui";
import { INR_BUDGET_PRESETS } from "@/lib/catalogue/constants";
import type {
  PublicBrandSummary,
  PublicCategorySummary,
  PublicCollectionSummary,
  PublicRoomTypeSummary,
  PublicStyleSummary,
} from "@/types/public-catalogue";

export function CategoryNavigationSection({
  categories,
}: {
  readonly categories: ReadonlyArray<PublicCategorySummary>;
}) {
  if (categories.length === 0) return null;

  return (
    <Section spacing="md" background="default" aria-labelledby="categories-heading">
      <Container size="wide" className="space-y-8">
        <SectionHeading
          eyebrow="Browse by Category"
          title="Explore Every Corner of the Home"
          description="Only effectively active categories from the Ruumivo catalogue are displayed."
        />
        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4">
          {categories.map((cat) => (
            <Link
              key={cat.id}
              href={`/furniture/category/${encodeURIComponent(cat.slug)}`}
              className="group flex flex-col overflow-hidden rounded-xl border border-border bg-surface shadow-[var(--shadow-subtle)] transition-colors hover:border-primary focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring"
            >
              <div className="aspect-[16/10] w-full overflow-hidden bg-secondary/65">
                <CatalogueSignedImage
                  src={cat.image?.card_url ?? cat.image?.thumbnail_url ?? cat.image?.full_url ?? null}
                  alt={cat.image?.alt_text ?? cat.name}
                  placeholderLabel={cat.name}
                  className="transition-transform duration-300 group-hover:scale-[1.03]"
                />
              </div>
              <div className="flex items-center justify-between gap-3 p-4">
                <div className="min-w-0">
                  <h3 className="type-h4 truncate text-foreground">{cat.name}</h3>
                  {cat.children.length > 0 ? (
                    <p className="type-caption truncate text-muted-foreground">
                      {cat.children.map((c) => c.name).slice(0, 3).join(", ")}
                    </p>
                  ) : null}
                </div>
                <span className="type-caption shrink-0 rounded-full border border-border bg-secondary/60 px-2.5 py-0.5 text-foreground">
                  {cat.eligible_product_count}
                </span>
              </div>
            </Link>
          ))}
        </div>
      </Container>
    </Section>
  );
}

export function RoomDiscoverySection({
  roomTypes,
}: {
  readonly roomTypes: ReadonlyArray<PublicRoomTypeSummary>;
}) {
  if (roomTypes.length === 0) return null;

  return (
    <Section spacing="sm" background="secondary" bordered>
      <Container size="wide" className="space-y-6">
        <SectionHeading
          eyebrow="Browse by Room"
          title="Shop Furniture for Your Space"
          description="Filtered directly using product-to-room associations."
        />
        <div className="flex flex-wrap gap-3">
          {roomTypes.map((room) => (
            <Link
              key={room.room_type}
              href={`/furniture?room_type=${encodeURIComponent(room.room_type)}#catalogue-grid`}
              className="inline-flex min-h-11 items-center gap-2 rounded-full border border-border bg-surface px-5 py-2 font-sans text-sm font-medium text-foreground shadow-[var(--shadow-subtle)] transition-colors hover:border-primary hover:bg-secondary/40 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring"
            >
              <span>{room.label}</span>
              <span className="type-caption text-muted-foreground">
                ({room.eligible_product_count})
              </span>
            </Link>
          ))}
        </div>
      </Container>
    </Section>
  );
}

export function StyleDiscoverySection({
  styles,
}: {
  readonly styles: ReadonlyArray<PublicStyleSummary>;
}) {
  const visible = styles.filter((s) => s.eligible_product_count > 0);
  if (visible.length === 0) return null;

  return (
    <Section spacing="md" background="default">
      <Container size="wide" className="space-y-8">
        <SectionHeading
          eyebrow="Explore by Style"
          title="Curated Design Aesthetics"
          description="Grounded in active interior style associations without invented match scores."
        />
        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
          {visible.map((style) => (
            <Link
              key={style.id}
              href={`/furniture/style/${encodeURIComponent(style.slug)}`}
              className="flex flex-col justify-between gap-4 rounded-xl border border-border bg-surface p-5 shadow-[var(--shadow-subtle)] transition-colors hover:border-primary focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring"
            >
              <div className="space-y-2">
                <p className="type-caption text-primary uppercase">{style.category}</p>
                <h3 className="type-h4 text-foreground">{style.name}</h3>
                <p className="type-body-sm line-clamp-3 text-muted-foreground">
                  {style.description}
                </p>
              </div>
              <p className="type-caption font-medium text-foreground">
                {style.eligible_product_count} eligible{" "}
                {style.eligible_product_count === 1 ? "piece" : "pieces"} →
              </p>
            </Link>
          ))}
        </div>
      </Container>
    </Section>
  );
}

export function CollectionsSection({
  collections,
}: {
  readonly collections: ReadonlyArray<PublicCollectionSummary>;
}) {
  if (collections.length === 0) return null;

  return (
    <Section spacing="md" background="surface" bordered>
      <Container size="wide" className="space-y-12">
        {collections.map((collection) => (
          <div key={collection.slug} className="space-y-6">
            <div className="flex flex-col justify-between gap-4 sm:flex-row sm:items-end">
              <div className="space-y-2">
                <h2 className="type-h3 text-foreground">{collection.title}</h2>
                <p className="type-body-sm max-w-2xl text-muted-foreground">
                  {collection.description}{" "}
                  <span className="text-foreground/75">
                    ({collection.selection_criteria})
                  </span>
                </p>
              </div>
              <Link
                href={collection.filter_href}
                className={buttonVariants({
                  variant: "outline",
                  size: "sm",
                  className: "shrink-0 rounded-[4px]",
                })}
              >
                View Collection
              </Link>
            </div>
            <CatalogueGridClient
              products={collection.items}
              basePath="/furniture"
              query={{ currency: "INR", sort_by: "newest", page: 1, limit: 24 }}
              page={1}
              totalPages={1}
            />
          </div>
        ))}
      </Container>
    </Section>
  );
}

export function BudgetDiscoverySection() {
  return (
    <Section spacing="sm" background="secondary" bordered>
      <Container size="wide" className="space-y-6">
        <SectionHeading
          eyebrow="Budget Discovery (INR)"
          title="Filter by Observed Price Range"
          description="Non-overlapping INR brackets using eligible observed retailer prices only. Excludes unknown prices and unverified taxes, shipping, or assembly charges."
        />
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-5">
          {INR_BUDGET_PRESETS.map((preset) => (
            <Link
              key={preset.key}
              href={`/furniture?currency=INR&budget_range=${encodeURIComponent(preset.key)}#catalogue-grid`}
              className="flex min-h-14 items-center justify-center rounded-xl border border-border bg-surface px-4 py-3 text-center font-sans text-sm font-medium text-foreground shadow-[var(--shadow-subtle)] transition-colors hover:border-primary hover:bg-secondary/35 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring"
            >
              {preset.label}
            </Link>
          ))}
        </div>
      </Container>
    </Section>
  );
}

export function BrandDiscoverySection({
  brands,
}: {
  readonly brands: ReadonlyArray<PublicBrandSummary>;
}) {
  if (brands.length === 0) return null;

  return (
    <Section spacing="md" background="default">
      <Container size="wide" className="space-y-8">
        <SectionHeading
          eyebrow="Brands in Catalogue"
          title="Explore Listed Brands"
          description="Listing a brand does not imply an official commercial partnership with Ruumivo."
        />
        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
          {brands.map((brand) => (
            <Link
              key={brand.id}
              href={`/furniture/brand/${encodeURIComponent(brand.slug)}`}
              className="flex items-center gap-4 rounded-xl border border-border bg-surface p-4 shadow-[var(--shadow-subtle)] transition-colors hover:border-primary focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring"
            >
              <div className="flex h-14 w-14 shrink-0 items-center justify-center overflow-hidden rounded-lg border border-border bg-secondary/50 p-1.5">
                {brand.logo_url ? (
                  <CatalogueSignedImage
                    src={brand.logo_url}
                    alt={brand.logo_alt_text ?? `${brand.name} logo`}
                    fit="contain"
                    placeholderLabel={brand.name.slice(0, 2).toUpperCase()}
                  />
                ) : (
                  <span className="font-serif text-lg font-medium text-primary">
                    {brand.name.slice(0, 1).toUpperCase()}
                  </span>
                )}
              </div>
              <div className="min-w-0">
                <h3 className="type-h4 truncate text-foreground">{brand.name}</h3>
                <p className="type-caption text-muted-foreground">
                  {brand.eligible_product_count} eligible{" "}
                  {brand.eligible_product_count === 1 ? "product" : "products"}
                </p>
              </div>
            </Link>
          ))}
        </div>
      </Container>
    </Section>
  );
}

export function CatalogueDesignerCtaBand() {
  return (
    <Section spacing="md" background="default" className="border-t border-border">
      <Container size="wide">
        <div className="flex flex-col items-start justify-between gap-6 rounded-2xl bg-primary px-6 py-10 text-primary-foreground sm:px-10 sm:py-12 lg:flex-row lg:items-center">
          <div className="max-w-2xl space-y-3">
            <p className="type-index text-secondary">AI Room Designer</p>
            <h2 className="type-h2 text-primary-foreground">
              Want to visualize ideas in your own room?
            </h2>
            <p className="type-body text-secondary/90">
              Sign in to upload a room photo inside the private Ruumivo
              designer workspace and explore personalized interior directions.
            </p>
          </div>
          <Link
            href="/designer"
            className={buttonVariants({
              variant: "secondary",
              size: "lg",
              className:
                "shrink-0 rounded-[4px] border-background bg-background text-foreground hover:bg-secondary",
            })}
          >
            Open AI Room Designer ↗
          </Link>
        </div>
      </Container>
    </Section>
  );
}
