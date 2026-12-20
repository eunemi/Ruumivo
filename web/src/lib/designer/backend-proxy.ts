import { NextResponse, type NextRequest } from "next/server";
import { isValidUuid } from "@/lib/designer/validation";
import { isTrustedSameOriginRequest } from "@/lib/security/same-origin";
import { isSupabaseConfigured } from "@/lib/supabase/env";
import { createSupabaseServerClient } from "@/lib/supabase/server";

const LOCAL_LOOPBACK_HOSTS = new Set(["localhost", "127.0.0.1", "[::1]"]);
const BACKEND_FETCH_TIMEOUT_MS = 25000;

/**
 * Resolves the fixed trusted FastAPI backend origin from server-only environment config.
 * Never trusts client headers, query params, or NEXT_PUBLIC_* overrides.
 */
export function getTrustedApiBaseUrl(): string | null {
  const raw = process.env.RUUMIVO_API_BASE_URL?.trim();
  if (!raw) {
    return null;
  }

  try {
    const parsed = new URL(raw);
    if (parsed.protocol !== "http:" && parsed.protocol !== "https:") {
      return null;
    }
    if (parsed.username || parsed.password || parsed.search || parsed.hash) {
      return null;
    }
    if (parsed.pathname && parsed.pathname !== "/") {
      return null;
    }
    if (
      process.env.NODE_ENV === "production" &&
      parsed.protocol !== "https:" &&
      !LOCAL_LOOPBACK_HOSTS.has(parsed.hostname.toLowerCase())
    ) {
      return null;
    }
    return parsed.origin;
  } catch {
    return null;
  }
}

export function isDesignerBackendConfigured(): boolean {
  return getTrustedApiBaseUrl() !== null;
}

export function getConfiguredConsentPolicyVersion(): string {
  const raw = process.env.RUUMIVO_AI_CONSENT_POLICY_VERSION?.trim();
  if (raw && raw.length >= 2 && raw.length <= 64 && !/[\r\n\u0000]/.test(raw)) {
    return raw;
  }
  return "dpdp-v1";
}

function applyNoStoreHeaders(
  response: NextResponse,
  upstream?: Response,
): NextResponse {
  response.headers.set("Cache-Control", "private, no-store");
  response.headers.set("Pragma", "no-cache");
  if (upstream) {
    const retryAfter = upstream.headers.get("retry-after");
    if (retryAfter) {
      response.headers.set("Retry-After", retryAfter);
    }
    const requestId = upstream.headers.get("x-request-id");
    if (requestId) {
      response.headers.set("X-Request-ID", requestId);
    }
  }
  return response;
}

export function designerErrorResponse(
  status: number,
  code: string,
  message: string,
): NextResponse {
  return applyNoStoreHeaders(
    NextResponse.json(
      {
        error: {
          code,
          message,
        },
      },
      { status },
    ),
  );
}

export type ProxyAuthContext =
  | {
      readonly ok: true;
      readonly accessToken: string;
      readonly apiBaseUrl: string;
    }
  | {
      readonly ok: false;
      readonly response: NextResponse;
    };

/**
 * Verifies CSRF (for mutations), Supabase auth (`getUser()`), and trusted backend origin
 * before issuing any server-side request to FastAPI.
 */
export async function resolveAuthorizedBackendContext(
  request: NextRequest,
  options: { readonly mutating: boolean },
): Promise<ProxyAuthContext> {
  if (options.mutating && !isTrustedSameOriginRequest(request)) {
    return {
      ok: false,
      response: designerErrorResponse(
        403,
        "FORBIDDEN",
        "Forbidden request origin.",
      ),
    };
  }

  if (!isSupabaseConfigured()) {
    return {
      ok: false,
      response: designerErrorResponse(
        503,
        "AUTH_UNCONFIGURED",
        "Authentication requires a configured Supabase project.",
      ),
    };
  }

  const apiBaseUrl = getTrustedApiBaseUrl();
  if (!apiBaseUrl) {
    return {
      ok: false,
      response: designerErrorResponse(
        503,
        "BACKEND_UNCONFIGURED",
        "The Ruumivo AI backend service is not configured in this environment yet.",
      ),
    };
  }

  const supabase = await createSupabaseServerClient();
  const {
    data: { user },
    error: userError,
  } = await supabase.auth.getUser();

  if (userError || !user) {
    return {
      ok: false,
      response: designerErrorResponse(
        401,
        "UNAUTHORIZED",
        "Your session has expired. Please sign in again.",
      ),
    };
  }

  const {
    data: { session },
  } = await supabase.auth.getSession();

  if (!session?.access_token) {
    return {
      ok: false,
      response: designerErrorResponse(
        401,
        "UNAUTHORIZED",
        "Your session token is unavailable. Please sign in again.",
      ),
    };
  }

  return {
    ok: true,
    accessToken: session.access_token,
    apiBaseUrl,
  };
}

