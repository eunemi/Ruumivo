import type { MetadataRoute } from "next";
import {
  fetchPublicBrands,
  fetchPublicCategories,
  fetchPublicProducts,
  fetchPublicStyles,
} from "@/lib/catalogue/server-api";
import type { PublicCategorySummary } from "@/types/public-catalogue";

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

function collectCategorySlugs(
  nodes: ReadonlyArray<PublicCategorySummary>,
): string[] {
  const out: string[] = [];
  for (const node of nodes) {
    out.push(node.slug);
    if (node.children.length > 0) {
      out.push(...collectCategorySlugs(node.children));
    }
  }
  return out;
}

/**
 * Generates clean sitemap entries strictly for eligible public routes.
 * Never includes admin routes, draft products, private media, or signed URLs.
 */
export default async function sitemap(): Promise<MetadataRoute.Sitemap> {
  const origin = resolveSiteOrigin();
  const entries: MetadataRoute.Sitemap = [
    { url: `${origin}/`, changeFrequency: "weekly", priority: 1.0 },
    { url: `${origin}/furniture`, changeFrequency: "daily", priority: 0.9 },
  ];

  const [catsRes, stylesRes, brandsRes, firstProdsRes] = await Promise.all([
    fetchPublicCategories(),
    fetchPublicStyles(),
    fetchPublicBrands(),
    fetchPublicProducts({ currency: "INR", sort_by: "newest", page: 1, limit: 100 }),
  ]);

  if (catsRes.ok) {
    for (const slug of collectCategorySlugs(catsRes.data.items)) {
      entries.push({
        url: `${origin}/furniture/category/${encodeURIComponent(slug)}`,
        changeFrequency: "weekly",
        priority: 0.8,
      });
    }
  }
  if (stylesRes.ok) {
    for (const style of stylesRes.data.items) {
      if (style.eligible_product_count > 0) {
        entries.push({
          url: `${origin}/furniture/style/${encodeURIComponent(style.slug)}`,
          changeFrequency: "weekly",
          priority: 0.7,
        });
      }
    }
  }
  if (brandsRes.ok) {
    for (const brand of brandsRes.data.items) {
      if (brand.eligible_product_count > 0) {
        entries.push({
          url: `${origin}/furniture/brand/${encodeURIComponent(brand.slug)}`,
          changeFrequency: "weekly",
          priority: 0.7,
        });
      }
    }
  }
  const MAX_SITEMAP_PAGES = 10;
  for (let page = 1; page <= MAX_SITEMAP_PAGES; page += 1) {
    const prodsRes =
      page === 1
        ? firstProdsRes
        : await fetchPublicProducts({
            currency: "INR",
            sort_by: "newest",
            page,
            limit: 100,
          });
    if (!prodsRes.ok) {
      break;
    }
    for (const product of prodsRes.data.items) {
      entries.push({
        url: `${origin}/furniture/product/${encodeURIComponent(product.slug)}`,
        lastModified: product.updated_at,
        changeFrequency: "weekly",
        priority: 0.8,
      });
    }
    if (page >= prodsRes.data.total_pages) {
      break;
    }
  }

  return entries;
}
