import type { Metadata } from "next";
import { CatalogueFilterBar } from "@/components/catalogue/catalogue-filter-bar";
import { CatalogueGridClient } from "@/components/catalogue/catalogue-grid-client";
import { CatalogueHero } from "@/components/catalogue/catalogue-hero";
import {
  BrandDiscoverySection,
  BudgetDiscoverySection,
  CatalogueDesignerCtaBand,
  CategoryNavigationSection,
  CollectionsSection,
  RoomDiscoverySection,
  StyleDiscoverySection,
} from "@/components/catalogue/catalogue-sections";
import { CatalogueShell } from "@/components/catalogue/catalogue-shell";
import { CatalogueNoticeState } from "@/components/catalogue/catalogue-states";
import { Container, Section, SectionHeading } from "@/components/ui";
import { buildCanonicalCataloguePath, parseCatalogueQuery } from "@/lib/catalogue/query";
import {
  fetchPublicBrands,
  fetchPublicCategories,
  fetchPublicCollections,
  fetchPublicProducts,
  fetchPublicStyles,
} from "@/lib/catalogue/server-api";

export const dynamic = "force-dynamic";

export const metadata: Metadata = {
  title: "Furniture Catalogue | Ruumivo",
  description:
    "Discover published furniture across categories, rooms, styles, and INR budget brackets using observed external retailer pricing.",
  alternates: {
    canonical: buildCanonicalCataloguePath("/furniture"),
  },
  openGraph: {
    title: "Furniture Catalogue | Ruumivo",
    description:
      "Browse eligible real-world furniture with transparent observed pricing and direct external retailer links.",
    type: "website",
    siteName: "Ruumivo",
  },
};

export default async function FurnitureCataloguePage({
  searchParams,
}: {
  readonly searchParams: Promise<Record<string, string | string[] | undefined>>;
}) {
  const rawParams = await searchParams;
  const query = parseCatalogueQuery(rawParams);
  const isDefaultView =
    !query.category &&
    !query.brand &&
    !query.style &&
    !query.room_type &&
    !query.budget_range &&
    query.page === 1;

  const [categoriesRes, stylesRes, brandsRes, collectionsRes, productsRes] =
    await Promise.all([
      fetchPublicCategories(),
      fetchPublicStyles(),
      fetchPublicBrands(),
      fetchPublicCollections(query.currency),
      fetchPublicProducts(query),
    ]);

  const categories = categoriesRes.ok ? categoriesRes.data.items : [];
  const styles = stylesRes.ok ? stylesRes.data.items : [];
  const brands = brandsRes.ok ? brandsRes.data.items : [];
  const collections = collectionsRes.ok ? collectionsRes.data.items : [];
  const roomTypes = collectionsRes.ok
    ? collectionsRes.data.room_types
    : productsRes.ok
      ? productsRes.data.available_room_types
      : [];

  const serviceUnavailable = !productsRes.ok;

  return (
    <CatalogueShell>
      <CatalogueHero />

      {!serviceUnavailable && isDefaultView ? (
        <>
          <CategoryNavigationSection categories={categories} />
          <CollectionsSection collections={collections} />
          <RoomDiscoverySection roomTypes={roomTypes} />
          <StyleDiscoverySection styles={styles} />
          <BudgetDiscoverySection />
        </>
      ) : null}

      <Section
        id="catalogue-grid"
        spacing="md"
        background="default"
        className="scroll-mt-20"
        aria-labelledby="all-furniture-heading"
      >
        <Container size="wide" className="space-y-6">
          <SectionHeading
            eyebrow="Catalogue Directory"
            title={
              isDefaultView
                ? "All Eligible Furniture"
                : "Filtered Furniture Results"
            }
            description="Only published products in effectively active categories appear here. Purchases occur directly on eligible external retailer websites."
          />

          <CatalogueFilterBar
            basePath="/furniture"
            query={query}
            total={productsRes.ok ? productsRes.data.total : 0}
            categories={categories}
            availableRoomTypes={roomTypes}
          />

          {!productsRes.ok ? (
            <CatalogueNoticeState
              tone="unavailable"
              eyebrow={
                productsRes.status === "unconfigured"
                  ? "Backend Not Configured"
                  : "Catalogue Unavailable"
              }
              title={
                productsRes.status === "unconfigured"
                  ? "Live furniture catalogue is awaiting backend connection"
                  : "Unable to load furniture right now"
              }
              description={productsRes.message}
              retryHref="/furniture#catalogue-grid"
              secondaryHref="/"
              secondaryLabel="Back to Home"
            />
          ) : productsRes.data.items.length === 0 ? (
            <CatalogueNoticeState
              tone="empty"
              eyebrow={isDefaultView ? "Empty Catalogue" : "No Matches"}
              title={
                isDefaultView
                  ? "No eligible furniture products are published yet"
                  : "No furniture matches your selected filters"
              }
              description={
                isDefaultView
                  ? "Published catalogue pieces appear here automatically once reviewed with approved media and active category visibility."
                  : "Try clearing one or more filters or switching to another budget range or room type."
              }
              secondaryHref={isDefaultView ? "/designer" : "/furniture#catalogue-grid"}
              secondaryLabel={isDefaultView ? "Explore AI Designer" : "Clear Filters"}
            />
          ) : (
            <CatalogueGridClient
              products={productsRes.data.items}
              basePath="/furniture"
              query={query}
              page={productsRes.data.page}
              totalPages={productsRes.data.total_pages}
            />
          )}
        </Container>
      </Section>

      {!serviceUnavailable && isDefaultView ? (
        <BrandDiscoverySection brands={brands} />
      ) : null}

      <CatalogueDesignerCtaBand />
    </CatalogueShell>
  );
}