export function validateUuidParams(
  params: Readonly<Record<string, string | undefined>>,
): string | null {
  for (const [key, value] of Object.entries(params)) {
    if (!isValidUuid(value)) {
      return key;
    }
  }
  return null;
}

/**
 * Forwards an authenticated request to the trusted FastAPI origin and relays safe JSON/204 responses.
 */
export async function forwardToFastApi(params: {
  readonly request: NextRequest;
  readonly apiPath: string;
  readonly method: "GET" | "POST" | "PUT" | "PATCH" | "DELETE";
  readonly mutating: boolean;
  readonly queryString?: string;
  readonly body?: BodyInit | null;
  readonly contentType?: string;
  readonly idempotencyKey?: string | null;
  readonly timeoutMs?: number;
}): Promise<NextResponse> {
  const auth = await resolveAuthorizedBackendContext(params.request, {
    mutating: params.mutating,
  });
  if (!auth.ok) {
    return auth.response;
  }

  const safePath = params.apiPath.startsWith("/api/v1/")
    ? params.apiPath
    : `/api/v1/${params.apiPath.replace(/^\/+/, "")}`;
  const targetUrl = `${auth.apiBaseUrl}${safePath}${params.queryString ? `?${params.queryString}` : ""}`;

  const headers = new Headers();
  headers.set("Authorization", `Bearer ${auth.accessToken}`);
  headers.set("Accept", "application/json");
  if (params.contentType) {
    headers.set("Content-Type", params.contentType);
  }
  if (params.idempotencyKey) {
    headers.set("Idempotency-Key", params.idempotencyKey);
  }

  const controller = new AbortController();
  const timer = setTimeout(
    () => controller.abort(),
    params.timeoutMs ?? BACKEND_FETCH_TIMEOUT_MS,
  );

  try {
    const upstream = await fetch(targetUrl, {
      method: params.method,
      headers,
      body: params.body ?? undefined,
      cache: "no-store",
      redirect: "manual",
      signal: controller.signal,
    });

    if (upstream.status === 204) {
      return applyNoStoreHeaders(
        new NextResponse(null, { status: 204 }),
        upstream,
      );
    }

    const text = await upstream.text();
    let parsed: unknown = null;
    if (text) {
      try {
        parsed = JSON.parse(text);
      } catch {
        parsed = null;
      }
    }

    if (parsed !== null && typeof parsed === "object") {
      return applyNoStoreHeaders(
        NextResponse.json(parsed, { status: upstream.status }),
        upstream,
      );
    }

    if (!upstream.ok) {
      return applyNoStoreHeaders(
        NextResponse.json(
          {
            error: {
              code: `HTTP_${upstream.status}`,
              message: "The backend service could not complete this request.",
            },
          },
          { status: upstream.status },
        ),
        upstream,
      );
    }

    return applyNoStoreHeaders(
      new NextResponse(null, { status: upstream.status }),
      upstream,
    );
  } catch (error) {
    if (error instanceof DOMException && error.name === "AbortError") {
      return designerErrorResponse(
        504,
        "BACKEND_TIMEOUT",
        "The backend service took too long to respond.",
      );
    }
    return designerErrorResponse(
      503,
      "BACKEND_UNAVAILABLE",
      "Unable to reach the Ruumivo backend service right now.",
    );
  } finally {
    clearTimeout(timer);
  }
}

/**
 * Performs a server-component read against FastAPI using an already-verified Supabase session.
 * Returns null cleanly when the backend is unconfigured or returns non-2xx.
 */
export async function fetchFastApiServerJson<T>(
  apiPath: string,
  accessToken: string,
  timeoutMs = 5000,
): Promise<
  | { readonly ok: true; readonly data: T }
  | { readonly ok: false; readonly status: number; readonly message: string }
> {
  const apiBaseUrl = getTrustedApiBaseUrl();
  if (!apiBaseUrl) {
    return {
      ok: false,
      status: 503,
      message: "Backend API URL is not configured.",
    };
  }

  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeoutMs);

  try {
    const response = await fetch(`${apiBaseUrl}${apiPath}`, {
      method: "GET",
      headers: {
        Authorization: `Bearer ${accessToken}`,
        Accept: "application/json",
      },
      cache: "no-store",
      redirect: "manual",
      signal: controller.signal,
    });

    if (!response.ok) {
      return {
        ok: false,
        status: response.status,
        message: "Unable to load data from the backend service right now.",
      };
    }

    const data = (await response.json()) as T;
    return { ok: true, data };
  } catch {
    return {
      ok: false,
      status: 503,
      message: "Unable to reach the backend service right now.",
    };
  } finally {
    clearTimeout(timer);
  }
}
