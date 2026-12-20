import type { Metadata } from "next";
import {
  AdminAccessDenied,
  AdminAuthorizationUnavailable,
  AdminSessionExpired,
} from "@/components/admin/admin-access-states";
import { AdminAiUsagePanel } from "@/components/admin/admin-ai-usage-panel";
import { getServerAdminAccess } from "@/lib/admin/server-access";
import { hasAdminPermission } from "@/types/admin";

export const dynamic = "force-dynamic";

export const metadata: Metadata = {
  title: "AI Cost Monitoring — Ruumivo",
  robots: {
    index: false,
    follow: false,
  },
};

/**
 * Independently enforces server-verified `ai.usage.read` permission via centralized RBAC (`PART 13.2`)
 * before rendering the AI cost monitoring view. Remains fail-closed while unconfigured or denied.
 */
export default async function AdminAiUsagePage() {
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
    !hasAdminPermission(access.admin.permissions, "ai.usage.read")
  ) {
    return (
      <AdminAccessDenied
        code={access.status === "denied" ? access.code : "ADMIN_PERMISSION_DENIED"}
        message="Explicit ai.usage.read permission is required to view AI cost monitoring."
      />
    );
  }

  return <AdminAiUsagePanel />;
}
