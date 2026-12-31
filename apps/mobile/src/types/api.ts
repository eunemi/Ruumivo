/**
 * Framework-independent mobile API and environment types.
 * Mirrors Ruumivo FastAPI contracts without importing Next.js or server code.
 */

export type MobileAppEnvironment = "development" | "preview" | "production";

export interface HealthResponse {
  readonly status: "ok";
  readonly service: string;
  readonly version: string;
}

export type ConnectivityState =
  | { readonly kind: "idle" }
  | { readonly kind: "unconfigured"; readonly message: string }
  | { readonly kind: "checking" }
  | { readonly kind: "connected"; readonly health: HealthResponse }
  | { readonly kind: "error"; readonly message: string };
