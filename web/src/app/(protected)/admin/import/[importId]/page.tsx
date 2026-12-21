import type { Metadata } from "next";
import { AdminAccessDenied, AdminAuthorizationUnavailable, AdminSessionExpired } from "@/components/admin/admin-access-states";
import { ImportDetailWorkspace } from "@/components/admin/imports/import-detail-workspace";
import { getServerAdminAccess } from "@/lib/admin/server-access";
import { hasAdminPermission } from "@/types/admin";

export const dynamic = "force-dynamic";
export const metadata: Metadata = { title: "Import Details — Ruumivo Admin", robots: { index: false, follow: false } };

export default async function AdminImportDetailPage({
  params,
}: {
  readonly params: Promise<{ readonly importId: string }>;
}) {
  const { importId } = await params;
  const access = await getServerAdminAccess();
  if (access.status === "unauthenticated") return <AdminSessionExpired />;
  if (access.status === "unconfigured") return <AdminAuthorizationUnavailable statusLabel="RBAC Pending Configuration" message={access.message} />;
  if (access.status === "unavailable") return <AdminAuthorizationUnavailable message={access.message} />;
  if (access.status === "denied" || !hasAdminPermission(access.admin.permissions, "catalogue.read")) {
    return <AdminAccessDenied code={access.status === "denied" ? access.code : "ADMIN_PERMISSION_DENIED"} message="catalogue.read permission is required." />;
  }
  return <ImportDetailWorkspace admin={access.admin} importId={importId} />;
}
