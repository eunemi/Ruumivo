/**
 * Strict internal redirect allowlist and authentication deep-link callback parser.
 * Blocks open redirects, untrusted schemes, and raw token leakage.
 */

export const MOBILE_AUTH_SCHEME = "ruumivo";
export const MOBILE_AUTH_CALLBACK_URL = "ruumivo://auth/callback";

const ALLOWED_INTERNAL_PATHS = new Set<string>([
  "/(tabs)",
  "/(tabs)/index",
  "/(tabs)/projects",
  "/(tabs)/design",
  "/(tabs)/discover",
  "/(tabs)/profile",
  "/(auth)/welcome",
  "/(auth)/login",
  "/(auth)/signup",
  "/(auth)/verify-email",
  "/(auth)/forgot-password",
  "/(auth)/reset-password",
  "/(auth)/session-expired",
  "/onboarding",
]);

export function sanitizeMobileRedirect(
  candidate: string | null | undefined,
  fallback = "/(tabs)",
): string {
  if (!candidate || typeof candidate !== "string") {
    return fallback;
  }
  const trimmed = candidate.trim();
  if (!trimmed.startsWith("/") || trimmed.startsWith("//") || trimmed.includes("://")) {
    return fallback;
  }
  if (trimmed.includes("\\") || /[\r\n\u0000]/.test(trimmed)) {
    return fallback;
  }
  const pathOnly = trimmed.split("?")[0]?.split("#")[0] ?? "";
  if (ALLOWED_INTERNAL_PATHS.has(pathOnly)) {
    return pathOnly;
  }
  return fallback;
}

export type ParsedAuthCallback =
  | {
      readonly ok: true;
      readonly code: string;
      readonly flowType: "signup" | "recovery" | "unknown";
    }
  | {
      readonly ok: false;
      readonly reason: "invalid_scheme" | "invalid_destination" | "provider_error" | "missing_code";
      readonly message: string;
    };

/**
 * Validates `ruumivo://auth/callback?code=...&type=...` without echoing raw tokens/codes.
 * Production builds should additionally enable verified Android App Links / iOS Universal Links.
 */
export function parseAuthCallbackUrl(rawUrl: string): ParsedAuthCallback {
  let parsed: URL;
  try {
    parsed = new URL(rawUrl);
  } catch {
    return {
      ok: false,
      reason: "invalid_destination",
      message: "This authentication link is malformed. Request a fresh link.",
    };
  }

  const scheme = parsed.protocol.replace(/:$/, "").toLowerCase();
  if (scheme !== MOBILE_AUTH_SCHEME) {
    return {
      ok: false,
      reason: "invalid_scheme",
      message: "This link does not belong to Ruumivo.",
    };
  }

  const normalizedHost = parsed.hostname.toLowerCase();
  const normalizedPath = parsed.pathname.replace(/\/+$/, "");
  const isCallbackRoute =
    (normalizedHost === "auth" && normalizedPath === "/callback") ||
    (normalizedHost === "" && normalizedPath === "/auth/callback");

  if (!isCallbackRoute) {
    return {
      ok: false,
      reason: "invalid_destination",
      message: "This authentication destination is not permitted.",
    };
  }

  const errorCode = parsed.searchParams.get("error_code") ?? parsed.searchParams.get("error");
  if (errorCode) {
    return {
      ok: false,
      reason: "provider_error",
      message: "This verification or recovery link is invalid or has expired. Request a new link.",
    };
  }

  // Reject implicit fragment token URLs (`#access_token=...`); enforce PKCE code exchange only.
  if (parsed.hash && parsed.hash.length > 1) {
    return {
      ok: false,
      reason: "missing_code",
      message: "Unsupported authentication link format. Request a fresh link.",
    };
  }

  const code = parsed.searchParams.get("code")?.trim();
  if (!code || code.length < 8 || code.length > 512) {
    return {
      ok: false,
      reason: "missing_code",
      message: "Verification code is missing or expired. Request a new link.",
    };
  }

  const rawType = parsed.searchParams.get("type")?.trim().toLowerCase();
  const flowType =
    rawType === "recovery" ? "recovery" : rawType === "signup" ? "signup" : "unknown";

  return { ok: true, code, flowType };
}
