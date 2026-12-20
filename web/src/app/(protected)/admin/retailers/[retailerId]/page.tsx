import type { Metadata } from "next";
import { notFound } from "next/navigation";
import { AdminAccessDenied, AdminAuthorizationUnavailable, AdminSessionExpired } from "@/components/admin/admin-access-states";
import { RetailerEditorForm } from "@/components/admin/retailers/retailer-editor-form";
import { getServerAdminAccess } from "@/lib/admin/server-access";
import { hasAdminPermission } from "@/types/admin";

export const dynamic = "force-dynamic";
export const metadata: Metadata = { title: "Retailer Details — Ruumivo Admin", robots: { index: false, follow: false } };
const UUID_RE = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

export default async function AdminRetailerDetailPage({ params }: { params: Promise<{ retailerId: string }> }) {
  const access = await getServerAdminAccess();
  if (access.status === "unauthenticated") return <AdminSessionExpired />;
  if (access.status === "unconfigured") return <AdminAuthorizationUnavailable statusLabel="RBAC Pending Configuration" message={access.message} />;
  if (access.status === "unavailable") return <AdminAuthorizationUnavailable message={access.message} />;
  if (access.status === "denied" || !hasAdminPermission(access.admin.permissions, "catalogue.read")) {
    return <AdminAccessDenied code={access.status === "denied" ? access.code : "ADMIN_PERMISSION_DENIED"} message="catalogue.read permission is required." />;
  }
  const { retailerId } = await params;
  if (!UUID_RE.test(retailerId)) notFound();
  return <RetailerEditorForm mode="edit" admin={access.admin} retailerId={retailerId} />;
}
