import { createServerClient } from "@supabase/ssr";
import { isAuthRetryableFetchError } from "@supabase/auth-js";
import { NextResponse, type NextRequest } from "next/server";
import {
  DEFAULT_AUTHENTICATED_ROUTE,
  isAuthNoStoreRoute,
  isGuestOnlyRoute,
  isProtectedApiRoute,
  isProtectedRoute,
  LOGIN_ROUTE,
} from "@/config/routes";
import { getSupabaseEnv, isSupabaseConfigured } from "@/lib/supabase/env";
import { sanitizeInternalRedirect } from "@/lib/supabase/redirects";
import type { Database } from "@/types/database";

function applyPrivateNoStoreHeaders(response: NextResponse): NextResponse {
  response.headers.set("Cache-Control", "private, no-store");
  return response;
}

function createRedirectWithCookies(
  target: URL,
  cookieSource: NextResponse,
): NextResponse {
  const redirectResponse = NextResponse.redirect(target);
  cookieSource.cookies.getAll().forEach((cookie) => {
    redirectResponse.cookies.set(cookie);
  });
  return applyPrivateNoStoreHeaders(redirectResponse);
}

function createJsonWithCookies(
  body: Record<string, unknown>,
  status: number,
  cookieSource: NextResponse,
): NextResponse {
  const jsonResponse = NextResponse.json(body, { status });
  cookieSource.cookies.getAll().forEach((cookie) => {
    jsonResponse.cookies.set(cookie);
  });
  return applyPrivateNoStoreHeaders(jsonResponse);
}

/**
 * Refreshes Supabase SSR auth cookies cleanly on non-asset requests, guards protected routes
 * early (defense-in-depth alongside server-side guards), and redirects authenticated guests away from `/login` / `/signup`.
 */
export async function updateSession(request: NextRequest): Promise<NextResponse> {
  const pathname = request.nextUrl.pathname;
  let supabaseResponse = NextResponse.next({
    request,
  });

  if (!isSupabaseConfigured()) {
    if (isProtectedApiRoute(pathname)) {
      return applyPrivateNoStoreHeaders(
        NextResponse.json(
          { error: "Supabase authentication is not configured yet." },
          { status: 503 },
        ),
      );
    }

    if (isProtectedRoute(pathname)) {
      const loginUrl = request.nextUrl.clone();
      loginUrl.pathname = LOGIN_ROUTE;
      loginUrl.search = "";
      loginUrl.searchParams.set("auth_error", "config_missing");
      loginUrl.searchParams.set(
        "next",
        sanitizeInternalRedirect(
          `${pathname}${request.nextUrl.search}`,
          DEFAULT_AUTHENTICATED_ROUTE,
        ),
      );
      return applyPrivateNoStoreHeaders(NextResponse.redirect(loginUrl));
    }

    if (isAuthNoStoreRoute(pathname)) {
      return applyPrivateNoStoreHeaders(supabaseResponse);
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

  // Validate session against the Supabase Auth server immediately after client creation.
  const {
    data: { user },
    error: userError,
  } = await supabase.auth.getUser();

  if (isProtectedApiRoute(pathname)) {
    if (userError && isAuthRetryableFetchError(userError)) {
      return createJsonWithCookies(
        { error: "Authentication service is temporarily unavailable." },
        503,
        supabaseResponse,
      );
    }

    if (!user) {
      return createJsonWithCookies(
        { error: "Authentication is required." },
        401,
        supabaseResponse,
      );
    }
  }

  if (isProtectedRoute(pathname)) {
    // Allow transient upstream outages to hit the route's error boundary instead of false logout redirects.
    if (userError && isAuthRetryableFetchError(userError)) {
      return applyPrivateNoStoreHeaders(supabaseResponse);
    }

    if (!user) {
      const loginUrl = request.nextUrl.clone();
      loginUrl.pathname = LOGIN_ROUTE;
      loginUrl.search = "";
      loginUrl.searchParams.set(
        "next",
        sanitizeInternalRedirect(
          `${pathname}${request.nextUrl.search}`,
          DEFAULT_AUTHENTICATED_ROUTE,
        ),
      );
      loginUrl.searchParams.set("auth_reason", "auth_required");
      return createRedirectWithCookies(loginUrl, supabaseResponse);
    }
  }

  if (isGuestOnlyRoute(pathname) && user && !userError) {
    const nextDestination = sanitizeInternalRedirect(
      request.nextUrl.searchParams.get("next"),
      DEFAULT_AUTHENTICATED_ROUTE,
    );
    const targetUrl = request.nextUrl.clone();
    targetUrl.pathname = "/";
    targetUrl.search = "";
    const resolvedTarget = new URL(nextDestination, targetUrl);
    return createRedirectWithCookies(resolvedTarget, supabaseResponse);
  }

  if (user || isAuthNoStoreRoute(pathname)) {
    return applyPrivateNoStoreHeaders(supabaseResponse);
  }

  return supabaseResponse;
}
