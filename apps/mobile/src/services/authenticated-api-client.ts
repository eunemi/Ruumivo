import { MobileLogger } from "../utils/logger";
import { MobileApiClient, type MobileApiRequestOptions } from "./api-client";
import type { AuthSessionManager } from "./auth-session-manager";
import { ApiError } from "./errors";

export interface AuthenticatedApiClientOptions {
  readonly baseUrl: string | null;
  readonly sessionManager: AuthSessionManager;
  readonly logger?: MobileLogger;
  readonly fetchImpl?: typeof fetch;
}

/**
 * Authenticated wrapper attaching Bearer tokens ONLY to the trusted Ruumivo API origin.
 * On HTTP 401, refreshes single-flight and retries ONLY idempotent GET requests once;
 * NEVER replays POST/PUT/PATCH/DELETE mutations or paid AI operations.
 */
export class AuthenticatedApiClient {
  private readonly apiClient: MobileApiClient;
  private readonly sessionManager: AuthSessionManager;

  constructor(options: AuthenticatedApiClientOptions) {
    this.sessionManager = options.sessionManager;
    this.apiClient = new MobileApiClient({
      baseUrl: options.baseUrl,
      logger: options.logger,
      fetchImpl: options.fetchImpl,
      getAccessToken: () => this.sessionManager.getAccessToken(),
    });
  }

  get isConfigured(): boolean {
    return this.apiClient.isConfigured;
  }

  async request<T>(
    path: string,
    options: MobileApiRequestOptions = {},
  ): Promise<T> {
    const method = options.method ?? "GET";
    try {
      return await this.apiClient.request<T>(path, options);
    } catch (error) {
      if (error instanceof ApiError && error.status === 401 && method === "GET") {
        const refreshed = await this.sessionManager.refreshAccessToken();
        if (refreshed) {
          return this.apiClient.request<T>(path, options);
        }
      }
      throw error;
    }
  }
}
