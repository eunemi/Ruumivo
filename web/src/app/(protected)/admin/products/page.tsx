import type { Metadata } from "next";
import {
  AdminAccessDenied,
  AdminAuthorizationUnavailable,
  AdminSessionExpired,
} from "@/components/admin/admin-access-states";
import { ProductListWorkspace } from "@/components/admin/products/product-list-workspace";
import { getServerAdminAccess } from "@/lib/admin/server-access";
import { hasAdminPermission } from "@/types/admin";

export const dynamic = "force-dynamic";

export const metadata: Metadata = {
  title: "Furniture Products — Ruumivo Admin",
  robots: {
    index: false,
    follow: false,
  },
};

/**
 * Protected Furniture Product Catalogue list route (`PART 13.5`).
 * Independently enforces server-verified `catalogue.read`.
 * Note: `PART 13.3` `AdminLayout` is not yet implemented, so this inherits `(protected)/layout.tsx`.
 */
export default async function AdminProductsPage() {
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
        message="catalogue.read permission is required to access furniture product management."
      />
    );
  }

  return <ProductListWorkspace admin={access.admin} />;
}
