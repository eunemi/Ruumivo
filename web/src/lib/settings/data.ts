import { getUserInitials } from "@/lib/dashboard/formatters";
import { requireVerifiedProfile } from "@/lib/supabase/guards";
import {
  DEFAULT_PREFERRED_CURRENCY,
  DEFAULT_PREFERRED_LOCALE,
  isSupportedCurrency,
  isSupportedLocale,
  type SupportedCurrency,
  type SupportedLocale,
} from "@/lib/validation/profile";

export interface SettingsPageData {
  readonly userId: string;
  readonly displayName: string;
  readonly fullName: string;
  readonly initials: string;
  readonly email: string | null;
  readonly pendingNewEmail: string | null;
  readonly isEmailVerified: boolean;
  readonly hasEmailPasswordIdentity: boolean;
  readonly createdAt: string | null;
  readonly lastSignInAt: string | null;
  readonly avatarUrl: string | null;
  readonly avatarPath: string | null;
  readonly preferredCurrency: SupportedCurrency;
  readonly preferredLocale: SupportedLocale;
}

/**
 * Loads server-verified identity, preferences, security metadata, and signed avatar preview URL
 * independently enforcing authentication before rendering `/settings`.
 */
export async function getSettingsPageData(): Promise<SettingsPageData> {
  const session = await requireVerifiedProfile({ nextPath: "/settings" });
  const { user, profile, displayName } = session;

  const rawCurrency = profile?.preferredCurrency ?? DEFAULT_PREFERRED_CURRENCY;
  const preferredCurrency = isSupportedCurrency(rawCurrency)
    ? rawCurrency
    : DEFAULT_PREFERRED_CURRENCY;

  const rawLocale = profile?.preferredLocale ?? DEFAULT_PREFERRED_LOCALE;
  const preferredLocale = isSupportedLocale(rawLocale)
    ? rawLocale
    : DEFAULT_PREFERRED_LOCALE;

  const providers = Array.isArray(user.app_metadata?.providers)
    ? user.app_metadata.providers
    : [];
  const hasEmailPasswordIdentity =
    Boolean(user.email) &&
    (providers.length === 0 ||
      providers.includes("email") ||
      user.app_metadata?.provider === "email");

  return {
    userId: user.id,
    displayName,
    fullName: profile?.fullName ?? "",
    initials: getUserInitials(displayName),
    email: user.email ?? null,
    pendingNewEmail: user.new_email ?? null,
    isEmailVerified: Boolean(user.email_confirmed_at),
    hasEmailPasswordIdentity,
    createdAt: user.created_at ?? null,
    lastSignInAt: user.last_sign_in_at ?? null,
    avatarUrl: profile?.avatarUrl ?? null,
    avatarPath: profile?.avatarPath ?? null,
    preferredCurrency,
    preferredLocale,
  };
}
