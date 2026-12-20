import type { Metadata } from "next";
import { AdminAccessDenied, AdminAuthorizationUnavailable, AdminSessionExpired } from "@/components/admin/admin-access-states";
import { RetailerEditorForm } from "@/components/admin/retailers/retailer-editor-form";
import { getServerAdminAccess } from "@/lib/admin/server-access";
import { hasAdminPermission } from "@/types/admin";

export const dynamic = "force-dynamic";
export const metadata: Metadata = { title: "New Retailer — Ruumivo Admin", robots: { index: false, follow: false } };

export default async function AdminNewRetailerPage() {
  const access = await getServerAdminAccess();
  if (access.status === "unauthenticated") return <AdminSessionExpired />;
  if (access.status === "unconfigured") return <AdminAuthorizationUnavailable statusLabel="RBAC Pending Configuration" message={access.message} />;
  if (access.status === "unavailable") return <AdminAuthorizationUnavailable message={access.message} />;
  if (access.status === "denied" || !hasAdminPermission(access.admin.permissions, "catalogue.retailers.manage")) {
    return <AdminAccessDenied code={access.status === "denied" ? access.code : "ADMIN_PERMISSION_DENIED"} message="catalogue.retailers.manage permission is required." />;
  }
  return <RetailerEditorForm mode="create" admin={access.admin} />;
}
