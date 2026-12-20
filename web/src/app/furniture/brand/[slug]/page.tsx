import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";
import { CatalogueFilterBar } from "@/components/catalogue/catalogue-filter-bar";
import { CatalogueGridClient } from "@/components/catalogue/catalogue-grid-client";
import { CatalogueSignedImage } from "@/components/catalogue/catalogue-image";
import { CatalogueDesignerCtaBand } from "@/components/catalogue/catalogue-sections";
import { CatalogueShell } from "@/components/catalogue/catalogue-shell";
import { CatalogueNoticeState } from "@/components/catalogue/catalogue-states";
import { Container, Section } from "@/components/ui";
import { isValidPublicSlug } from "@/lib/catalogue/constants";
import { buildCanonicalCataloguePath, parseCatalogueQuery } from "@/lib/catalogue/query";
import {
  fetchPublicBrands,
  fetchPublicCategories,
  fetchPublicProducts,
} from "@/lib/catalogue/server-api";

export const dynamic = "force-dynamic";

export async function generateMetadata({
  params,
}: {
  readonly params: Promise<{ readonly slug: string }>;
}): Promise<Metadata> {
  const { slug } = await params;
  if (!isValidPublicSlug(slug)) {
    return { title: "Brand Not Found | Ruumivo" };
  }
  const brandsRes = await fetchPublicBrands();
  const matched = brandsRes.ok
    ? brandsRes.data.items.find((b) => b.slug === slug)
    : undefined;
  if (!matched) {
    return { title: "Furniture Brand | Ruumivo" };
  }
  return {
    title: `${matched.name} Furniture | Ruumivo`,
    description:
      matched.description ??
      `Browse eligible published furniture listed under ${matched.name} on Ruumivo.`,
    alternates: {
      canonical: buildCanonicalCataloguePath(`/furniture/brand/${matched.slug}`),
    },
    openGraph: {
      title: `${matched.name} | Ruumivo`,
      description:
        matched.description ??
        `Published catalogue items listed under ${matched.name}.`,
      type: "website",
    },
  };
}

export default async function FurnitureBrandPage({
  params,
  searchParams,
}: {
  readonly params: Promise<{ readonly slug: string }>;
  readonly searchParams: Promise<Record<string, string | string[] | undefined>>;
}) {
  const { slug } = await params;
  if (!isValidPublicSlug(slug)) {
    notFound();
  }

  const rawParams = await searchParams;
  const query = parseCatalogueQuery(rawParams, { brand: slug });
  const [brandsRes, catsRes, productsRes] = await Promise.all([
    fetchPublicBrands(),
    fetchPublicCategories(),
    fetchPublicProducts(query),
  ]);

  const matched = brandsRes.ok
    ? brandsRes.data.items.find((b) => b.slug === slug)
    : undefined;
  if (brandsRes.ok && !matched) {
    notFound();
  }

  const basePath = `/furniture/brand/${encodeURIComponent(slug)}`;

  return (
    <CatalogueShell>
      <Section spacing="sm" background="secondary" bordered>
        <Container size="wide" className="space-y-4">
          <p className="type-caption text-muted-foreground">
            <Link href="/furniture" className="hover:text-foreground hover:underline">
              Furniture
            </Link>{" "}
            / Brand
          </p>
          <div className="flex flex-col gap-4 sm:flex-row sm:items-center">
            {matched?.logo_url ? (
              <div className="flex h-16 w-24 shrink-0 items-center justify-center overflow-hidden rounded-lg border border-border bg-surface p-2">
                <CatalogueSignedImage
                  src={matched.logo_url}
                  alt={matched.logo_alt_text ?? `${matched.name} logo`}
                  fit="contain"
                  placeholderLabel={matched.name}
                />
              </div>
            ) : null}
            <div className="space-y-1.5">
              <h1 className="type-h1 text-foreground">
                {matched ? matched.name : "Furniture Brand"}
              </h1>
              {matched?.description ? (
                <p className="type-body max-w-2xl text-muted-foreground">
                  {matched.description}
                </p>
              ) : null}
              <p className="type-caption text-muted-foreground">
                Catalogue listing only — does not imply an official commercial
                partnership with Ruumivo.
                {matched?.country_code ? ` Country: ${matched.country_code}.` : ""}
              </p>
            </div>
          </div>
        </Container>
      </Section>

      <Section id="catalogue-grid" spacing="md" background="default">
        <Container size="wide" className="space-y-6">
          {!brandsRes.ok || !productsRes.ok ? (
            <CatalogueNoticeState
              tone="unavailable"
              eyebrow="Catalogue Unavailable"
              title="Unable to load brand products right now"
              description={
                !brandsRes.ok ? brandsRes.message : !productsRes.ok ? productsRes.message : ""
              }
              retryHref={basePath}
              secondaryHref="/furniture"
              secondaryLabel="All Furniture"
            />
          ) : (
            <>
              <CatalogueFilterBar
                basePath={basePath}
                query={query}
                total={productsRes.data.total}
                categories={catsRes.ok ? catsRes.data.items : []}
                availableRoomTypes={productsRes.data.available_room_types}
                lockBrand
              />
              {productsRes.data.items.length === 0 ? (
                <CatalogueNoticeState
                  tone="empty"
                  eyebrow="No Eligible Items"
                  title={`No eligible products listed under ${matched?.name ?? "this brand"} yet`}
                  description="Explore other active brands or return to the full catalogue."
                  secondaryHref="/furniture"
                  secondaryLabel="Explore All Furniture"
                />
              ) : (
                <CatalogueGridClient
                  products={productsRes.data.items}
                  basePath={basePath}
                  query={query}
                  page={productsRes.data.page}
                  totalPages={productsRes.data.total_pages}
                  includeRouteFacet={false}
                />
              )}
            </>
          )}
        </Container>
      </Section>

      <CatalogueDesignerCtaBand />
    </CatalogueShell>
  );
}
