const COUNTRY_RE = /^[A-Z]{2}$/;
const LOGO_MAX_BYTES = 5 * 1024 * 1024;
const ALLOWED_LOGO_TYPES = ["image/jpeg", "image/png", "image/webp"];

export function validateCountryCode(raw: string): string | null {
  const c = raw.trim().toUpperCase();
  if (!c) return null;
  if (!COUNTRY_RE.test(c)) {
    return "Country code must be a 2-letter ISO 3166-1 alpha-2 code (e.g. IN, US).";
  }
  return null;
}

export function validateLogoFile(file: { readonly size: number; readonly type: string; readonly name: string }): string | null {
  if (file.size <= 0) return "Logo file is empty.";
  if (file.size > LOGO_MAX_BYTES) return "Logo exceeds 5 MB limit.";
  if (file.type && !ALLOWED_LOGO_TYPES.includes(file.type.toLowerCase())) {
    return "Logo must be JPEG, PNG, or WebP (SVG uploads are rejected).";
  }
  return null;
}

export function validateHostnameInput(raw: string): string | null {
  const h = raw.trim().toLowerCase();
  if (!h || h.includes("*") || h.includes("/") || h.includes(":") || h.includes("@") || !h.includes(".")) {
    return "Enter a valid FQDN hostname without wildcards, protocols, paths, or ports.";
  }
  return null;
}

export function getVerificationBadgeMeta(status: string): {
  readonly label: string;
  readonly variant: "success" | "warning" | "error" | "neutral";
} {
  if (status === "verified") return { label: "Verified", variant: "success" };
  if (status === "pending_review") return { label: "Pending Review", variant: "warning" };
  if (status === "rejected" || status === "revoked" || status === "disputed") {
    return { label: status.charAt(0).toUpperCase() + status.slice(1), variant: "error" };
  }
  return { label: "Unverified", variant: "neutral" };
}
