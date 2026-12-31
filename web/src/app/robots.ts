import type { MetadataRoute } from "next";

const allowIndexing =
  process.env.NODE_ENV === "production" &&
  process.env.ALLOW_INDEXING === "true";

function resolveConfiguredHttpsSitemap(): string | undefined {
  const configured = process.env.NEXT_PUBLIC_SITE_URL?.trim();
  if (!configured) {
    return undefined;
  }
  try {
    const parsed = new URL(configured);
    if (parsed.protocol === "https:") {
      return `${parsed.origin}/sitemap.xml`;
    }
    return undefined;
  } catch {
    return undefined;
  }
}

export default function robots(): MetadataRoute.Robots {
  if (!allowIndexing) {
    return {
      rules: {
        userAgent: "*",
        disallow: "/",
      },
    };
  }

  const sitemap = resolveConfiguredHttpsSitemap();
  return {
    rules: {
      userAgent: "*",
      allow: ["/", "/furniture"],
      disallow: [
        "/admin",
        "/api",
        "/auth",
        "/dashboard",
        "/designer",
        "/forgot-password",
        "/furniture/search",
        "/login",
        "/projects",
        "/reset-password",
        "/settings",
        "/shopping-list",
        "/signup",
        "/wishlist",
      ],
    },
    ...(sitemap ? { sitemap } : {}),
  };
}
