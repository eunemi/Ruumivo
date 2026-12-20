import type { Metadata } from "next";
import {
  AdminAccessDenied,
  AdminAuthorizationUnavailable,
  AdminSessionExpired,
} from "@/components/admin/admin-access-states";
import { ProductEditorForm } from "@/components/admin/products/product-editor-form";
import { getServerAdminAccess } from "@/lib/admin/server-access";
import { hasAdminPermission } from "@/types/admin";

export const dynamic = "force-dynamic";

export const metadata: Metadata = {
  title: "New Product — Ruumivo Admin",
  robots: {
    index: false,
    follow: false,
  },
};

/**
 * Protected draft product creation route (`PART 13.5`).
 * Enforces server-verified `catalogue.read` and `catalogue.products.create`.
 */
export default async function AdminNewProductPage() {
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
    !hasAdminPermission(access.admin.permissions, "catalogue.read") ||
    !hasAdminPermission(access.admin.permissions, "catalogue.products.create")
  ) {
    return (
      <AdminAccessDenied
        code={access.status === "denied" ? access.code : "ADMIN_PERMISSION_DENIED"}
        message="catalogue.products.create permission is required to create furniture products."
      />
    );
  }

  return <ProductEditorForm mode="create" admin={access.admin} />;
}
