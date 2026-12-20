import type { Metadata } from "next";
import { AdminAccessDenied } from "@/components/admin/admin-access-states";

export const dynamic = "force-dynamic";

export const metadata: Metadata = {
  title: "Access Denied — Ruumivo",
  robots: {
    index: false,
    follow: false,
  },
};

export default function AdminAccessDeniedPage() {
  return (
    <AdminAccessDenied
      title="Administrative Access Denied"
      message="Your account does not hold the required server-verified role or permission for that administrative page."
    />
  );
}
