import {
  CATEGORY_DESCRIPTION_MAX_LENGTH,
  CATEGORY_NAME_MAX_LENGTH,
  CATEGORY_NAME_MIN_LENGTH,
  CATEGORY_SLUG_MAX_LENGTH,
  CATEGORY_SLUG_MIN_LENGTH,
  MAX_CATEGORY_DEPTH,
  type CategoryItem,
} from "@/types/categories";

const SLUG_PATTERN = /^[a-z0-9]+(-[a-z0-9]+)*$/;

/**
 * Deterministic ASCII slug preview matching backend `normalize_category_slug`.
 * Returns empty string for non-Latin inputs so callers prompt for an explicit ASCII slug.
 */
export function normalizeCategorySlug(raw: string): string {
  return raw
    .trim()
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, "-")
    .replace(/-{2,}/g, "-")
    .replace(/^-+|-+$/g, "");
}

export interface CategoryFormInput {
  readonly name: string;
  readonly slug: string;
  readonly description: string;
  readonly sortOrder: string;
}

export interface CategoryFormErrors {
  readonly name?: string;
  readonly slug?: string;
  readonly description?: string;
  readonly sortOrder?: string;
}

export function validateCategoryForm(input: CategoryFormInput): CategoryFormErrors {
  const errors: {
    name?: string;
    slug?: string;
    description?: string;
    sortOrder?: string;
  } = {};

  const trimmedName = input.name.trim();
  if (
    trimmedName.length < CATEGORY_NAME_MIN_LENGTH ||
    trimmedName.length > CATEGORY_NAME_MAX_LENGTH
  ) {
    errors.name = `Name must be ${CATEGORY_NAME_MIN_LENGTH}–${CATEGORY_NAME_MAX_LENGTH} characters.`;
  }

  const trimmedSlug = input.slug.trim();
  if (
    trimmedSlug.length < CATEGORY_SLUG_MIN_LENGTH ||
    trimmedSlug.length > CATEGORY_SLUG_MAX_LENGTH ||
    !SLUG_PATTERN.test(trimmedSlug)
  ) {
    errors.slug = `Slug must be lowercase kebab-case (${CATEGORY_SLUG_MIN_LENGTH}–${CATEGORY_SLUG_MAX_LENGTH} ASCII characters).`;
  }

  if (input.description.length > CATEGORY_DESCRIPTION_MAX_LENGTH) {
    errors.description = `Description must not exceed ${CATEGORY_DESCRIPTION_MAX_LENGTH} characters.`;
  }

  const parsedSort = Number(input.sortOrder);
  if (!Number.isInteger(parsedSort) || parsedSort < 0 || parsedSort > 1_000_000) {
    errors.sortOrder = "Display order must be a whole number (0 or greater).";
  }

  return errors;
}

/**
 * Computes valid parent choices excluding the category itself, its descendants,
 * and parents whose subtree height would exceed `MAX_CATEGORY_DEPTH` (3).
 */
export function getValidParentOptions(
  allCategories: ReadonlyArray<CategoryItem>,
  editingCategory: CategoryItem | null,
): ReadonlyArray<CategoryItem> {
  const childrenByParent = new Map<string, string[]>();
  for (const cat of allCategories) {
    if (cat.parent_id) {
      const bucket = childrenByParent.get(cat.parent_id) ?? [];
      bucket.push(cat.id);
      childrenByParent.set(cat.parent_id, bucket);
    }
  }

  const excludedIds = new Set<string>();
  let subtreeHeight = 0;

  if (editingCategory) {
    const walk = (id: string, offset: number) => {
      if (excludedIds.has(id)) return;
      excludedIds.add(id);
      if (offset > subtreeHeight) subtreeHeight = offset;
      for (const childId of childrenByParent.get(id) ?? []) {
        walk(childId, offset + 1);
      }
    };
    walk(editingCategory.id, 0);
  }

  return allCategories
    .filter((candidate) => {
      if (excludedIds.has(candidate.id)) return false;
      return candidate.depth + 1 + subtreeHeight <= MAX_CATEGORY_DEPTH;
    })
    .sort((a, b) => a.depth - b.depth || a.sort_order - b.sort_order || a.name.localeCompare(b.name));
}

export function getCategoryStatusPresentation(cat: Pick<CategoryItem, "is_active" | "effectively_active">): {
  readonly label: string;
  readonly variant: "success" | "warning" | "neutral";
} {
  if (!cat.is_active) {
    return { label: "Inactive", variant: "neutral" };
  }
  if (!cat.effectively_active) {
    return { label: "Hidden by Inactive Parent", variant: "warning" };
  }
  return { label: "Active", variant: "success" };
}
