/**
 * Typed mobile API client foundation built on native `fetch`.
 * Enforces trusted base URL, timeouts, cancellation, safe error normalization,
 * and ZERO automatic retries for non-idempotent mutations or paid AI operations.
 */

import type { HealthResponse } from "../types/api";
import { MobileLogger } from "../utils/logger";
import { ApiError, NetworkError, RequestTimeoutError } from "./errors";

export type HttpMethod = "GET" | "POST" | "PUT" | "PATCH" | "DELETE";

export interface MobileApiRequestOptions {
  readonly method?: HttpMethod;
  readonly body?: unknown;
  readonly headers?: Readonly<Record<string, string>>;
  readonly timeoutMs?: number;
  readonly signal?: AbortSignal;
  readonly idempotencyKey?: string;
}

export interface MobileApiClientOptions {
  readonly baseUrl: string | null;
  readonly defaultTimeoutMs?: number;
  readonly logger?: MobileLogger;
  readonly fetchImpl?: typeof fetch;
  /** Future Supabase Auth integration hook; returns null until auth milestone lands. */
  readonly getAccessToken?: () => Promise<string | null> | string | null;
}

const DEFAULT_TIMEOUT_MS = 10_000;

function extractApiError(
  status: number,
  payload: unknown,
  requestId: string | null,
): ApiError {
  if (payload && typeof payload === "object" && "error" in payload) {
    const err = (payload as { error?: { code?: unknown; message?: unknown } }).error;
    const code = typeof err?.code === "string" && err.code.trim() ? err.code : `HTTP_${status}`;
    const message =
      typeof err?.message === "string" && err.message.trim()
        ? err.message
        : "The server could not complete this request.";
    return new ApiError({ status, code, message, requestId });
  }
  return new ApiError({
    status,
    code: `HTTP_${status}`,
    message: "The server could not complete this request.",
    requestId,
  });
}

export class MobileApiClient {
  private readonly baseUrl: string | null;
  private readonly defaultTimeoutMs: number;
  private readonly logger: MobileLogger;
  private readonly fetchImpl: typeof fetch;
  private readonly getAccessToken?: () => Promise<string | null> | string | null;

  constructor(options: MobileApiClientOptions) {
    this.baseUrl = options.baseUrl ? options.baseUrl.replace(/\/+$/, "") : null;
    this.defaultTimeoutMs = options.defaultTimeoutMs ?? DEFAULT_TIMEOUT_MS;
    this.logger = options.logger ?? new MobileLogger(false);
    this.fetchImpl = options.fetchImpl ?? globalThis.fetch;
    this.getAccessToken = options.getAccessToken;
  }

  get isConfigured(): boolean {
    return this.baseUrl !== null;
  }

  async request<T>(
    path: string,
    options: MobileApiRequestOptions = {},
  ): Promise<T> {
    if (!this.baseUrl) {
      throw new ApiError({
        status: 503,
        code: "API_UNCONFIGURED",
        message: "EXPO_PUBLIC_API_BASE_URL is not configured.",
      });
    }
    if (!path.startsWith("/") || path.startsWith("//") || path.includes("://")) {
      throw new ApiError({
        status: 400,
        code: "INVALID_API_PATH",
        message: "API requests must use a relative path against the trusted base URL.",
      });
    }

    const method = options.method ?? "GET";
    const timeoutMs = options.timeoutMs ?? this.defaultTimeoutMs;
    const url = `${this.baseUrl}${path}`;

    const headers: Record<string, string> = {
      Accept: "application/json",
      ...(options.headers ?? {}),
    };
    if (options.body !== undefined) {
      headers["Content-Type"] = "application/json";
    }
    if (options.idempotencyKey) {
      headers["Idempotency-Key"] = options.idempotencyKey;
    }
    if (this.getAccessToken) {
      const token = await this.getAccessToken();
      if (token) {
        headers.Authorization = `Bearer ${token}`;
      }
    }

    const controller = new AbortController();
    let timedOut = false;

    if (options.signal?.aborted) {
      throw new NetworkError("Request was cancelled.", "aborted");
    }

    const onCallerAbort = () => {
      controller.abort();
    };
    if (options.signal) {
      options.signal.addEventListener("abort", onCallerAbort, { once: true });
    }

    const timer = setTimeout(() => {
      timedOut = true;
      controller.abort();
    }, timeoutMs);

    try {
      this.logger.debug("API request", { method, path });
      const response = await this.fetchImpl(url, {
        method,
        headers,
        body: options.body !== undefined ? JSON.stringify(options.body) : undefined,
        signal: controller.signal,
      });
      const requestId = response.headers.get("x-request-id");

      if (response.status === 204) {
        return undefined as T;
      }

      const text = await response.text();
      let payload: unknown = null;
      if (text) {
        try {
          payload = JSON.parse(text) as unknown;
        } catch {
          payload = null;
        }
      }

      if (!response.ok) {
        const apiErr = extractApiError(response.status, payload, requestId);
        this.logger.warn("API error response", {
          method,
          path,
          status: apiErr.status,
          code: apiErr.code,
          requestId,
        });
        throw apiErr;
      }

      return payload as T;
    } catch (error) {
      if (error instanceof ApiError) {
        throw error;
      }
      if (timedOut) {
        this.logger.warn("API request timed out", { method, path, timeoutMs });
        throw new RequestTimeoutError(timeoutMs);
      }
      if (
        (error instanceof Error && error.name === "AbortError") ||
        options.signal?.aborted
      ) {
        throw new NetworkError("Request was cancelled.", "aborted");
      }
      this.logger.error("API network failure", { method, path });
      throw new NetworkError(
        "Unable to reach the Ruumivo server.",
        error instanceof Error ? error.message : undefined,
      );
    } finally {
      clearTimeout(timer);
      options.signal?.removeEventListener("abort", onCallerAbort);
    }
  }

  /** Reuses FastAPI unauthenticated liveness check (`GET /api/v1/health`). */
  async checkHealth(signal?: AbortSignal): Promise<HealthResponse> {
    return this.request<HealthResponse>("/api/v1/health", {
      method: "GET",
      signal,
    });
  }
}
