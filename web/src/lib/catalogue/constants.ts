import type { AvailabilityStatus, FreshnessState } from "@/types/attributes-offers";
import type {
  PublicBudgetRangeDefinition,
  PublicBudgetRangeKey,
  PublicCatalogueSort,
  PublicRoomType,
  SupportedPublicCurrency,
} from "@/types/public-catalogue";

export const SUPPORTED_PUBLIC_CURRENCIES: ReadonlyArray<SupportedPublicCurrency> = [
  "INR",
  "USD",
  "EUR",
  "GBP",
];

export const PUBLIC_SORT_OPTIONS: ReadonlyArray<{
  readonly value: PublicCatalogueSort;
  readonly label: string;
}> = [
  { value: "newest", label: "Newest Added" },
  { value: "price_asc", label: "Price: Low to High" },
  { value: "price_desc", label: "Price: High to Low" },
  { value: "name_asc", label: "Name: A to Z" },
];

export const INR_BUDGET_PRESETS: ReadonlyArray<PublicBudgetRangeDefinition> = [
  { key: "under-5000", label: "Under ₹5,000", currency: "INR", min_price: "0", max_price_exclusive: "5000" },
  { key: "5000-15000", label: "₹5,000 – under ₹15,000", currency: "INR", min_price: "5000", max_price_exclusive: "15000" },
  { key: "15000-30000", label: "₹15,000 – under ₹30,000", currency: "INR", min_price: "15000", max_price_exclusive: "30000" },
  { key: "30000-50000", label: "₹30,000 – under ₹50,000", currency: "INR", min_price: "30000", max_price_exclusive: "50000" },
  { key: "50000-plus", label: "₹50,000 and above", currency: "INR", min_price: "50000", max_price_exclusive: null },
];

export const ROOM_TYPE_LABELS: Readonly<Record<PublicRoomType, string>> = {
  living_room: "Living Room",
  bedroom: "Bedroom",
  dining_room: "Dining Room",
  home_office: "Home Office",
  kitchen: "Kitchen",
  balcony: "Balcony",
  bathroom: "Bathroom",
  other: "Other Spaces",
};

const CURRENCY_LOCALE: Readonly<Record<SupportedPublicCurrency, string>> = {
  INR: "en-IN",
  USD: "en-US",
  EUR: "en-IE",
  GBP: "en-GB",
};

const SLUG_RE = /^[a-z0-9]+(-[a-z0-9]+)*$/;
const BLOCKED_HOST_SUFFIXES = [
  ".localhost",
  ".local",
  ".internal",
  ".arpa",
  ".home.arpa",
  ".test",
  ".invalid",
];

export function isValidPublicSlug(value: string): boolean {
  return value.length >= 2 && value.length <= 120 && SLUG_RE.test(value);
}

/**
 * Formats an exact decimal string price without converting unknown/null to zero.
 */
export function formatObservedPrice(
  amount: string | null | undefined,
  currency: SupportedPublicCurrency,
): string | null {
  if (!amount || typeof amount !== "string") {
    return null;
  }
  const trimmed = amount.trim();
  if (!/^\d{1,12}(\.\d{1,2})?$/.test(trimmed)) {
    return null;
  }
  const [wholeRaw, fracRaw = ""] = trimmed.split(".");
  const hasNonZeroFraction = fracRaw !== "" && Number(fracRaw) > 0;
  const num = Number(trimmed);
  if (!Number.isFinite(num) || num < 0) {
    return null;
  }
  const formattedWhole = new Intl.NumberFormat(CURRENCY_LOCALE[currency], {
    style: "currency",
    currency,
    minimumFractionDigits: hasNonZeroFraction ? 2 : 0,
    maximumFractionDigits: hasNonZeroFraction ? 2 : 0,
  }).format(hasNonZeroFraction ? num : Number(wholeRaw));
  return formattedWhole;
}

