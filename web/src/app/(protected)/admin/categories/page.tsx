import type { Metadata } from "next";
import {
  AdminAccessDenied,
  AdminAuthorizationUnavailable,
  AdminSessionExpired,
} from "@/components/admin/admin-access-states";
import { CategoryManagementWorkspace } from "@/components/admin/categories/category-management-workspace";
import { getServerAdminAccess } from "@/lib/admin/server-access";
import { hasAdminPermission } from "@/types/admin";

export const dynamic = "force-dynamic";

export const metadata: Metadata = {
  title: "Categories — Ruumivo Admin",
  robots: {
    index: false,
    follow: false,
  },
};

/**
 * Protected Furniture Category Management route (`PART 13.4`).
 * Independently enforces server-verified `catalogue.read` before rendering.
 * Note: `PART 13.3` `AdminLayout` is not yet implemented, so this inherits `(protected)/layout.tsx`.
 */
export default async function AdminCategoriesPage() {
  const access = await getServerAdminAccess();

  if (access.status === "unauthenticated") {
    return <AdminSessionExpired />;
  }
  if (access.status === "unconfigured") {
    return (
      <AdminAuthorizationUnavailable
        statusLabel="RBAC Pending Configuration"
        message={access.message}
      />
    );
  }
  if (access.status === "unavailable") {
    return <AdminAuthorizationUnavailable message={access.message} />;
  }
  if (
    access.status === "denied" ||
    !hasAdminPermission(access.admin.permissions, "catalogue.read")
  ) {
    return (
      <AdminAccessDenied
        code={access.status === "denied" ? access.code : "ADMIN_PERMISSION_DENIED"}
        message="catalogue.read permission is required to access category management."
      />
    );
  }

  return <CategoryManagementWorkspace admin={access.admin} />;
}
