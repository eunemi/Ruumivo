import type { User } from "@supabase/auth-js";
import { redirect } from "next/navigation";
import {
  DEFAULT_AUTHENTICATED_ROUTE,
  LOGIN_ROUTE,
} from "@/config/routes";
import {
  getNavbarDisplayLabel,
  getVerifiedAuthContext,
  type VerifiedAuthContext,
  type VerifiedProfileSummary,
} from "@/lib/supabase/auth-context";
import { sanitizeInternalRedirect } from "@/lib/supabase/redirects";

/**
 * Thrown when the Supabase Auth service cannot be reached cleanly during a protected request,
 * preventing transient service outages from being conflated with invalid credentials.
 */
export class AuthServiceUnavailableError extends Error {
  constructor(
    message = "Authentication service is temporarily unavailable. Please try again shortly.",
  ) {
    super(message);
    this.name = "AuthServiceUnavailableError";
  }
}

export interface ProtectedUserSession {
  readonly user: User;
  readonly profile: VerifiedProfileSummary | null;
  readonly displayName: string;
  readonly hasRecoverySession: boolean;
}

/**
 * Returns the current verified auth context (`supabase.auth.getUser()`) without redirecting.
 */
export async function getCurrentUser(): Promise<VerifiedAuthContext> {
  return getVerifiedAuthContext();
}

/**
 * Retrieves permitted profile fields strictly for the verified authenticated user via RLS.
 */
export async function getCurrentProfile(): Promise<VerifiedProfileSummary | null> {
  const context = await getVerifiedAuthContext();
  return context.profile;
}

/**
 * Enforces an authenticated verified session on protected Server Components and Server Actions.
 * Redirects unauthenticated visitors safely to `/login?next=<internal_path>` and surfaces
 * transient service outages to error boundaries rather than treating outages as logouts.
 */
export async function requireUser(options?: {
  readonly nextPath?: string;
}): Promise<ProtectedUserSession> {
  const safeNext = sanitizeInternalRedirect(
    options?.nextPath,
    DEFAULT_AUTHENTICATED_ROUTE,
  );
  const context = await getVerifiedAuthContext();

  if (!context.configured) {
    const params = new URLSearchParams({
      auth_error: "config_missing",
      next: safeNext,
    });
    redirect(`${LOGIN_ROUTE}?${params.toString()}`);
  }

  if (context.status === "service_unavailable") {
    throw new AuthServiceUnavailableError();
  }

  if (!context.user) {
    const params = new URLSearchParams({
      next: safeNext,
      auth_reason: "auth_required",
    });
    redirect(`${LOGIN_ROUTE}?${params.toString()}`);
  }

  return {
    user: context.user,
    profile: context.profile,
    displayName: getNavbarDisplayLabel(context) ?? "Account",
    hasRecoverySession: context.hasRecoverySession,
  };
}

/**
 * Alias matching profile-aware protected route guards while enforcing independent verification.
 */
export async function requireVerifiedProfile(options?: {
  readonly nextPath?: string;
}): Promise<ProtectedUserSession> {
  return requireUser(options);
}
