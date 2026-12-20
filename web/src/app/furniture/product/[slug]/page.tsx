import type { Metadata } from "next";
import { notFound } from "next/navigation";
import { CatalogueDesignerCtaBand } from "@/components/catalogue/catalogue-sections";
import { CatalogueShell } from "@/components/catalogue/catalogue-shell";
import { CatalogueNoticeState } from "@/components/catalogue/catalogue-states";
import { ProductDetailWorkspace } from "@/components/catalogue/product-detail-workspace";
import { Container, Section } from "@/components/ui";
import { isValidPublicSlug } from "@/lib/catalogue/constants";
import { buildCanonicalCataloguePath } from "@/lib/catalogue/query";
import { buildSafeProductJsonLd } from "@/lib/catalogue/search";
import {
  fetchPublicProductDetail,
  fetchPublicRelatedProducts,
} from "@/lib/catalogue/server-api";

export const dynamic = "force-dynamic";

function resolveSiteOrigin(): string {
  const configured = process.env.NEXT_PUBLIC_SITE_URL?.trim();
  if (configured) {
    try {
      return new URL(configured).origin;
    } catch {
      return "https://ruumivo.example";
    }
  }
  return "http://localhost:3000";
}

export async function generateMetadata({
  params,
}: {
  readonly params: Promise<{ readonly slug: string }>;
}): Promise<Metadata> {
  const { slug } = await params;
  if (!isValidPublicSlug(slug)) {
    return { title: "Product Not Found | Ruumivo" };
  }
  const res = await fetchPublicProductDetail(slug);
  if (!res.ok) {
    return { title: "Furniture Product | Ruumivo" };
  }
  const product = res.data;
  const description =
    product.short_description ??
    `Explore specifications, eligible variants, and observed external retailer pricing for ${product.name} on Ruumivo.`;
  return {
    title: `${product.name} | Ruumivo`,
    description,
    alternates: {
      canonical: buildCanonicalCataloguePath(`/furniture/product/${product.slug}`),
    },
    openGraph: {
      title: `${product.name} | Ruumivo`,
      description,
      type: "website",
    },
  };
}

export default async function FurnitureProductDetailPage({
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
  const sp = await searchParams;
  const requestedVariant =
    typeof sp.variant === "string" ? sp.variant : undefined;

  const [detailRes, relatedRes] = await Promise.all([
    fetchPublicProductDetail(slug),
    fetchPublicRelatedProducts(slug, "INR", 4),
  ]);

  if (!detailRes.ok && detailRes.status === "not_found") {
    notFound();
  }

  const origin = resolveSiteOrigin();
  const jsonLdNodes = detailRes.ok
    ? buildSafeProductJsonLd(detailRes.data, origin)
    : [];

  return (
    <CatalogueShell>
      {jsonLdNodes.length > 0 ? (
        <script
          type="application/ld+json"
          // Escaping '<' prevents breaking out of the script element on untrusted text.
          dangerouslySetInnerHTML={{
            __html: JSON.stringify(jsonLdNodes).replace(/</g, "\\u003c"),
          }}
        />
      ) : null}

      {!detailRes.ok ? (
        <Section spacing="md" background="default">
          <Container size="wide">
            <CatalogueNoticeState
              tone="unavailable"
              eyebrow={
                detailRes.status === "unconfigured"
                  ? "Backend Not Configured"
                  : "Product Unavailable"
              }
              title={
                detailRes.status === "unconfigured"
                  ? "Live furniture details await backend connection"
                  : "Unable to load product details right now"
              }
              description={detailRes.message}
              retryHref={`/furniture/product/${encodeURIComponent(slug)}`}
              secondaryHref="/furniture"
              secondaryLabel="Back to Catalogue"
            />
          </Container>
        </Section>
      ) : (
        <ProductDetailWorkspace
          product={detailRes.data}
          initialVariantId={requestedVariant}
          relatedProducts={relatedRes.ok ? relatedRes.data.items : []}
          relatedBasis={relatedRes.ok ? relatedRes.data.selection_basis : undefined}
        />
      )}

      <CatalogueDesignerCtaBand />
    </CatalogueShell>
  );
}
