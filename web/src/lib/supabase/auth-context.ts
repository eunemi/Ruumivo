import { cache } from "react";
import type { JwtPayload, User } from "@supabase/auth-js";
import { isAuthRetryableFetchError } from "@supabase/auth-js";
import {
  AVATAR_BUCKET,
  AVATAR_SIGNED_URL_TTL_SECONDS,
} from "@/lib/validation/avatar-image";
import { validateOwnedAvatarPath } from "@/lib/validation/profile";
import { isSupabaseConfigured } from "@/lib/supabase/env";
import { createSupabaseServerClient } from "@/lib/supabase/server";

export interface VerifiedProfileSummary {
  readonly id: string;
  readonly fullName: string | null;
  readonly avatarPath: string | null;
  readonly avatarUrl: string | null;
  readonly preferredCurrency: string;
  readonly preferredLocale: string;
  readonly updatedAt: string | null;
}

export type AuthVerificationStatus =
  | "unconfigured"
  | "authenticated"
  | "unauthenticated"
  | "service_unavailable";

export interface VerifiedAuthContext {
  readonly configured: boolean;
  readonly status: AuthVerificationStatus;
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
 * Request-scoped (React `cache`) server identity resolver calling Supabase Auth (`getUser` + `getClaims`)
 * and reading only RLS-authorized profile fields. Never cached across HTTP requests or users.
 */
export const getVerifiedAuthContext = cache(
  async (): Promise<VerifiedAuthContext> => {
    if (!isSupabaseConfigured()) {
      return {
        configured: false,
        status: "unconfigured",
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

      if (userError) {
        if (isAuthRetryableFetchError(userError)) {
          return {
            configured: true,
            status: "service_unavailable",
            user: null,
            profile: null,
            hasRecoverySession: false,
          };
        }

        return {
          configured: true,
          status: "unauthenticated",
          user: null,
          profile: null,
          hasRecoverySession: false,
        };
      }

      if (!user) {
        return {
          configured: true,
          status: "unauthenticated",
          user: null,
          profile: null,
          hasRecoverySession: false,
        };
      }

      const { data: claimsData } = await supabase.auth.getClaims();
      const hasRecoverySession = hasRecoveryAmr(claimsData?.claims?.amr);

      const { data: profileRow, error: profileError } = await supabase
        .from("profiles")
        .select(
          "id, full_name, avatar_path, preferred_currency, preferred_locale, updated_at",
        )
        .eq("id", user.id)
        .maybeSingle();

      let avatarUrl: string | null = null;
      const verifiedAvatarPath =
        !profileError &&
        profileRow &&
        validateOwnedAvatarPath(profileRow.avatar_path, user.id)
          ? profileRow.avatar_path
          : null;

      if (verifiedAvatarPath) {
        try {
          const { data: signedData, error: signedError } =
            await supabase.storage
              .from(AVATAR_BUCKET)
              .createSignedUrl(
                verifiedAvatarPath,
                AVATAR_SIGNED_URL_TTL_SECONDS,
              );

          if (!signedError && signedData?.signedUrl) {
            avatarUrl = signedData.signedUrl;
          }
        } catch {
          avatarUrl = null;
        }
      }

      const profile: VerifiedProfileSummary | null =
        !profileError && profileRow
          ? {
              id: profileRow.id,
              fullName: profileRow.full_name,
              avatarPath: verifiedAvatarPath,
              avatarUrl,
              preferredCurrency: profileRow.preferred_currency,
              preferredLocale: profileRow.preferred_locale,
              updatedAt: profileRow.updated_at,
            }
          : null;

      return {
        configured: true,
        status: "authenticated",
        user,
        profile,
        hasRecoverySession,
      };
    } catch {
      return {
        configured: true,
        status: "service_unavailable",
        user: null,
        profile: null,
        hasRecoverySession: false,
      };
    }
  },
);

/**
 * Derives a compact non-sensitive display label for authenticated navigation chrome.
 */
export function getNavbarDisplayLabel(
  context: VerifiedAuthContext,
): string | null {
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
