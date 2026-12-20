/**
 * TypeScript contracts for Furniture Category & Subcategory Management (`PART 13.4`).
 * Mirrors `api/app/schemas/categories.py`.
 */

export const MAX_CATEGORY_DEPTH = 3;
export const CATEGORY_NAME_MIN_LENGTH = 2;
export const CATEGORY_NAME_MAX_LENGTH = 100;
export const CATEGORY_SLUG_MIN_LENGTH = 2;
export const CATEGORY_SLUG_MAX_LENGTH = 80;
export const CATEGORY_DESCRIPTION_MAX_LENGTH = 1000;

export interface CategoryStats {
  readonly total_root_categories: number;
  readonly total_subcategories: number;
  readonly active_categories: number;
  readonly inactive_categories: number;
  readonly categories_with_products: number;
  readonly categories_without_products: number;
}

export interface CategoryItem {
  readonly id: string;
  readonly parent_id: string | null;
  readonly parent_name: string | null;
  readonly name: string;
  readonly slug: string;
  readonly description: string | null;
  readonly image_path: string | null;
  readonly sort_order: number;
  readonly is_active: boolean;
  readonly effectively_active: boolean;
  readonly depth: number;
  readonly direct_product_count: number;
  readonly subtree_product_count: number;
  readonly child_count: number;
  readonly created_at: string;
  readonly updated_at: string;
}

export interface CategoryTreeNode extends CategoryItem {
  readonly children: ReadonlyArray<CategoryTreeNode>;
}

export interface CategoryListResponse {
  readonly items: ReadonlyArray<CategoryItem>;
  readonly total: number;
  readonly page: number;
  readonly limit: number;
  readonly total_pages: number;
  readonly stats: CategoryStats;
}

export interface CategoryTreeResponse {
  readonly roots: ReadonlyArray<CategoryTreeNode>;
  readonly stats: CategoryStats;
}

export interface CategoryLifecycleResponse {
  readonly category: CategoryItem;
  readonly affected_descendants: number;
  readonly affected_products: number;
}
