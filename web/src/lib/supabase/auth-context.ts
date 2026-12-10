import type { JwtPayload, User } from "@supabase/auth-js";
import { isSupabaseConfigured } from "@/lib/supabase/env";
import { createSupabaseServerClient } from "@/lib/supabase/server";

export interface VerifiedProfileSummary {
  readonly id: string;
  readonly fullName: string | null;
}

export interface VerifiedAuthContext {
  readonly configured: boolean;
  readonly user: User | null;
  readonly profile: VerifiedProfileSummary | null;
  readonly hasRecoverySession: boolean;
}

/**
 * Checks Supabase JWT Authentication Method Reference (AMR) claims for a password recovery grant.
 */
export function hasRecoveryAmr(amr: JwtPayload["amr"]): boolean {
  if (!Array.isArray(amr)) {
    return false;
  }

  return amr.some((entry) =>
    typeof entry === "string"
      ? entry === "recovery"
      : entry?.method === "recovery",
  );
}

/**
 * Resolves verified server-side user identity, JWT recovery AMR status, and RLS-scoped profile summary.
 * Returns cleanly when Supabase env vars are not yet configured so public pages remain operational.
 */
export async function getVerifiedAuthContext(): Promise<VerifiedAuthContext> {
  if (!isSupabaseConfigured()) {
    return {
      configured: false,
      user: null,
      profile: null,
      hasRecoverySession: false,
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
        configured: true,
        user: null,
        profile: null,
        hasRecoverySession: false,
      };
    }

    const { data: claimsData } = await supabase.auth.getClaims();
    const hasRecoverySession = hasRecoveryAmr(claimsData?.claims?.amr);

    // Fetch minimal profile fields via RLS; gracefully tolerate missing migrations on fresh setups.
    const { data: profileRow, error: profileError } = await supabase
      .from("profiles")
      .select("id, full_name")
      .eq("id", user.id)
      .maybeSingle();

    const profile: VerifiedProfileSummary | null =
      !profileError && profileRow
        ? {
            id: profileRow.id,
            fullName: profileRow.full_name,
          }
        : null;

    return {
      configured: true,
      user,
      profile,
      hasRecoverySession,
    };
  } catch {
    return {
      configured: true,
      user: null,
      profile: null,
      hasRecoverySession: false,
    };
  }
}

/**
 * Derives a compact non-sensitive display label for the authenticated Navbar UI.
 */
export function getNavbarDisplayLabel(context: VerifiedAuthContext): string | null {
  if (!context.user) {
    return null;
  }

  const profileName = context.profile?.fullName?.trim();
  if (profileName) {
    return profileName;
  }

  const emailLocalPart = context.user.email?.split("@")[0]?.trim();
  if (emailLocalPart) {
    return emailLocalPart;
  }

  return "Account";
}
