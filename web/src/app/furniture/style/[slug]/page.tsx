import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";
import { CatalogueFilterBar } from "@/components/catalogue/catalogue-filter-bar";
import { CatalogueGridClient } from "@/components/catalogue/catalogue-grid-client";
import { CatalogueDesignerCtaBand } from "@/components/catalogue/catalogue-sections";
import { CatalogueShell } from "@/components/catalogue/catalogue-shell";
import { CatalogueNoticeState } from "@/components/catalogue/catalogue-states";
import { Container, Section } from "@/components/ui";
import { isValidPublicSlug } from "@/lib/catalogue/constants";
import { buildCanonicalCataloguePath, parseCatalogueQuery } from "@/lib/catalogue/query";
import {
  fetchPublicCategories,
  fetchPublicProducts,
  fetchPublicStyles,
} from "@/lib/catalogue/server-api";

export const dynamic = "force-dynamic";

export async function generateMetadata({
  params,
}: {
  readonly params: Promise<{ readonly slug: string }>;
}): Promise<Metadata> {
  const { slug } = await params;
  if (!isValidPublicSlug(slug)) {
    return { title: "Style Not Found | Ruumivo" };
  }
  const stylesRes = await fetchPublicStyles();
  const matched = stylesRes.ok
    ? stylesRes.data.items.find((s) => s.slug === slug)
    : undefined;
  if (!matched) {
    return { title: "Interior Style Furniture | Ruumivo" };
  }
  return {
    title: `${matched.name} Furniture | Ruumivo`,
    description: matched.description,
    alternates: {
      canonical: buildCanonicalCataloguePath(`/furniture/style/${matched.slug}`),
    },
    openGraph: {
      title: `${matched.name} Furniture | Ruumivo`,
      description: matched.description,
      type: "website",
    },
  };
}

export default async function FurnitureStylePage({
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
  const query = parseCatalogueQuery(rawParams, { style: slug });
  const [stylesRes, catsRes, productsRes] = await Promise.all([
    fetchPublicStyles(),
    fetchPublicCategories(),
    fetchPublicProducts(query),
  ]);

  const matched = stylesRes.ok
    ? stylesRes.data.items.find((s) => s.slug === slug)
    : undefined;
  if (stylesRes.ok && !matched) {
    notFound();
  }

  const basePath = `/furniture/style/${encodeURIComponent(slug)}`;

  return (
    <CatalogueShell>
      <Section spacing="sm" background="secondary" bordered>
        <Container size="wide" className="space-y-3">
          <p className="type-caption text-muted-foreground">
            <Link href="/furniture" className="hover:text-foreground hover:underline">
              Furniture
            </Link>{" "}
            / Style
          </p>
          <h1 className="type-h1 text-foreground">
            {matched ? `${matched.name} Furniture` : "Interior Style Furniture"}
          </h1>
          {matched?.description ? (
            <p className="type-body max-w-2xl text-muted-foreground">
              {matched.description}
            </p>
          ) : null}
        </Container>
      </Section>

      <Section id="catalogue-grid" spacing="md" background="default">
        <Container size="wide" className="space-y-6">
          {!stylesRes.ok || !productsRes.ok ? (
            <CatalogueNoticeState
              tone="unavailable"
              eyebrow="Catalogue Unavailable"
              title="Unable to load style catalogue right now"
              description={
                !stylesRes.ok ? stylesRes.message : !productsRes.ok ? productsRes.message : ""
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
                lockStyle
              />
              {productsRes.data.items.length === 0 ? (
                <CatalogueNoticeState
                  tone="empty"
                  eyebrow="No Matching Pieces"
                  title="No eligible furniture is tagged with this style yet"
                  description="Clear active filters or browse the full furniture catalogue."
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
