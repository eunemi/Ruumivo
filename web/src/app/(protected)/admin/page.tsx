import type { Metadata } from "next";
import {
  AdminAccessDenied,
  AdminAuthorizationUnavailable,
  AdminSessionExpired,
} from "@/components/admin/admin-access-states";
import { AdminFoundationOverview } from "@/components/admin/admin-foundation-overview";
import { getServerAdminAccess } from "@/lib/admin/server-access";

export const dynamic = "force-dynamic";

export const metadata: Metadata = {
  title: "Admin Foundation — Ruumivo",
  robots: {
    index: false,
    follow: false,
  },
};

/**
 * Minimal protected administrative landing route (`PART 13.2`).
 * Independently verifies RBAC authorization on the server before rendering any admin data.
 */
export default async function AdminFoundationPage() {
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
    return <AdminAccessDenied code={access.code} message={access.message} />;
  }

  return <AdminFoundationOverview admin={access.admin} />;
}
