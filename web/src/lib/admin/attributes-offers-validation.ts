import type {
  AvailabilityStatus,
  FreshnessState,
  OfferStatus,
  ReferencePriceType,
} from "@/types/attributes-offers";

const ATTR_CODE_RE = /^[a-z][a-z0-9_]{1,63}$/;
const MONEY_RE = /^\d{1,12}(\.\d{1,2})?$/;

export function validateAttributeCode(code: string): string | null {
  if (!ATTR_CODE_RE.test(code.trim())) {
    return "Attribute code must be lowercase snake_case (2–64 chars, starting with a letter).";
  }
  return null;
}

export function parseScaledCents(raw: string): bigint | null {
  const cleaned = raw.trim();
  if (!cleaned || !MONEY_RE.test(cleaned)) return null;
  const [whole, frac = ""] = cleaned.split(".");
  return BigInt(whole!) * BigInt(100) + BigInt(frac.padEnd(2, "0"));
}

/**
 * Exact integer-scaled preview discount calculation (zero binary float arithmetic).
 * Server-side Python `Decimal` remains authoritative.
 */
export function previewVerifiedDiscount(input: {
  readonly currentPrice: string;
  readonly referencePrice: string;
  readonly referencePriceType: ReferencePriceType | "";
}): { readonly amount: string; readonly percentage: string } | null {
  if (
    input.referencePriceType !== "mrp_verified" &&
    input.referencePriceType !== "list_price_verified"
  ) {
    return null;
  }
  const cur = parseScaledCents(input.currentPrice);
  const ref = parseScaledCents(input.referencePrice);
  if (cur === null || ref === null || ref <= BigInt(0) || cur >= ref) {
    return null;
  }
  const diff = ref - cur;
  const amtWhole = diff / BigInt(100);
  const amtFrac = String(diff % BigInt(100)).padStart(2, "0");

  // Percentage in basis points (100 * 100 = 10000) rounded half-up.
  const pctScaled = (diff * BigInt(10000) + ref / BigInt(2)) / ref;
  const pctWhole = pctScaled / BigInt(100);
  const pctFrac = String(pctScaled % BigInt(100)).padStart(2, "0");
  return {
    amount: `${amtWhole}.${amtFrac}`,
    percentage: `${pctWhole}.${pctFrac}`,
  };
}

export function getFreshnessMeta(state: FreshnessState): {
  readonly label: string;
  readonly variant: "success" | "warning" | "neutral";
} {
  if (state === "fresh") return { label: "Fresh", variant: "success" };
  if (state === "stale") return { label: "Stale — Unconfirmed", variant: "warning" };
  return { label: "Unknown", variant: "neutral" };
}

export function getAvailabilityLabel(status: AvailabilityStatus): string {
  switch (status) {
    case "in_stock":
      return "In Stock (Observed)";
    case "out_of_stock":
      return "Out of Stock (Observed)";
    case "preorder":
      return "Preorder";
    default:
      return "Unknown";
  }
}

export function getOfferStatusMeta(status: OfferStatus): {
  readonly label: string;
  readonly variant: "success" | "warning" | "neutral";
} {
  if (status === "active") return { label: "Active", variant: "success" };
  if (status === "expired") return { label: "Expired", variant: "warning" };
  return { label: "Inactive", variant: "neutral" };
}
