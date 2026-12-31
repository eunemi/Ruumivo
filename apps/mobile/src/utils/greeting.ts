/**
 * Pure greeting, identity fallback, date formatting, and safe URL utilities.
 * Uses only the device's local clock — never requests location permissions.
 */

const CONTROL_CHARS_RE = /[\x00-\x1f\x7f]/g;

export function getTimeGreeting(date: Date = new Date()): string {
  const hour = date.getHours();
  if (hour >= 5 && hour < 12) {
    return "Good morning";
  }
  if (hour >= 12 && hour < 17) {
    return "Good afternoon";
  }
  if (hour >= 17 && hour < 22) {
    return "Good evening";
  }
  return "Welcome back";
}

/**
 * Extracts the authenticated user's actual first name safely without hardcoding placeholders.
 */
export function extractFirstName(fullName: string | null | undefined): string | null {
  if (!fullName || typeof fullName !== "string") {
    return null;
  }
  const cleaned = fullName.replace(CONTROL_CHARS_RE, " ").trim();
  if (!cleaned) {
    return null;
  }
  const firstToken = cleaned.split(/\s+/)[0];
  if (!firstToken) {
    return null;
  }
  return Array.from(firstToken).slice(0, 40).join("");
}

export function formatPersonalizedGreeting(
  fullName: string | null | undefined,
  date: Date = new Date(),
): string {
  const base = getTimeGreeting(date);
  const firstName = extractFirstName(fullName);
  return firstName ? `${base}, ${firstName}.` : `${base}.`;
}

/**
 * Computes up to two uppercase Unicode-safe initials for profile avatar fallback.
 */
export function getSafeUserInitials(
  fullName: string | null | undefined,
  email?: string | null,
): string {
  const cleanedName = (fullName ?? "").replace(CONTROL_CHARS_RE, " ").trim();
  const tokens = cleanedName.split(/\s+/).filter((t) => t.length > 0);
  if (tokens.length >= 2) {
    const first = Array.from(tokens[0] ?? "")[0] ?? "";
    const last = Array.from(tokens[tokens.length - 1] ?? "")[0] ?? "";
    const combined = `${first}${last}`.toUpperCase();
    if (combined) return combined;
  }
  if (tokens.length === 1 && tokens[0]) {
    const single = Array.from(tokens[0])[0]?.toUpperCase();
    if (single) return single;
  }
  const cleanedEmail = (email ?? "").trim();
  if (cleanedEmail) {
    const firstEmailChar = Array.from(cleanedEmail)[0]?.toUpperCase();
    if (firstEmailChar && /[A-Z0-9]/.test(firstEmailChar)) {
      return firstEmailChar;
    }
  }
  return "R";
}

const ROOM_TYPE_LABELS: Readonly<Record<string, string>> = {
  living_room: "Living Room",
  bedroom: "Bedroom",
  kitchen: "Kitchen",
  dining_room: "Dining Room",
  home_office: "Home Office",
  bathroom: "Bathroom",
  balcony: "Balcony",
  other: "Other Space",
};

export function formatRoomTypeLabel(roomType: string): string {
  return ROOM_TYPE_LABELS[roomType] ?? "Room";
}

/**
 * Formats an honest workflow status strictly from server records (zero fake percentages).
 */
export function formatWorkflowStatus(params: {
  readonly projectStatus: string;
  readonly hasImage: boolean;
  readonly designCount: number | null;
}): string {
  if (params.projectStatus === "archived") {
    return "Archived";
  }
  if (params.designCount !== null && params.designCount > 0) {
    return params.designCount === 1 ? "1 design ready" : `${params.designCount} designs ready`;
  }
  if (params.hasImage) {
    return "Photo ready";
  }
  return "Awaiting photo";
}

export function formatShortDate(isoDate: string | null | undefined, locale = "en-IN"): string {
  if (!isoDate) {
    return "Date unavailable";
  }
  const parsed = new Date(isoDate);
  if (Number.isNaN(parsed.getTime())) {
    return "Recently updated";
  }
  try {
    return new Intl.DateTimeFormat(locale, {
      day: "numeric",
      month: "short",
      year: "numeric",
    }).format(parsed);
  } catch {
    return parsed.toISOString().slice(0, 10);
  }
}

export function formatFreshnessLabel(
  freshness: "fresh" | "stale" | "unknown",
  observedAt: string | null | undefined,
): string {
  if (freshness === "fresh") {
    return observedAt ? `Observed ${formatShortDate(observedAt)}` : "Recently observed";
  }
  if (freshness === "stale") {
    return observedAt ? `Older price (${formatShortDate(observedAt)})` : "Price may be outdated";
  }
  return "Observation date unknown";
}

export function formatAvailabilityLabel(status: string): string {
  switch (status) {
    case "in_stock":
      return "In stock";
    case "preorder":
      return "Pre-order";
    case "limited":
      return "Limited";
    case "out_of_stock":
      return "Out of stock";
    default:
      return "Availability unverified";
  }
}

export function classifyStyleCategory(rawCategory: string): string {
  const normalized = rawCategory.trim().toLowerCase();
  if (normalized.includes("indian")) {
    return "Indian Styles";
  }
  if (normalized.includes("international") || normalized.includes("global")) {
    return "International Styles";
  }
  if (normalized.includes("contemporary") || normalized.includes("modern")) {
    return "Contemporary Aesthetics";
  }
  if (!normalized) {
    return "Interior Style";
  }
  return rawCategory
    .trim()
    .split(/[\s_-]+/)
    .map((part) => (part ? `${part[0]?.toUpperCase() ?? ""}${part.slice(1).toLowerCase()}` : ""))
    .join(" ");
}

/**
 * Validates external or signed image URLs. Rejects non-HTTPS (unless loopback dev opt-in),
 * credentials, javascript:, data:, file:, and malformed URLs.
 */
export function isSafeImageUrl(
  raw: string | null | undefined,
  options?: { readonly allowLoopbackHttp?: boolean },
): string | null {
  if (!raw || typeof raw !== "string") {
    return null;
  }
  const trimmed = raw.trim();
  if (!trimmed || /[\s\x00-\x1f\x7f]/.test(trimmed)) {
    return null;
  }
  try {
    const parsed = new URL(trimmed);
    if (parsed.username || parsed.password) {
      return null;
    }
    if (parsed.protocol === "https:") {
      return parsed.toString();
    }
    if (
      options?.allowLoopbackHttp &&
      parsed.protocol === "http:" &&
      (parsed.hostname === "localhost" ||
        parsed.hostname === "127.0.0.1" ||
        parsed.hostname === "10.0.2.2")
    ) {
      return parsed.toString();
    }
    return null;
  } catch {
    return null;
  }
}

/**
 * Validates external retailer or web destination URLs strictly over HTTPS without credentials.
 */
export function isSafeExternalUrl(raw: string | null | undefined): string | null {
  return isSafeImageUrl(raw, { allowLoopbackHttp: false });
}

export function formatMoneyAmount(raw: string | number | null | undefined): string | null {
  if (raw === null || raw === undefined) {
    return null;
  }
  const text = typeof raw === "number" ? (Number.isFinite(raw) ? String(raw) : "") : raw.trim();
  if (!text) {
    return null;
  }
  const numeric = Number(text);
  if (!Number.isFinite(numeric) || numeric < 0) {
    return null;
  }
  try {
    return new Intl.NumberFormat("en-IN", {
      minimumFractionDigits: numeric % 1 === 0 ? 0 : 2,
      maximumFractionDigits: 2,
    }).format(numeric);
  } catch {
    return text;
  }
}
