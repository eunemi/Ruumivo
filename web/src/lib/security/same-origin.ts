import type { NextRequest } from "next/server";
import { getAuthOrigin } from "@/lib/supabase/redirects";

/**
 * Enforces same-origin requests via Fetch Metadata (`Sec-Fetch-Site`) and `Origin`/`Referer`
 * comparison to mitigate cross-site request forgery on cookie-authenticated mutations.
 */
export function isTrustedSameOriginRequest(request: NextRequest): boolean {
  const secFetchSite = request.headers.get("sec-fetch-site");
  if (secFetchSite && secFetchSite !== "same-origin") {
    return false;
  }

  const expectedOrigins = new Set<string>([request.nextUrl.origin]);
  const configuredOrigin = getAuthOrigin(request.headers);
  if (configuredOrigin) {
    expectedOrigins.add(configuredOrigin);
  }

  const originHeader = request.headers.get("origin");
  if (originHeader) {
    return expectedOrigins.has(originHeader);
  }

  const refererHeader = request.headers.get("referer");
  if (refererHeader) {
    try {
      const refererOrigin = new URL(refererHeader).origin;
      return expectedOrigins.has(refererOrigin);
    } catch {
      return false;
    }
  }

  return false;
}
