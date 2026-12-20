import {
  CATALOGUE_ALLOWED_MIME_TYPES,
  CATALOGUE_IMAGE_MAX_BYTES,
  type ImageRightsStatus,
  type ImageRole,
} from "@/types/media";

export function validateCatalogueImageFile(file: {
  readonly size: number;
  readonly type: string;
  readonly name: string;
}): string | null {
  if (file.size <= 0) {
    return `${file.name}: File is empty.`;
  }
  if (file.size > CATALOGUE_IMAGE_MAX_BYTES) {
    return `${file.name}: File exceeds 15 MB limit.`;
  }
  const normalizedType = file.type.toLowerCase();
  const allowedExt = /\.(jpe?g|png|webp)$/i.test(file.name);
  if (
    normalizedType &&
    !(CATALOGUE_ALLOWED_MIME_TYPES as ReadonlyArray<string>).includes(normalizedType)
  ) {
    return `${file.name}: Only JPEG, PNG, and WebP images are supported.`;
  }
  if (!normalizedType && !allowedExt) {
    return `${file.name}: Select a JPEG, PNG, or WebP image file.`;
  }
  return null;
}

export function validateAltText(value: string): string | null {
  const trimmed = value.trim();
  if (trimmed.length < 2 || trimmed.length > 280) {
    return "Alternative text must be 2–280 characters.";
  }
  return null;
}

export function formatBytes(bytes: number | null | undefined): string {
  if (!bytes || bytes <= 0) return "—";
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
}

export function getImageRoleLabel(role: ImageRole | string | null | undefined): string {
  switch (role) {
    case "primary":
      return "Primary";
    case "gallery":
      return "Gallery";
    case "detail":
      return "Detail";
    case "lifestyle":
      return "Lifestyle";
    case "dimension_reference":
      return "Dimension Reference";
    default:
      return "Category Image";
  }
}

export function getRightsStatusMeta(status: ImageRightsStatus): {
  readonly label: string;
  readonly variant: "success" | "warning" | "error" | "neutral";
} {
  switch (status) {
    case "licensed":
      return { label: "Licensed", variant: "success" };
    case "manufacturer_authorized":
      return { label: "Manufacturer Authorized", variant: "success" };
    case "owned":
      return { label: "Owned", variant: "success" };
    case "restricted":
      return { label: "Restricted", variant: "error" };
    case "rejected":
      return { label: "Rejected", variant: "error" };
    default:
      return { label: "Pending Verification", variant: "warning" };
  }
}
