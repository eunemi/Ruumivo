import type { MetadataRoute } from "next";

const allowIndexing =
  process.env.NODE_ENV === "production" &&
  process.env.ALLOW_INDEXING === "true";

export default function robots(): MetadataRoute.Robots {
  if (!allowIndexing) {
    return {
      rules: {
        userAgent: "*",
        disallow: "/",
      },
    };
  }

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
        "/signup",
      ],
    },
  };
}
