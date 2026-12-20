import { getTrustedApiBaseUrl } from "@/lib/designer/backend-proxy";
import { isSupabaseConfigured } from "@/lib/supabase/env";
import { createSupabaseServerClient } from "@/lib/supabase/server";
import type { AdminMeResponse, ServerAdminAccessResult } from "@/types/admin";

const ADMIN_FETCH_TIMEOUT_MS = 10_000;

/**
 * Server-only authoritative admin access resolver.
 * Always calls FastAPI `GET /api/v1/admin/me` with `cache: "no-store"` and the
 * verified Supabase SSR session bearer token. Never reads `localStorage`,
 * client-supplied headers, or `NEXT_PUBLIC_*` privilege config.
 */
export async function getServerAdminAccess(): Promise<ServerAdminAccessResult> {
  if (!isSupabaseConfigured()) {
    return {
      status: "unconfigured",
      message: "Supabase authentication is not configured in this environment.",
    };
  }

  const apiBaseUrl = getTrustedApiBaseUrl();
  if (!apiBaseUrl) {
    return {
      status: "unconfigured",
      message: "Authoritative administrative backend URL is not configured.",
    };
  }

  try {
    const supabase = await createSupabaseServerClient();
    const {
      data: { user },
      error: userError,
    } = await supabase.auth.getUser();

    if (userError || !user) {
      return {
        status: "unauthenticated",
        reason: "auth_required",
      };
    }

    const {
      data: { session },
    } = await supabase.auth.getSession();

    const accessToken = session?.access_token;
    if (!accessToken) {
      return {
        status: "unauthenticated",
        reason: "session_missing",
      };
    }

    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), ADMIN_FETCH_TIMEOUT_MS);
    let upstream: Response;
    try {
      upstream = await fetch(`${apiBaseUrl}/api/v1/admin/me`, {
        method: "GET",
        headers: {
          Authorization: `Bearer ${accessToken}`,
          Accept: "application/json",
        },
        cache: "no-store",
        signal: controller.signal,
      });
    } finally {
      clearTimeout(timer);
    }

    if (upstream.status === 401) {
      return {
        status: "unauthenticated",
        reason: "session_expired",
      };
    }

    if (upstream.status === 403) {
      let code = "ADMIN_PERMISSION_DENIED";
      let message = "You do not have permission to access this administrative area.";
      try {
        const body = (await upstream.json()) as {
          error?: { code?: string; message?: string };
        };
        if (body.error?.code) {
          code = body.error.code;
        }
        if (body.error?.message) {
          message = body.error.message;
        }
      } catch {
        // Keep generic fail-closed message.
      }
      if (code === "ADMIN_AUTHORIZATION_NOT_CONFIGURED") {
        return { status: "unconfigured", message };
      }
      return { status: "denied", code, message };
    }

    if (!upstream.ok) {
      return {
        status: "unavailable",
        message: "Administrative authorization service is temporarily unavailable.",
      };
    }

    const data = (await upstream.json()) as AdminMeResponse;
    if (
      !data ||
      !Array.isArray(data.roles) ||
      !Array.isArray(data.permissions) ||
      !data.permissions.includes("admin.access")
    ) {
      return {
        status: "denied",
        code: "ADMIN_PERMISSION_DENIED",
        message: "Administrative access permission is required.",
      };
    }

    return { status: "authorized", admin: data };
  } catch {
    return {
      status: "unavailable",
      message: "Unable to verify administrative authorization right now.",
    };
  }
}
