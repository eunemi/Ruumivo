/**
 * Extracts a safe first name from a user's profile full_name without inventing placeholder names.
 */
export function extractFirstName(fullName: string | null | undefined): string | null {
  const trimmed = fullName?.trim();
  if (!trimmed) {
    return null;
  }

  const firstToken = trimmed.split(/\s+/)[0];
  return firstToken ? firstToken : null;
}

/**
 * Computes up to two uppercase initials for account badges from a display name.
 */
export function getUserInitials(displayName: string): string {
  const tokens = displayName
    .trim()
    .split(/\s+/)
    .filter((token) => token.length > 0);

  const firstToken = tokens[0];
  if (!firstToken) {
    return "R";
  }

  if (tokens.length === 1) {
    return Array.from(firstToken)[0]?.toUpperCase() ?? "R";
  }

  const lastToken = tokens[tokens.length - 1] ?? "";
  const first = Array.from(firstToken)[0] ?? "";
  const last = Array.from(lastToken)[0] ?? "";
  return `${first}${last}`.toUpperCase() || "R";
}

/**
 * Formats an ISO TIMESTAMPTZ string cleanly for dashboard project cards.
 */
export function formatProjectUpdatedAt(
  isoDate: string,
  locale = "en-IN",
): string {
  const parsed = new Date(isoDate);
  if (Number.isNaN(parsed.getTime())) {
    return "Recently updated";
  }

  return new Intl.DateTimeFormat(locale, {
    day: "numeric",
    month: "short",
    year: "numeric",
  }).format(parsed);
}
