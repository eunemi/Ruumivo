/**
 * Shared TypeScript types for Ruumivo Admin Authentication & RBAC (`PART 13.2`).
 * Mirrors canonical backend keys in `api/app/schemas/admin.py`.
 */

export const ADMIN_PERMISSION_KEYS = [
  "admin.access",
  "admin.roles.read",
  "admin.roles.assign",
  "admin.roles.revoke",
  "admin.permissions.manage",
  "admin.audit.read",
  "catalogue.read",
  "catalogue.analytics.read",
  "catalogue.categories.create",
  "catalogue.categories.update",
  "catalogue.categories.archive",
  "catalogue.products.create",
  "catalogue.products.update_draft",
  "catalogue.products.update_published",
  "catalogue.products.publish",
  "catalogue.products.archive",
  "catalogue.products.delete",
  "catalogue.variants.manage",
  "catalogue.media.manage",
  "catalogue.attributes.manage",
  "catalogue.brands.manage",
  "catalogue.retailers.manage",
  "catalogue.offers.manage",
  "catalogue.import.execute",
  "ai.usage.read",
  "ai.pricing.manage",
  "ai.quotas.manage",
  "ai.credits.manage",
  "ai.budgets.manage",
  "ai.execution.disable",
  "ai.execution.enable",
] as const;

export type AdminPermissionKey = (typeof ADMIN_PERMISSION_KEYS)[number];

export type AdminRoleKey =
  | "SUPER_ADMIN"
  | "CATALOGUE_MANAGER"
  | "PRODUCT_EDITOR"
  | "READ_ONLY_ANALYST"
  | (string & {});

export interface AdminMeResponse {
  readonly user_id: string;
  readonly roles: ReadonlyArray<string>;
  readonly permissions: ReadonlyArray<string>;
  readonly aal: string | null;
  readonly email_verified: boolean | null;
}

export type ServerAdminAccessResult =
  | {
      readonly status: "authorized";
      readonly admin: AdminMeResponse;
    }
  | {
      readonly status: "unauthenticated";
      readonly reason: string;
    }
  | {
      readonly status: "denied";
      readonly code: string;
      readonly message: string;
    }
  | {
      readonly status: "unconfigured";
      readonly message: string;
    }
  | {
      readonly status: "unavailable";
      readonly message: string;
    };

/**
 * Pure permission check rejecting wildcards and unknown permission strings.
 */
export function hasAdminPermission(
  permissions: ReadonlyArray<string>,
  required: string,
): boolean {
  if (!required || required.includes("*")) {
    return false;
  }
  return permissions.includes(required);
}
