/**
 * Coordinates single-flight access-token refresh and strict account-switch isolation.
 * Prevents concurrent refresh loops and ensures private cached data clears when user changes.
 */

export interface AuthSessionDriver {
  getAccessToken(): Promise<string | null>;
  refreshSession(): Promise<{ readonly accessToken: string | null; readonly userId: string | null }>;
  signOut(): Promise<void>;
}

export interface AuthSessionManagerOptions {
  readonly driver: AuthSessionDriver;
  readonly onAccountChanged?: (prevUserId: string | null, nextUserId: string | null) => void;
  readonly onSessionExpired?: () => void;
}

export class AuthSessionManager {
  private readonly driver: AuthSessionDriver;
  private readonly onAccountChanged?: (prevUserId: string | null, nextUserId: string | null) => void;
  private readonly onSessionExpired?: () => void;
  private activeUserId: string | null = null;
  private refreshInFlight: Promise<string | null> | null = null;

  constructor(options: AuthSessionManagerOptions) {
    this.driver = options.driver;
    this.onAccountChanged = options.onAccountChanged;
    this.onSessionExpired = options.onSessionExpired;
  }

  trackUser(nextUserId: string | null): void {
    if (this.activeUserId !== nextUserId) {
      const prev = this.activeUserId;
      this.activeUserId = nextUserId;
      this.onAccountChanged?.(prev, nextUserId);
    }
  }

  async getAccessToken(): Promise<string | null> {
    return this.driver.getAccessToken();
  }

  /**
   * Single-flight refresh: concurrent callers share the same in-flight promise.
   */
  async refreshAccessToken(): Promise<string | null> {
    if (this.refreshInFlight) {
      return this.refreshInFlight;
    }
    this.refreshInFlight = (async () => {
      try {
        const result = await this.driver.refreshSession();
        this.trackUser(result.userId);
        if (!result.accessToken) {
          this.onSessionExpired?.();
          return null;
        }
        return result.accessToken;
      } catch {
        return null;
      } finally {
        this.refreshInFlight = null;
      }
    })();
    return this.refreshInFlight;
  }

  async signOut(): Promise<void> {
    try {
      await this.driver.signOut();
    } finally {
      this.trackUser(null);
    }
  }
}
