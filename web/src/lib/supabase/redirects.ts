import {
  DEFAULT_UNAUTHENTICATED_ROUTE,
  isSupportedPostAuthPath,
} from "@/config/routes";

const LOCAL_DEV_HOST_PATTERN = /^(localhost|127\.0\.0\.1)(:\d{1,5})?$/i;

function hasUnsafeUrlSequences(value: string): boolean {
  return (
    !value ||
    !value.startsWith("/") ||
    value.startsWith("//") ||
    value.includes("\\") ||
    value.includes("@") ||
    /[\u0000-\u001f\u007f]/.test(value)
  );
}

/**
 * Resolves a validated application base origin for email confirmation and recovery links.
 * In production, requires NEXT_PUBLIC_SITE_URL to prevent Host/X-Forwarded-Host spoofing
 * while preserving explicit loopback origins during local execution.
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
 * Validates and normalizes internal redirect targets to prevent open redirects,
 * encoded bypass attempts, and redirects to unsupported/unimplemented internal paths.
 */
export function sanitizeInternalRedirect(
  candidate: string | null | undefined,
  fallback = DEFAULT_UNAUTHENTICATED_ROUTE,
): string {
  if (!candidate) {
    return fallback;
  }

  const trimmed = candidate.trim();
  if (hasUnsafeUrlSequences(trimmed)) {
    return fallback;
  }

  // Reject single- or double-encoded open-redirect tricks such as /%2f/evil.com or %252f%252fevil.com
  let decoded = trimmed;
  for (let pass = 0; pass < 2; pass += 1) {
    try {
      const nextDecoded = decodeURIComponent(decoded);
      if (nextDecoded === decoded) {
        break;
      }
      decoded = nextDecoded.trim();
      if (hasUnsafeUrlSequences(decoded)) {
        return fallback;
      }
    } catch {
      return fallback;
    }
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

    // Re-check decoded pathname against double-slash or traversal normalization
    const decodedPathname = decodeURIComponent(parsed.pathname);
    if (
      hasUnsafeUrlSequences(decodedPathname) ||
      decodedPathname.includes("/..") ||
      decodedPathname.includes("../")
    ) {
      return fallback;
    }

    if (!isSupportedPostAuthPath(parsed.pathname)) {
      return fallback;
    }

    return `${parsed.pathname}${parsed.search}`;
  } catch {
    return fallback;
  }
}
