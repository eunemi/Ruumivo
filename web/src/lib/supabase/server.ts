import { createServerClient } from "@supabase/ssr";
import { cookies } from "next/headers";
import { getSupabaseEnv } from "@/lib/supabase/env";
import type { Database } from "@/types/database";

/**
 * Creates a per-request Supabase SSR client for Server Components, Server Actions, and Route Handlers.
 * Importing `next/headers` enforces server-only bundling in Next.js App Router.
 * Never cache or share this instance across requests; session-refresh middleware will be added with Auth.
 */
export async function createSupabaseServerClient() {
  const { url, publishableKey } = getSupabaseEnv();
  const cookieStore = await cookies();

  return createServerClient<Database>(url, publishableKey, {
    cookies: {
      getAll() {
        return cookieStore.getAll();
      },
      setAll(cookiesToSet) {
        try {
          cookiesToSet.forEach(({ name, value, options }) => {
            cookieStore.set(name, value, options);
          });
        } catch {
          // `setAll` throws when invoked from a Server Component with read-only headers;
          // future Auth session-refresh middleware will persist refreshed tokens on responses.
        }
      },
    },
  });
}
