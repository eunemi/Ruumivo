import type { Metadata } from "next";
import { AdminAccessDenied, AdminAuthorizationUnavailable, AdminSessionExpired } from "@/components/admin/admin-access-states";
import { BrandEditorForm } from "@/components/admin/brands/brand-editor-form";
import { getServerAdminAccess } from "@/lib/admin/server-access";
import { hasAdminPermission } from "@/types/admin";

export const dynamic = "force-dynamic";
export const metadata: Metadata = { title: "New Brand — Ruumivo Admin", robots: { index: false, follow: false } };

export default async function AdminNewBrandPage() {
  const access = await getServerAdminAccess();
  if (access.status === "unauthenticated") return <AdminSessionExpired />;
  if (access.status === "unconfigured") return <AdminAuthorizationUnavailable statusLabel="RBAC Pending Configuration" message={access.message} />;
  if (access.status === "unavailable") return <AdminAuthorizationUnavailable message={access.message} />;
  if (access.status === "denied" || !hasAdminPermission(access.admin.permissions, "catalogue.brands.manage")) {
    return <AdminAccessDenied code={access.status === "denied" ? access.code : "ADMIN_PERMISSION_DENIED"} message="catalogue.brands.manage permission is required." />;
  }
  return <BrandEditorForm mode="create" admin={access.admin} />;
}
