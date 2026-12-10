const LOCAL_DEV_HOST_PATTERN = /^(localhost|127\.0\.0\.1)(:\d{1,5})?$/i;

const DISALLOWED_REDIRECT_PREFIXES = ["/auth/"];

/**
 * Resolves a validated application base origin for email confirmation and recovery links.
 * In production, requires NEXT_PUBLIC_SITE_URL to prevent Host/X-Forwarded-Host spoofing.
 */
export function getAuthOrigin(requestHeaders?: Pick<Headers, "get">): string | null {
  const configuredSiteUrl = process.env.NEXT_PUBLIC_SITE_URL?.trim();

  if (configuredSiteUrl) {
    try {
      const parsed = new URL(configuredSiteUrl);
      if (parsed.protocol === "https:" || parsed.protocol === "http:") {
        return parsed.origin;
      }
    } catch {
      return null;
    }

    return null;
  }

  const hostHeader = requestHeaders?.get("host")?.trim();
  if (hostHeader && LOCAL_DEV_HOST_PATTERN.test(hostHeader)) {
    return `http://${hostHeader}`;
  }

  if (process.env.NODE_ENV === "production") {
    return null;
  }

  return "http://localhost:3000";
}

/**
 * Validates and normalizes internal redirect targets to prevent open redirects.
 */
export function sanitizeInternalRedirect(
  candidate: string | null | undefined,
  fallback = "/",
): string {
  if (!candidate) {
    return fallback;
  }

  const trimmed = candidate.trim();
  if (
    !trimmed ||
    !trimmed.startsWith("/") ||
    trimmed.startsWith("//") ||
    trimmed.includes("\\") ||
    /[\u0000-\u001f\u007f]/.test(trimmed)
  ) {
    return fallback;
  }

  try {
    const parsed = new URL(trimmed, "http://ruumivo.internal");
    if (
      parsed.origin !== "http://ruumivo.internal" ||
      !parsed.pathname.startsWith("/") ||
      parsed.pathname.startsWith("//")
    ) {
      return fallback;
    }

    if (
      DISALLOWED_REDIRECT_PREFIXES.some((prefix) =>
        parsed.pathname.startsWith(prefix),
      )
    ) {
      return fallback;
    }

    return `${parsed.pathname}${parsed.search}`;
  } catch {
    return fallback;
  }
}
