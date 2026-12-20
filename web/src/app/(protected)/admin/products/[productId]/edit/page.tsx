import type { Metadata } from "next";
import { notFound } from "next/navigation";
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
  title: "Edit Product — Ruumivo Admin",
  robots: {
    index: false,
    follow: false,
  },
};

const UUID_RE = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

/**
 * Protected furniture product edit route (`PART 13.5`).
 * Enforces server-verified `catalogue.read` plus at least one product edit or
 * lifecycle/variant management permission; exact per-status enforcement happens in backend RPCs.
 */
export default async function AdminEditProductPage({
  params,
}: {
  params: Promise<{ productId: string }>;
}) {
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
  if (access.status === "denied") {
    return (
      <AdminAccessDenied
        code={access.code}
        message="Product editing permission is required to modify furniture products."
      />
    );
  }
  const canOpenEditor =
    hasAdminPermission(access.admin.permissions, "catalogue.read") &&
    (hasAdminPermission(access.admin.permissions, "catalogue.products.update_draft") ||
      hasAdminPermission(access.admin.permissions, "catalogue.products.update_published") ||
      hasAdminPermission(access.admin.permissions, "catalogue.products.publish") ||
      hasAdminPermission(access.admin.permissions, "catalogue.products.archive") ||
      hasAdminPermission(access.admin.permissions, "catalogue.variants.manage"));

  if (!canOpenEditor) {
    return (
      <AdminAccessDenied
        code="ADMIN_PERMISSION_DENIED"
        message="Product editing permission is required to modify furniture products."
      />
    );
  }

  const { productId } = await params;
  if (!UUID_RE.test(productId)) {
    notFound();
  }

  return <ProductEditorForm mode="edit" admin={access.admin} productId={productId} />;
}
