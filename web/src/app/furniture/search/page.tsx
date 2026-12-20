import type { Metadata } from "next";
import Link from "next/link";
import { CatalogueDesignerCtaBand } from "@/components/catalogue/catalogue-sections";
import { CatalogueShell } from "@/components/catalogue/catalogue-shell";
import { CatalogueNoticeState } from "@/components/catalogue/catalogue-states";
import { FurnitureSearchBar } from "@/components/catalogue/furniture-search-bar";
import { SearchResultsView } from "@/components/catalogue/search-results-view";
import { Container, Section } from "@/components/ui";
import { buildCanonicalCataloguePath } from "@/lib/catalogue/query";
import { parseSearchQuery } from "@/lib/catalogue/search";
import { fetchPublicSearch } from "@/lib/catalogue/server-api";

export const dynamic = "force-dynamic";

export const metadata: Metadata = {
  title: "Search Furniture | Ruumivo",
  description:
    "Search published furniture by name, brand, category, style, room type, dimensions, color, material, and observed retailer pricing.",
  alternates: {
    canonical: buildCanonicalCataloguePath("/furniture/search"),
  },
  // Prevent thin dynamic search/filter permutations from entering search engine indexes.
  robots: { index: false, follow: true },
};

export default async function FurnitureSearchPage({
  searchParams,
}: {
  readonly searchParams: Promise<Record<string, string | string[] | undefined>>;
}) {
  const rawParams = await searchParams;
  const query = parseSearchQuery(rawParams);
  const res = await fetchPublicSearch(query);

  return (
    <CatalogueShell>
      <Section spacing="sm" background="secondary" bordered>
        <Container size="wide" className="space-y-2">
          <p className="type-caption text-muted-foreground">
            <Link href="/furniture" className="hover:text-foreground hover:underline">
              Furniture
            </Link>{" "}
            / Search
          </p>
          <h1 className="type-h1 text-foreground">
            {query.q ? `Search: “${query.q}”` : "Search & Filter Furniture"}
          </h1>
          <p className="type-body-sm max-w-2xl text-muted-foreground">
            Uses native exact and keyword matching with strict same-variant and
            same-offer filtering over eligible published catalogue records only.
          </p>
        </Container>
      </Section>

      <Section spacing="md" background="default">
        <Container size="wide" className="space-y-6">
          {!res.ok ? (
            <>
              <FurnitureSearchBar key={query.q ?? ""} initialQuery={query.q ?? ""} />
              <CatalogueNoticeState
                tone="unavailable"
                eyebrow={
                  res.status === "unconfigured"
                    ? "Backend Not Configured"
                    : "Search Unavailable"
                }
                title={
                  res.status === "unconfigured"
                    ? "Live furniture search awaits backend connection"
                    : "Unable to complete search right now"
                }
                description={res.message}
                retryHref="/furniture/search"
                secondaryHref="/furniture"
                secondaryLabel="Back to Catalogue"
              />
            </>
          ) : (
            <SearchResultsView query={query} result={res.data} />
          )}
        </Container>
      </Section>

      <CatalogueDesignerCtaBand />
    </CatalogueShell>
  );
}
