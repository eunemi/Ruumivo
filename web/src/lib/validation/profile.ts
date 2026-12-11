import { validateFullName } from "@/lib/validation/auth";

export const MAX_PROFILE_FULL_NAME_LENGTH = 120;

export type SupportedCurrency = "INR" | "USD" | "EUR" | "GBP";

export type SupportedLocale = "en-IN" | "en-US" | "en-GB" | "hi-IN";

export interface CurrencyOption {
  readonly code: SupportedCurrency;
  readonly name: string;
  readonly label: string;
}

export interface LocaleOption {
  readonly code: SupportedLocale;
  readonly label: string;
  readonly translationAvailable: boolean;
}

export const DEFAULT_PREFERRED_CURRENCY: SupportedCurrency = "INR";
export const DEFAULT_PREFERRED_LOCALE: SupportedLocale = "en-IN";

export const SUPPORTED_CURRENCIES: ReadonlyArray<CurrencyOption> = [
  { code: "INR", name: "Indian Rupee", label: "INR — Indian Rupee" },
  { code: "USD", name: "US Dollar", label: "USD — US Dollar" },
  { code: "EUR", name: "Euro", label: "EUR — Euro" },
  { code: "GBP", name: "British Pound", label: "GBP — British Pound" },
];

export const SUPPORTED_LOCALES: ReadonlyArray<LocaleOption> = [
  {
    code: "en-IN",
    label: "English (India) — en-IN",
    translationAvailable: true,
  },
  {
    code: "en-US",
    label: "English (United States) — en-US",
    translationAvailable: true,
  },
  {
    code: "en-GB",
    label: "English (United Kingdom) — en-GB",
    translationAvailable: true,
  },
  {
    code: "hi-IN",
    label: "Hindi (India) — hi-IN",
    translationAvailable: false,
  },
];

const SUPPORTED_CURRENCY_CODES: ReadonlySet<string> = new Set(
  SUPPORTED_CURRENCIES.map((option) => option.code),
);

const SUPPORTED_LOCALE_CODES: ReadonlySet<string> = new Set(
  SUPPORTED_LOCALES.map((option) => option.code),
);

const AVATAR_PATH_PATTERN =
  /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\/[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\.(jpg|png|webp)$/i;

const CONTROL_CHARS_PATTERN = /[\u0000-\u001f\u007f]/;

/**
 * Validates and trims a profile full name while supporting international Unicode characters
 * and enforcing PostgreSQL's 1..120 character constraint.
 */
export function validateProfileFullName(value: string): {
  readonly normalized: string;
  readonly error?: string;
} {
  const normalized = value.trim();

  if (CONTROL_CHARS_PATTERN.test(normalized)) {
    return {
      normalized,
      error: "Full name contains unsupported control characters.",
    };
  }

  const baseError = validateFullName(normalized);
  if (baseError) {
    return {
      normalized,
      error: baseError,
    };
  }

  return { normalized };
}

export function isSupportedCurrency(value: string): value is SupportedCurrency {
  return SUPPORTED_CURRENCY_CODES.has(value);
}

export function isSupportedLocale(value: string): value is SupportedLocale {
  return SUPPORTED_LOCALE_CODES.has(value);
}

/**
 * Validates that a persisted avatar storage object path belongs strictly to the authenticated user's namespace.
 */
export function validateOwnedAvatarPath(
  avatarPath: string | null | undefined,
  userId: string,
): avatarPath is string {
  if (!avatarPath) {
    return false;
  }

  if (
    avatarPath.length > 512 ||
    avatarPath.includes("..") ||
    avatarPath.startsWith("/") ||
    /^https?:\/\//i.test(avatarPath)
  ) {
    return false;
  }

  if (!AVATAR_PATH_PATTERN.test(avatarPath)) {
    return false;
  }

  return avatarPath.toLowerCase().startsWith(`${userId.toLowerCase()}/`);
}

/**
 * Formats an account timestamp safely using the verified locale or en-IN fallback.
 */
export function formatAccountTimestamp(
  isoDate: string | null | undefined,
  locale = "en-IN",
): string | null {
  if (!isoDate) {
    return null;
  }

  const parsed = new Date(isoDate);
  if (Number.isNaN(parsed.getTime())) {
    return null;
  }

  return new Intl.DateTimeFormat(locale, {
    day: "numeric",
    month: "short",
    year: "numeric",
  }).format(parsed);
}
