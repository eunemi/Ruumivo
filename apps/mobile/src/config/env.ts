/**
 * Validated mobile public runtime configuration.
 * All EXPO_PUBLIC_* values are publicly readable inside app bundles.
 * Never store service-role keys, AI keys, database credentials, or JWT secrets here.
 */

import type { MobileAppEnvironment } from "../types/api";

export interface RawMobileEnv {
  readonly EXPO_PUBLIC_APP_ENV?: string | undefined;
  readonly EXPO_PUBLIC_API_BASE_URL?: string | undefined;
  readonly EXPO_PUBLIC_SUPABASE_URL?: string | undefined;
  readonly EXPO_PUBLIC_SUPABASE_PUBLISHABLE_KEY?: string | undefined;
}

export interface MobileAppConfig {
  readonly appEnv: MobileAppEnvironment;
  readonly apiBaseUrl: string | null;
  readonly supabaseUrl: string | null;
  readonly supabasePublishableKey: string | null;
  readonly isDevelopment: boolean;
  readonly isProduction: boolean;
  readonly errors: ReadonlyArray<string>;
}

const VALID_ENVS = new Set<MobileAppEnvironment>([
  "development",
  "preview",
  "production",
]);

const LOOPBACK_HOSTS = new Set(["localhost", "127.0.0.1", "[::1]", "0.0.0.0"]);

function normalizeEnv(raw: string | undefined): MobileAppEnvironment {
  const cleaned = raw?.trim().toLowerCase() ?? "development";
  if (VALID_ENVS.has(cleaned as MobileAppEnvironment)) {
    return cleaned as MobileAppEnvironment;
  }
  return "development";
}

function validateOriginUrl(
  raw: string | undefined,
  label: string,
  appEnv: MobileAppEnvironment,
  errors: string[],
): string | null {
  const trimmed = raw?.trim();
  if (!trimmed) {
    return null;
  }
  try {
    const parsed = new URL(trimmed);
    if (parsed.protocol !== "http:" && parsed.protocol !== "https:") {
      errors.push(`${label} must use http or https.`);
      return null;
    }
    if (parsed.username || parsed.password || parsed.search || parsed.hash) {
      errors.push(`${label} must not contain credentials, query params, or hash fragments.`);
      return null;
    }
    if (parsed.pathname && parsed.pathname !== "/") {
      errors.push(`${label} must be an origin without a base path.`);
      return null;
    }
    if (appEnv === "production") {
      if (parsed.protocol !== "https:") {
        errors.push(`${label} must use HTTPS in production.`);
        return null;
      }
      if (LOOPBACK_HOSTS.has(parsed.hostname.toLowerCase())) {
        errors.push(`${label} cannot point to localhost/loopback in production.`);
        return null;
      }
    }
    return parsed.origin;
  } catch {
    errors.push(`${label} is not a valid URL.`);
    return null;
  }
}

function looksLikePrivilegedSupabaseKey(key: string): boolean {
  if (/^sb_secret_/i.test(key)) {
    return true;
  }
  if (/service[_-]?role/i.test(key)) {
    return true;
  }
  const parts = key.split(".");
  if (parts.length === 3 && parts[1]) {
    try {
      const normalized = parts[1].replace(/-/g, "+").replace(/_/g, "/");
      const padded = normalized.padEnd(Math.ceil(normalized.length / 4) * 4, "=");
      if (typeof atob === "function") {
        const decoded = atob(padded);
        if (/"role"\s*:\s*"service_role"/i.test(decoded)) {
          return true;
        }
      }
    } catch {
      // Ignore malformed JWT-like strings cleanly.
    }
  }
  return false;
}

export function createMobileAppConfig(env: RawMobileEnv): MobileAppConfig {
  const errors: string[] = [];
  const rawEnv = env.EXPO_PUBLIC_APP_ENV?.trim().toLowerCase();
  if (rawEnv && !VALID_ENVS.has(rawEnv as MobileAppEnvironment)) {
    errors.push(`EXPO_PUBLIC_APP_ENV must be one of development, preview, or production.`);
  }
  const appEnv = normalizeEnv(env.EXPO_PUBLIC_APP_ENV);

  const apiBaseUrl = validateOriginUrl(
    env.EXPO_PUBLIC_API_BASE_URL,
    "EXPO_PUBLIC_API_BASE_URL",
    appEnv,
    errors,
  );
  const supabaseUrl = validateOriginUrl(
    env.EXPO_PUBLIC_SUPABASE_URL,
    "EXPO_PUBLIC_SUPABASE_URL",
    appEnv,
    errors,
  );

  let supabasePublishableKey: string | null = null;
  const rawKey = env.EXPO_PUBLIC_SUPABASE_PUBLISHABLE_KEY?.trim();
  if (rawKey) {
    if (looksLikePrivilegedSupabaseKey(rawKey)) {
      errors.push(
        "EXPO_PUBLIC_SUPABASE_PUBLISHABLE_KEY must never contain a secret or service_role key.",
      );
    } else {
      supabasePublishableKey = rawKey;
    }
  }

  return {
    appEnv,
    apiBaseUrl,
    supabaseUrl,
    supabasePublishableKey,
    isDevelopment: appEnv === "development",
    isProduction: appEnv === "production",
    errors,
  };
}

/**
 * Static EXPO_PUBLIC_* reads allow Expo Metro to inline public configuration safely.
 */
export function loadMobileAppConfig(): MobileAppConfig {
  return createMobileAppConfig({
    EXPO_PUBLIC_APP_ENV: process.env.EXPO_PUBLIC_APP_ENV,
    EXPO_PUBLIC_API_BASE_URL: process.env.EXPO_PUBLIC_API_BASE_URL,
    EXPO_PUBLIC_SUPABASE_URL: process.env.EXPO_PUBLIC_SUPABASE_URL,
    EXPO_PUBLIC_SUPABASE_PUBLISHABLE_KEY:
      process.env.EXPO_PUBLIC_SUPABASE_PUBLISHABLE_KEY,
  });
}
