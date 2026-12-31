import { createClient, type SupabaseClient } from "@supabase/supabase-js";
import type { MobileAppConfig } from "../config/env";
import { SecureSessionStorage } from "./secure-storage";

let cachedClient: SupabaseClient | null = null;
let cachedSignature: string | null = null;

/**
 * Creates a singleton Supabase client strictly when valid public config exists.
 * Uses PKCE (`flowType: "pkce"`), `detectSessionInUrl: false`, and chunked SecureStore.
 * Returns `null` when unconfigured (fail-closed, zero fake sessions).
 */
export function getMobileSupabaseClient(
  config: MobileAppConfig,
): SupabaseClient | null {
  if (
    !config.supabaseUrl ||
    !config.supabasePublishableKey ||
    config.errors.length > 0
  ) {
    return null;
  }
  const sig = `${config.supabaseUrl}|${config.supabasePublishableKey}`;
  if (cachedClient && cachedSignature === sig) {
    return cachedClient;
  }
  cachedSignature = sig;
  cachedClient = createClient(config.supabaseUrl, config.supabasePublishableKey, {
    auth: {
      storage: SecureSessionStorage,
      autoRefreshToken: true,
      persistSession: true,
      detectSessionInUrl: false,
      flowType: "pkce",
    },
  });
  return cachedClient;
}
