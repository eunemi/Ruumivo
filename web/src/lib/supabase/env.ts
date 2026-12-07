export interface SupabaseEnvConfig {
  readonly url: string;
  readonly publishableKey: string;
}

function isValidHttpUrl(candidate: string): boolean {
  try {
    const parsed = new URL(candidate);
    return parsed.protocol === "https:" || parsed.protocol === "http:";
  } catch {
    return false;
  }
}

function readPublicEnv(): {
  readonly url: string;
  readonly publishableKey: string;
} {
  // Static property access is required so Next.js inlines NEXT_PUBLIC_* into browser bundles.
  const url = process.env.NEXT_PUBLIC_SUPABASE_URL?.trim() ?? "";
  const publishableKey =
    process.env.NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY?.trim() ?? "";

  return { url, publishableKey };
}

/**
 * Returns true when public Supabase environment variables are present and structurally valid.
 */
export function isSupabaseConfigured(): boolean {
  const { url, publishableKey } = readPublicEnv();
  return Boolean(publishableKey) && isValidHttpUrl(url);
}

/**
 * Reads and validates public Supabase configuration without exposing credential values in errors.
 */
export function getSupabaseEnv(): SupabaseEnvConfig {
  const { url, publishableKey } = readPublicEnv();

  if (!url || !publishableKey) {
    throw new Error(
      "Supabase is not configured. Set NEXT_PUBLIC_SUPABASE_URL and NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY in web/.env.local (see web/.env.example).",
    );
  }

  if (!isValidHttpUrl(url)) {
    throw new Error(
      "Invalid NEXT_PUBLIC_SUPABASE_URL format. Expected an http:// or https:// Supabase project URL.",
    );
  }

  return { url, publishableKey };
}
