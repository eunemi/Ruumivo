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
import { fetchPublicCategory, fetchPublicProducts } from "@/lib/catalogue/server-api";

export const dynamic = "force-dynamic";

export async function generateMetadata({
  params,
}: {
  readonly params: Promise<{ readonly slug: string }>;
}): Promise<Metadata> {
  const { slug } = await params;
  if (!isValidPublicSlug(slug)) {
    return { title: "Category Not Found | Ruumivo" };
  }
  const catRes = await fetchPublicCategory(slug);
  if (!catRes.ok) {
    return { title: "Furniture Category | Ruumivo" };
  }
  const cat = catRes.data.category;
  return {
    title: `${cat.name} | Furniture Catalogue | Ruumivo`,
    description:
      cat.description ??
      `Explore published ${cat.name} furniture with observed external retailer prices on Ruumivo.`,
    alternates: {
      canonical: buildCanonicalCataloguePath(`/furniture/category/${cat.slug}`),
    },
    openGraph: {
      title: `${cat.name} | Ruumivo`,
      description:
        cat.description ?? `Browse eligible ${cat.name} pieces on Ruumivo.`,
      type: "website",
    },
  };
}

export default async function FurnitureCategoryPage({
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
  const query = parseCatalogueQuery(rawParams, { category: slug });
  const [catRes, productsRes] = await Promise.all([
    fetchPublicCategory(slug),
    fetchPublicProducts(query),
  ]);

  if (!catRes.ok && catRes.status === "not_found") {
    notFound();
  }

  const basePath = `/furniture/category/${encodeURIComponent(slug)}`;

  return (
    <CatalogueShell>
      <Section spacing="sm" background="secondary" bordered>
        <Container size="wide" className="space-y-4">
          <nav aria-label="Breadcrumb" className="type-caption text-muted-foreground">
            <ol className="flex flex-wrap items-center gap-2">
              <li>
                <Link href="/furniture" className="hover:text-foreground hover:underline">
                  Furniture
                </Link>
              </li>
              {catRes.ok
                ? catRes.data.breadcrumbs.map((crumb) => (
                    <li key={crumb.id} className="flex items-center gap-2">
                      <span aria-hidden="true">/</span>
                      <Link
                        href={`/furniture/category/${encodeURIComponent(crumb.slug)}`}
                        className={
                          crumb.slug === slug
                            ? "font-medium text-foreground"
                            : "hover:text-foreground hover:underline"
                        }
                      >
                        {crumb.name}
                      </Link>
                    </li>
                  ))
                : null}
            </ol>
          </nav>

          <div className="space-y-2">
            <h1 className="type-h1 text-foreground">
              {catRes.ok ? catRes.data.category.name : "Furniture Category"}
            </h1>
            {catRes.ok && catRes.data.category.description ? (
              <p className="type-body max-w-2xl text-muted-foreground">
                {catRes.data.category.description}
              </p>
            ) : null}
          </div>

          {catRes.ok && catRes.data.children.length > 0 ? (
            <div className="flex flex-wrap gap-2 pt-2">
              {catRes.data.children.map((child) => (
                <Link
                  key={child.id}
                  href={`/furniture/category/${encodeURIComponent(child.slug)}`}
                  className="inline-flex min-h-9 items-center gap-1.5 rounded-full border border-border bg-surface px-4 py-1.5 text-sm font-medium text-foreground hover:border-primary"
                >
                  <span>{child.name}</span>
                  <span className="type-caption text-muted-foreground">
                    ({child.eligible_product_count})
                  </span>
                </Link>
              ))}
            </div>
          ) : null}
        </Container>
      </Section>

      <Section id="catalogue-grid" spacing="md" background="default">
        <Container size="wide" className="space-y-6">
          {!catRes.ok || !productsRes.ok ? (
            <CatalogueNoticeState
              tone="unavailable"
              eyebrow="Catalogue Unavailable"
              title="Unable to load category products right now"
              description={
                !catRes.ok ? catRes.message : !productsRes.ok ? productsRes.message : ""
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
                availableRoomTypes={productsRes.data.available_room_types}
                lockCategory
              />
              {productsRes.data.items.length === 0 ? (
                <CatalogueNoticeState
                  tone="empty"
                  eyebrow="Empty Category"
                  title={`No eligible products in ${catRes.data.category.name} yet`}
                  description="Try clearing active filters or browse other active categories."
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
