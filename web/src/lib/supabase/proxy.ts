import { createServerClient } from "@supabase/ssr";
import { NextResponse, type NextRequest } from "next/server";
import { getSupabaseEnv, isSupabaseConfigured } from "@/lib/supabase/env";
import type { Database } from "@/types/database";

const AUTH_NO_STORE_PATHS = [
  "/login",
  "/signup",
  "/forgot-password",
  "/reset-password",
  "/auth/",
];

function isAuthPath(pathname: string): boolean {
  return AUTH_NO_STORE_PATHS.some((prefix) => pathname.startsWith(prefix));
}

/**
 * Refreshes Supabase SSR auth cookies across Next.js App Router requests
 * and prevents public caching of personalized or auth-flow responses.
 */
export async function updateSession(request: NextRequest): Promise<NextResponse> {
  let supabaseResponse = NextResponse.next({
    request,
  });

  if (!isSupabaseConfigured()) {
    if (isAuthPath(request.nextUrl.pathname)) {
      supabaseResponse.headers.set("Cache-Control", "private, no-store");
    }
    return supabaseResponse;
  }

  const { url, publishableKey } = getSupabaseEnv();

  const supabase = createServerClient<Database>(url, publishableKey, {
    cookies: {
      getAll() {
        return request.cookies.getAll();
      },
      setAll(cookiesToSet) {
        cookiesToSet.forEach(({ name, value }) => {
          request.cookies.set(name, value);
        });

        supabaseResponse = NextResponse.next({
          request,
        });

        cookiesToSet.forEach(({ name, value, options }) => {
          supabaseResponse.cookies.set(name, value, options);
        });
      },
    },
  });

  // Always call getUser() immediately so expired tokens refresh reliably via cookies
  // and identity is validated against the Supabase Auth server.
  const {
    data: { user },
  } = await supabase.auth.getUser();

  if (user || isAuthPath(request.nextUrl.pathname)) {
    supabaseResponse.headers.set("Cache-Control", "private, no-store");
  }

  return supabaseResponse;
}