export function formatPriceRange(
  minPrice: string | null | undefined,
  maxPrice: string | null | undefined,
  currency: SupportedPublicCurrency,
): string {
  const minText = formatObservedPrice(minPrice, currency);
  const maxText = formatObservedPrice(maxPrice, currency);
  if (!minText) {
    return "Price unavailable";
  }
  if (!maxText || minText === maxText) {
    return minText;
  }
  return `${minText} – ${maxText}`;
}

export function getPublicAvailabilityMeta(
  status: AvailabilityStatus,
  freshness: FreshnessState,
): {
  readonly label: string;
  readonly variant: "success" | "warning" | "neutral";
} {
  if (freshness === "stale") {
    if (status === "in_stock") {
      return { label: "In stock (last check stale)", variant: "warning" };
    }
    if (status === "preorder") {
      return { label: "Preorder (last check stale)", variant: "warning" };
    }
    if (status === "out_of_stock") {
      return { label: "Out of stock (stale check)", variant: "warning" };
    }
    return { label: "Availability unconfirmed", variant: "neutral" };
  }
  switch (status) {
    case "in_stock":
      return { label: "In stock (observed)", variant: "success" };
    case "preorder":
      return { label: "Preorder (observed)", variant: "neutral" };
    case "out_of_stock":
      return { label: "Out of stock (observed)", variant: "warning" };
    default:
      return { label: "Availability unknown", variant: "neutral" };
  }
}

export function formatLastChecked(iso: string | null | undefined): string | null {
  if (!iso) {
    return null;
  }
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) {
    return null;
  }
  return new Intl.DateTimeFormat("en-IN", {
    day: "numeric",
    month: "short",
    year: "numeric",
  }).format(date);
}

export function formatDimensionsMm(
  widthMm?: number | null,
  depthMm?: number | null,
  heightMm?: number | null,
): string | null {
  const parts: string[] = [];
  if (widthMm && widthMm > 0) parts.push(`${(widthMm / 10).toFixed(widthMm % 10 === 0 ? 0 : 1)} W`);
  if (depthMm && depthMm > 0) parts.push(`${(depthMm / 10).toFixed(depthMm % 10 === 0 ? 0 : 1)} D`);
  if (heightMm && heightMm > 0) parts.push(`${(heightMm / 10).toFixed(heightMm % 10 === 0 ? 0 : 1)} H`);
  if (parts.length === 0) return null;
  return `${parts.join(" × ")} cm`;
}

/**
 * Defense-in-depth client check before rendering any external retailer link.
 * Authoritative domain allowlist verification happens on the FastAPI backend.
 */
export function isSafeHttpsExternalUrl(raw: string | null | undefined): boolean {
  if (!raw || typeof raw !== "string" || raw.length < 12 || raw.length > 2048) {
    return false;
  }
  if (/[\s\x00-\x1f\x7f\\]/.test(raw)) {
    return false;
  }
  try {
    const parsed = new URL(raw);
    if (parsed.protocol !== "https:") return false;
    if (parsed.username || parsed.password) return false;
    if (parsed.port) return false;
    const host = parsed.hostname.toLowerCase();
    if (!host || !host.includes(".")) return false;
    if (host === "localhost" || BLOCKED_HOST_SUFFIXES.some((s) => host.endsWith(s))) {
      return false;
    }
    // Reject IPv4 and bracketed IPv6 literals.
    if (/^\d{1,3}(\.\d{1,3}){3}$/.test(host) || host.startsWith("[")) {
      return false;
    }
    return true;
  } catch {
    return false;
  }
}

export function getBudgetLabel(key: PublicBudgetRangeKey): string {
  return INR_BUDGET_PRESETS.find((b) => b.key === key)?.label ?? key;
}

export function getRoomLabel(room: PublicRoomType): string {
  return ROOM_TYPE_LABELS[room] ?? room.replace(/_/g, " ");
}
