import {
  MAX_DIMENSION_MM,
  MAX_WEIGHT_GRAMS,
  PRODUCT_DESC_MAX_LEN,
  PRODUCT_MODEL_MAX_LEN,
  PRODUCT_NAME_MAX_LEN,
  PRODUCT_NAME_MIN_LEN,
  PRODUCT_SHORT_DESC_MAX_LEN,
  PRODUCT_SLUG_MAX_LEN,
  PRODUCT_SLUG_MIN_LEN,
  type PublicationStatus,
} from "@/types/products";

const SLUG_RE = /^[a-z0-9]+(-[a-z0-9]+)*$/;
const SKU_RE = /^[A-Za-z0-9][A-Za-z0-9._:/-]{1,99}$/;
const HEX_RE = /^#[0-9A-Fa-f]{6}$/;

export function normalizeProductSlug(raw: string): string {
  return raw
    .trim()
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, "-")
    .replace(/-{2,}/g, "-")
    .replace(/^-+|-+$/g, "");
}

export function normalizeSku(raw: string): string {
  return raw.trim().toUpperCase();
}

export interface ProductFormErrors {
  readonly name?: string;
  readonly slug?: string;
  readonly categoryId?: string;
  readonly shortDescription?: string;
  readonly description?: string;
  readonly modelNumber?: string;
}

export function validateProductForm(input: {
  readonly name: string;
  readonly slug: string;
  readonly categoryId: string;
  readonly shortDescription: string;
  readonly description: string;
  readonly modelNumber: string;
}): ProductFormErrors {
  const errors: {
    name?: string;
    slug?: string;
    categoryId?: string;
    shortDescription?: string;
    description?: string;
    modelNumber?: string;
  } = {};

  const name = input.name.trim();
  if (name.length < PRODUCT_NAME_MIN_LEN || name.length > PRODUCT_NAME_MAX_LEN) {
    errors.name = `Product name must be ${PRODUCT_NAME_MIN_LEN}–${PRODUCT_NAME_MAX_LEN} characters.`;
  }
  const slug = input.slug.trim();
  if (slug.length < PRODUCT_SLUG_MIN_LEN || slug.length > PRODUCT_SLUG_MAX_LEN || !SLUG_RE.test(slug)) {
    errors.slug = `Slug must be lowercase kebab-case (${PRODUCT_SLUG_MIN_LEN}–${PRODUCT_SLUG_MAX_LEN} ASCII chars).`;
  }
  if (!input.categoryId) {
    errors.categoryId = "Select a furniture category.";
  }
  if (input.shortDescription.length > PRODUCT_SHORT_DESC_MAX_LEN) {
    errors.shortDescription = `Short description must not exceed ${PRODUCT_SHORT_DESC_MAX_LEN} characters.`;
  }
  if (input.description.length > PRODUCT_DESC_MAX_LEN) {
    errors.description = `Detailed description must not exceed ${PRODUCT_DESC_MAX_LEN} characters.`;
  }
  if (input.modelNumber.trim().length > PRODUCT_MODEL_MAX_LEN) {
    errors.modelNumber = `Model number must not exceed ${PRODUCT_MODEL_MAX_LEN} characters.`;
  }
  return errors;
}

export function validateVariantForm(input: {
  readonly sku: string;
  readonly variantName: string;
  readonly colorHex: string;
  readonly widthMm: string;
  readonly depthMm: string;
  readonly heightMm: string;
  readonly weightGrams: string;
}): Record<string, string> {
  const errors: Record<string, string> = {};
  const sku = normalizeSku(input.sku);
  if (!SKU_RE.test(sku)) {
    errors.sku = "SKU must be 2–100 chars (letters, digits, '.', '_', ':', '/', '-').";
  }
  if (input.variantName.trim().length < 1 || input.variantName.trim().length > 180) {
    errors.variantName = "Variant name must be 1–180 characters.";
  }
  if (input.colorHex.trim() && !HEX_RE.test(input.colorHex.trim())) {
    errors.colorHex = "Color hex must use #RRGGBB format.";
  }
  for (const [key, raw, label] of [
    ["widthMm", input.widthMm, "Width (mm)"],
    ["depthMm", input.depthMm, "Depth (mm)"],
    ["heightMm", input.heightMm, "Height (mm)"],
  ] as const) {
    if (raw.trim() !== "") {
      const n = Number(raw);
      if (!Number.isInteger(n) || n < 1 || n > MAX_DIMENSION_MM) {
        errors[key] = `${label} must be a positive integer (1–${MAX_DIMENSION_MM}); leave blank if unknown.`;
      }
    }
  }
  if (input.weightGrams.trim() !== "") {
    const w = Number(input.weightGrams);
    if (!Number.isInteger(w) || w < 1 || w > MAX_WEIGHT_GRAMS) {
      errors.weightGrams = `Weight (grams) must be a positive integer (1–${MAX_WEIGHT_GRAMS}); leave blank if unknown.`;
    }
  }
  return errors;
}

export function getPublicationStatusMeta(status: PublicationStatus): {
  readonly label: string;
  readonly variant: "success" | "warning" | "neutral";
} {
  if (status === "published") return { label: "Published", variant: "success" };
  if (status === "archived") return { label: "Archived", variant: "neutral" };
  return { label: "Draft", variant: "warning" };
}
